"""Windows INetworkAdapter — physical NIC discovery via IP Helper API.

All networking / DNS / physical-NIC logic that used to live in
``PlatformUtils`` and ``NetworkInterfaceDetector`` lives here, backed by the
IP Helper API (``get_physical_nic_candidates`` from ``nic_detect``) — no
adapter-name blacklists, no /24 heuristics.  Callers use
``src.platform.factory.get_network_adapter()``.
"""

from __future__ import annotations

import ctypes
import ipaddress
import json
import os
import re
import socket
import subprocess
import threading
import time
from ctypes import wintypes
from typing import Callable, Optional, Tuple

from loguru import logger

from src.platform.constants import CMD_IPCONFIG, CMD_POWERSHELL, CMD_ROUTE
from src.platform.factory import get_process_adapter
from src.platform.interfaces import INetworkAdapter
from src.utils.ip_classification import parse_address

# Windows IP Helper API constants (GetAdaptersAddresses)
GAA_FLAG_INCLUDE_PREFIX = 0x10
GAA_FLAG_SKIP_ANYCAST = 0x02
GAA_FLAG_SKIP_MULTICAST = 0x04
MAX_ADAPTER_ADDRESS_LENGTH = 8

# IF_TYPE values (from ipifcons.h)
IF_TYPE_ETHERNET_CSMACD = 6
IF_TYPE_IEEE80211 = 71
IF_TYPE_TUNNEL = 131

# MIB_IF_OPER_STATUS
IfOperStatusUp = 1


class _SOCKADDR(ctypes.Structure):
    _fields_ = [("sa_family", ctypes.c_ushort), ("sa_data", ctypes.c_char * 14)]


class _SOCKET_ADDRESS(ctypes.Structure):
    _fields_ = [("lpSockaddr", ctypes.POINTER(_SOCKADDR)), ("iSockaddrLength", ctypes.c_int)]


class _IP_ADAPTER_UNICAST_ADDRESS(ctypes.Structure):
    pass


_IP_ADAPTER_UNICAST_ADDRESS._fields_ = [
    ("Length", ctypes.c_ulong),
    ("Flags", ctypes.c_ulong),
    ("Next", ctypes.POINTER(_IP_ADAPTER_UNICAST_ADDRESS)),
    ("Address", _SOCKET_ADDRESS),
    ("PrefixOrigin", ctypes.c_int),
    ("SuffixOrigin", ctypes.c_int),
    ("DadState", ctypes.c_int),
    ("ValidLifetime", ctypes.c_ulong),
    ("PreferredLifetime", ctypes.c_ulong),
    ("LeaseLifetime", ctypes.c_ulong),
    ("OnLinkPrefixLength", ctypes.c_ubyte),
]


class _IP_ADAPTER_GATEWAY_ADDRESS(ctypes.Structure):
    pass


_IP_ADAPTER_GATEWAY_ADDRESS._fields_ = [
    ("Length", ctypes.c_ulong),
    ("Flags", ctypes.c_ulong),
    ("Next", ctypes.POINTER(_IP_ADAPTER_GATEWAY_ADDRESS)),
    ("Address", _SOCKET_ADDRESS),
]


class _IP_ADAPTER_ADDRESSES(ctypes.Structure):
    pass


_IP_ADAPTER_ADDRESSES._fields_ = [
    ("Length", ctypes.c_ulong),
    ("IfIndex", ctypes.c_ulong),
    ("Next", ctypes.POINTER(_IP_ADAPTER_ADDRESSES)),
    ("AdapterName", ctypes.c_char_p),
    ("FirstUnicastAddress", ctypes.POINTER(_IP_ADAPTER_UNICAST_ADDRESS)),
    ("FirstAnycastAddress", ctypes.c_void_p),
    ("FirstMulticastAddress", ctypes.c_void_p),
    ("FirstDnsServerAddress", ctypes.c_void_p),
    ("DnsSuffix", ctypes.c_wchar_p),
    ("Description", ctypes.c_wchar_p),
    ("FriendlyName", ctypes.c_wchar_p),
    ("PhysicalAddress", ctypes.c_ubyte * MAX_ADAPTER_ADDRESS_LENGTH),
    ("PhysicalAddressLength", ctypes.c_ulong),
    ("Flags", ctypes.c_ulong),
    ("Mtu", ctypes.c_ulong),
    ("IfType", ctypes.c_int),
    ("OperStatus", ctypes.c_int),
    ("Ipv6IfIndex", ctypes.c_ulong),
    ("ZoneIndices", ctypes.c_ulong * 16),
    ("FirstPrefix", ctypes.c_void_p),
    ("TransmitLinkSpeed", ctypes.c_ulonglong),
    ("ReceiveLinkSpeed", ctypes.c_ulonglong),
    ("FirstWinsServerAddress", ctypes.c_void_p),
    ("FirstGatewayAddress", ctypes.POINTER(_IP_ADAPTER_GATEWAY_ADDRESS)),
    ("Ipv4Metric", ctypes.c_ulong),
    ("Ipv6Metric", ctypes.c_ulong),
    ("Luid", ctypes.c_ulonglong),
    ("Dhcpv4Server", _SOCKET_ADDRESS),
    ("CompartmentId", ctypes.c_ulong),
    ("NetworkGuid", ctypes.c_ubyte * 16),
    ("ConnectionType", ctypes.c_int),
    ("TunnelType", ctypes.c_int),
    ("Dhcpv6Server", _SOCKET_ADDRESS),
    ("Dhcpv6ClientDuid", ctypes.c_ubyte * 130),
    ("Dhcpv6ClientDuidLength", ctypes.c_ulong),
    ("Dhcpv6Iaid", ctypes.c_ulong),
]


VIRTUAL_ADAPTER_KEYWORDS = (
    "tap",
    "wintun",
    "singtun",
    "wireguard",
    "tailscale",
    "zerotier",
    "warp",
    "cloudflare",
    "nordlynx",
    "openvpn",
    "sing-box",
    "xray",
    "hyper-v",
    "virtualbox",
    "vmware",
    "vethernet",
    "npcap",
    "loopback",
    "vpn",
    "tunnel",
    "dummy",
    "xenray",
    "xenray-tun",
)


# One PowerShell process for both halves of the route decision: routes carry
# RouteMetric, interfaces carry InterfaceMetric, and Windows prefers a default
# route by EffectiveMetric = RouteMetric + InterfaceMetric. JSON keeps the output
# locale-independent, unlike route print / netsh tables.
_ROUTE_TABLE_SCRIPT = (
    "[pscustomobject]@{"
    "routes = @(Get-NetRoute -ErrorAction SilentlyContinue | "
    "Select-Object AddressFamily,DestinationPrefix,InterfaceIndex,InterfaceAlias,NextHop,RouteMetric);"
    "interfaces = @(Get-NetIPInterface -ErrorAction SilentlyContinue | "
    "Select-Object AddressFamily,InterfaceIndex,InterfaceMetric)"
    "} | ConvertTo-Json -Depth 3 -Compress"
)

# Get-NetRoute and Get-NetIPInterface serialise AddressFamily as an enum whose
# IPv6 value is 23, not 6. Unknown values are skipped, never assumed to be IPv4:
# that assumption is what hid a live IPv6 default route on this host.
_ADDRESS_FAMILY = {
    2: 4,
    4: 4,
    23: 6,
    6: 6,
    "IPv4": 4,
    "IPv6": 6,
    "ipv4": 4,
    "ipv6": 6,
}


def _address_family(value) -> Optional[int]:
    """Map an AddressFamily value to 4/6, or None when it is not a known form."""
    family = _ADDRESS_FAMILY.get(value)
    if family is None:
        logger.debug(f"[WindowsNetworkAdapter] ignoring unknown AddressFamily {value!r}")
    return family


def _read_route_table_iphlpapi() -> Optional[list[dict]]:
    """Read Windows IPv4/IPv6 routes + interface metrics via IP Helper API (<1 ms).

    Returns ``None`` if the Win32 API is unavailable or fails so the caller
    can fall back to PowerShell ``Get-NetRoute``.
    """
    if os.name != "nt":
        return None
    try:
        iphlpapi = ctypes.windll.iphlpapi

        class _SOCKADDR_IN(ctypes.Structure):
            _fields_ = [
                ("sin_family", ctypes.c_ushort),
                ("sin_port", ctypes.c_ushort),
                ("sin_addr", ctypes.c_ubyte * 4),
                ("sin_zero", ctypes.c_ubyte * 8),
            ]

        class _SOCKADDR_IN6(ctypes.Structure):
            _fields_ = [
                ("sin6_family", ctypes.c_ushort),
                ("sin6_port", ctypes.c_ushort),
                ("sin6_flowinfo", wintypes.DWORD),
                ("sin6_addr", ctypes.c_ubyte * 16),
                ("sin6_scope_id", wintypes.DWORD),
            ]

        class _SOCKADDR_INET(ctypes.Union):
            _fields_ = [
                ("Ipv4", _SOCKADDR_IN),
                ("Ipv6", _SOCKADDR_IN6),
                ("si_family", ctypes.c_ushort),
            ]

        class _IP_ADDRESS_PREFIX(ctypes.Structure):
            _fields_ = [
                ("Prefix", _SOCKADDR_INET),
                ("PrefixLength", ctypes.c_ubyte),
            ]

        class _MIB_IPFORWARD_ROW2(ctypes.Structure):
            _fields_ = [
                ("InterfaceLuid", ctypes.c_uint64),
                ("InterfaceIndex", wintypes.DWORD),
                ("DestinationPrefix", _IP_ADDRESS_PREFIX),
                ("NextHop", _SOCKADDR_INET),
                ("SitePrefixLength", ctypes.c_ubyte),
                ("ValidLifetime", wintypes.DWORD),
                ("PreferredLifetime", wintypes.DWORD),
                ("Metric", wintypes.DWORD),
                ("Protocol", ctypes.c_int),
                ("Loopback", ctypes.c_ubyte),
                ("AutoconfigureAddress", ctypes.c_ubyte),
                ("Publish", ctypes.c_ubyte),
                ("Immortal", ctypes.c_ubyte),
                ("Age", wintypes.DWORD),
                ("Origin", ctypes.c_int),
            ]

        class _MIB_IPINTERFACE_ROW(ctypes.Structure):
            _fields_ = [
                ("Family", ctypes.c_ushort),
                ("InterfaceLuid", ctypes.c_uint64),
                ("InterfaceIndex", wintypes.DWORD),
                ("MaxReassemblySize", wintypes.DWORD),
                ("InterfaceIdentifier", ctypes.c_uint64),
                ("MinRouterAdvertisementInterval", wintypes.DWORD),
                ("MaxRouterAdvertisementInterval", wintypes.DWORD),
                ("AdvertisingEnabled", ctypes.c_ubyte),
                ("ForwardingEnabled", ctypes.c_ubyte),
                ("WeakHostSend", ctypes.c_ubyte),
                ("WeakHostReceive", ctypes.c_ubyte),
                ("UseAutomaticMetric", ctypes.c_ubyte),
                ("UseNeighborUnreachabilityDetection", ctypes.c_ubyte),
                ("ManagedAddressConfigurationSupported", ctypes.c_ubyte),
                ("OtherStatefulConfigurationSupported", ctypes.c_ubyte),
                ("AdvertiseDefaultRoute", ctypes.c_ubyte),
                ("RouterDiscoveryBehavior", ctypes.c_int),
                ("DadTransmits", wintypes.DWORD),
                ("BaseReachableTime", wintypes.DWORD),
                ("RetransmitTime", wintypes.DWORD),
                ("PathMtuDiscoveryTimeout", wintypes.DWORD),
                ("LinkLocalAddressBehavior", ctypes.c_int),
                ("LinkLocalAddressTimeout", wintypes.DWORD),
                ("ZoneIndices", wintypes.DWORD * 16),
                ("SitePrefixLength", wintypes.DWORD),
                ("Metric", wintypes.DWORD),
                ("NlMtu", wintypes.DWORD),
                ("Connected", ctypes.c_ubyte),
                ("SupportsWakeUpPatterns", ctypes.c_ubyte),
                ("SupportsNeighborDiscovery", ctypes.c_ubyte),
                ("SupportsRouterDiscovery", ctypes.c_ubyte),
                ("ReachableTime", wintypes.DWORD),
                ("TransmitOffload", ctypes.c_ubyte),
                ("ReceiveOffload", ctypes.c_ubyte),
                ("DisableDefaultRoutes", ctypes.c_ubyte),
            ]

        def _fmt_addr(sa: _SOCKADDR_INET) -> tuple[Optional[int], Optional[str]]:
            fam = sa.si_family
            if fam == 2:
                return 4, str(ipaddress.IPv4Address(bytes(sa.Ipv4.sin_addr)))
            if fam == 23:
                return 6, str(ipaddress.IPv6Address(bytes(sa.Ipv6.sin6_addr)))
            return None, None

        p_if = ctypes.c_void_p()
        if iphlpapi.GetIpInterfaceTable(0, ctypes.byref(p_if)) != 0 or not p_if.value:
            return None
        try:
            n_if = ctypes.c_uint32.from_address(p_if.value).value
            if_arr = (_MIB_IPINTERFACE_ROW * n_if).from_address(p_if.value + 8)
            interface_metrics: dict[tuple[int, int], int] = {}
            for row in if_arr:
                fam = _address_family(row.Family)
                if fam is not None:
                    interface_metrics[(fam, int(row.InterfaceIndex))] = int(row.Metric)
        finally:
            iphlpapi.FreeMibTable(p_if)

        p_rt = ctypes.c_void_p()
        if iphlpapi.GetIpForwardTable2(0, ctypes.byref(p_rt)) != 0 or not p_rt.value:
            return None
        try:
            n_rt = ctypes.c_uint32.from_address(p_rt.value).value
            rt_arr = (_MIB_IPFORWARD_ROW2 * n_rt).from_address(p_rt.value + 8)
            aliases: dict[int, Optional[str]] = {}
            alias_buf = ctypes.create_unicode_buffer(257)
            rows: list[dict] = []
            for row in rt_arr:
                fam, dst_ip = _fmt_addr(row.DestinationPrefix.Prefix)
                if fam is None or dst_ip is None:
                    continue
                _, gw_ip = _fmt_addr(row.NextHop)
                luid = int(row.InterfaceLuid)
                if luid not in aliases:
                    luid_val = ctypes.c_uint64(luid)
                    if iphlpapi.ConvertInterfaceLuidToAlias(ctypes.byref(luid_val), alias_buf, 257) == 0:
                        aliases[luid] = alias_buf.value
                    else:
                        aliases[luid] = None
                ifindex = int(row.InterfaceIndex)
                route_metric = int(row.Metric)
                interface_metric = interface_metrics.get((fam, ifindex), 0)
                rows.append(
                    {
                        "family": fam,
                        "destination": f"{dst_ip}/{int(row.DestinationPrefix.PrefixLength)}",
                        "interface": aliases[luid],
                        "ifindex": ifindex,
                        "gateway": gw_ip,
                        "metric": route_metric,
                        "interface_metric": interface_metric,
                        "effective_metric": route_metric + interface_metric,
                    }
                )
            return rows
        finally:
            iphlpapi.FreeMibTable(p_rt)
    except Exception as e:
        logger.debug(f"[WindowsNetworkAdapter] IP Helper route table failed, falling back to PowerShell: {e}")
        return None


def _read_route_table_powershell() -> list[dict]:
    """PowerShell ``Get-NetRoute`` fallback for :func:`read_route_table`."""
    try:
        adapter = get_process_adapter()
        completed = subprocess.run(
            [CMD_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", _ROUTE_TABLE_SCRIPT],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=adapter.get_subprocess_flags(),
            startupinfo=adapter.get_startupinfo(),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if completed.returncode != 0 or not completed.stdout.strip():
        return []
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return []
    if isinstance(payload, list):  # a bare route array
        payload = {"routes": payload}
    elif "routes" not in payload and "interfaces" not in payload:  # a single route object
        payload = {"routes": [payload]}

    interface_metrics = {}
    for item in payload.get("interfaces") or []:
        family = _address_family(item.get("AddressFamily"))
        if family is None:
            continue
        interface_metrics[(family, item.get("InterfaceIndex"))] = item.get("InterfaceMetric") or 0

    rows = []
    for item in payload.get("routes") or []:
        family = _address_family(item.get("AddressFamily"))
        if family is None:
            continue
        route_metric = item.get("RouteMetric") or 0
        interface_metric = interface_metrics.get((family, item.get("InterfaceIndex")), 0)
        rows.append(
            {
                "family": family,
                "destination": item.get("DestinationPrefix"),
                "interface": item.get("InterfaceAlias"),
                "ifindex": item.get("InterfaceIndex"),
                "gateway": item.get("NextHop"),
                "metric": route_metric,
                "interface_metric": interface_metric,
                "effective_metric": route_metric + interface_metric,
            }
        )
    return rows


def read_route_table() -> list[dict]:
    """Windows routes with effective metrics, in the shared row shape.

    ``effective_metric`` is ``RouteMetric + InterfaceMetric`` for the interface
    the route leaves by; ``metric`` stays the raw RouteMetric so callers can see
    both halves. Uses the IP Helper API (<1 ms, zero subprocesses) with a
    PowerShell ``Get-NetRoute`` fallback.
    """
    rows = _read_route_table_iphlpapi()
    if rows is not None:
        return rows
    return _read_route_table_powershell()


def _is_virtual_adapter(name: str, desc: str) -> bool:
    """True if adapter name or description contains virtual/tunnel device markers."""
    target = f"{name} {desc}".lower()
    return any(kw in target for kw in VIRTUAL_ADAPTER_KEYWORDS)


def _is_physical_iftype(iftype: int) -> bool:
    """True for genuinely physical link types (Ethernet / IEEE 802.11)."""
    return iftype in (IF_TYPE_ETHERNET_CSMACD, IF_TYPE_IEEE80211)


def get_physical_nic_candidates() -> list[dict]:
    """Enumerate genuinely physical, up, gateway-bearing adapters via IP Helper API.

    Explicitly excludes virtual adapters (TAP, WinTUN, WireGuard, Tailscale, Hyper-V).
    Returns a list of ``{"name", "ip", "iftype", "operstatus", "gateway", "metric"}``
    sorted by IPv4 metric.
    """
    if not hasattr(ctypes, "windll"):
        return []
    try:
        iphlpapi = ctypes.windll.iphlpapi
    except Exception:
        return []

    get_adapters = iphlpapi.GetAdaptersAddresses
    get_adapters.restype = wintypes.DWORD
    get_adapters.argtypes = [
        wintypes.ULONG,  # Family (AF_INET = 2)
        wintypes.DWORD,  # Flags
        ctypes.c_void_p,  # Reserved
        ctypes.POINTER(_IP_ADAPTER_ADDRESSES),
        ctypes.POINTER(wintypes.ULONG),
    ]

    AF_INET = socket.AF_INET  # 2
    buflen = wintypes.ULONG(15000)
    buf = ctypes.create_string_buffer(buflen.value)
    iters = 0
    while True:
        r = get_adapters(
            AF_INET,
            GAA_FLAG_INCLUDE_PREFIX | GAA_FLAG_SKIP_ANYCAST | GAA_FLAG_SKIP_MULTICAST | 0x0080,
            None,
            ctypes.cast(buf, ctypes.POINTER(_IP_ADAPTER_ADDRESSES)),
            ctypes.byref(buflen),
        )
        if r == 0:
            break
        if r == 111:  # ERROR_BUFFER_OVERFLOW
            buf = ctypes.create_string_buffer(buflen.value)
            iters += 1
            if iters > 4:
                return []
            continue
        return []  # other error

    result = []
    adapter = ctypes.cast(buf, ctypes.POINTER(_IP_ADAPTER_ADDRESSES))
    while adapter:
        a = adapter.contents
        name = a.FriendlyName or ""
        desc = a.Description or ""

        # Physical link type only (Ethernet / 802.11) AND not an enumerated virtual/VPN adapter
        if _is_physical_iftype(a.IfType) and a.OperStatus == IfOperStatusUp and not _is_virtual_adapter(name, desc):
            # First usable IPv4 unicast address
            ip = None
            ua = a.FirstUnicastAddress
            while ua:
                u = ua.contents
                sock = u.Address.lpSockaddr
                if sock and sock.contents.sa_family == AF_INET:
                    raw = ctypes.string_at(ctypes.addressof(sock.contents) + 4, 4)
                    cand_ip = socket.inet_ntoa(raw)
                    if not _is_loopback_or_nonlan(cand_ip):
                        ip = cand_ip
                        break
                ua = u.Next

            # Extract default gateway IP string
            gateway_ip = None
            ga = a.FirstGatewayAddress
            while ga:
                g = ga.contents
                sock = g.Address.lpSockaddr
                if sock and sock.contents.sa_family == AF_INET:
                    raw = ctypes.string_at(ctypes.addressof(sock.contents) + 4, 4)
                    cand_gw = socket.inet_ntoa(raw)
                    if not _is_loopback_or_nonlan(cand_gw) and not is_own_tun_address(cand_gw):
                        gateway_ip = cand_gw
                        break
                ga = g.Next

            adapter_guid = a.AdapterName.decode("latin1") if a.AdapterName else ""
            if ip and gateway_ip:
                result.append(
                    {
                        "name": name,
                        "guid": adapter_guid,
                        "ip": ip,
                        "ifindex": a.IfIndex,
                        "iftype": a.IfType,
                        "operstatus": a.OperStatus,
                        "gateway": gateway_ip,
                        "metric": getattr(a, "Ipv4Metric", 999),
                    }
                )
        adapter = a.Next

    result.sort(key=lambda c: c.get("metric", 999))
    return result


# DNS probe target for the default-route egress source address (any routable
# destination; the kernel answers with the real source IP).
EGRESS_PROBE_TARGET = ("8.8.8.8", 80)
EGRESS_PROBE_TIMEOUT = 0.5

ROUTE_COMMAND_TIMEOUT = 5  # seconds
IPCONFIG_COMMAND_TIMEOUT = 5  # seconds


def is_own_tun_address(ip: str) -> bool:
    """True when *ip* is bound to the XenRay TUN adapter.

    Matched by adapter identity (the TUN's own name constant) rather than by a
    subnet guess: the TUN network is now allocated per host, so a fixed prefix
    would silently stop matching and let the TUN look like the primary uplink.
    """
    if not ip:
        return False
    try:
        import psutil

        from src.utils.platform_utils import PlatformUtils

        tun_name = PlatformUtils.get_tun_interface_name().lower()
        for name, addrs in psutil.net_if_addrs().items():
            if name.lower() != tun_name:
                continue
            return any(parse_address(addr.address) is not None and addr.address.split("%")[0] == ip for addr in addrs)
    except Exception as e:
        logger.debug(f"[WindowsNetworkAdapter] TUN address check failed for {ip}: {e}")
    return False


def _is_loopback_or_nonlan(ip: str) -> bool:
    """True when *ip* is not a usable unicast site-local LAN address.

    Systemic via ``ipaddress`` — loopback / link-local / multicast excluded;
    ordinary private LANs kept.  Never string-prefix matching.
    """
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return True
    if a.version != 4:
        return True
    if a.is_loopback or a.is_link_local or a.is_multicast:
        return True
    return False


def _is_valid_ip(ip: str) -> bool:
    """Check if string is a valid IPv4 address (systemic via ipaddress)."""
    try:
        return ipaddress.ip_address(ip).version == 4
    except ValueError:
        return False


def _get_subnet(ip: str) -> str:
    """IPv4 /24 subnet for *ip* (``x.y.z.0/24``); ``ip/32`` when invalid.

    The old NetworkInterfaceDetector assumed /24 for route-table candidates;
    kept for backward-compatible get_primary_interface output shape.
    """
    try:
        a = ipaddress.ip_address(ip)
        if a.version != 4:
            return f"{ip}/32"
    except ValueError:
        return f"{ip}/32"
    parts = ip.split(".")
    return f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"


# NetIPAddressAddressState: ConvertTo-Json emits the number, not the name.
_IPV6_PREFERRED = 4
_IPV6_USABLE_STATES = (4, "Preferred")


class WindowsNetworkAdapter(INetworkAdapter):
    """Physical NIC discovery via IP Helper API (GetAdaptersAddresses)."""

    _route_table_cache: Optional[tuple] = None

    def get_physical_nic_candidates(self) -> list[dict]:
        return get_physical_nic_candidates()

    def get_route_table(self) -> list[dict]:
        """Windows route table (cached briefly: a connect reads it several times)."""
        now = time.monotonic()
        if self._route_table_cache and now - self._route_table_cache[0] < 3.0:
            return self._route_table_cache[1]
        rows = read_route_table()
        self._route_table_cache = (now, rows)
        return rows

    def get_physical_lan_ip(self) -> Optional[str]:
        """Primary physical LAN IPv4 from IP Helper + default-route egress."""
        # 1. IP Helper physical candidates.
        try:
            for cand in self.get_physical_nic_candidates():
                ip = cand.get("ip")
                if ip and not _is_loopback_or_nonlan(ip):
                    logger.debug(f"[WindowsNetworkAdapter] LAN IP candidate: {ip} ({cand.get('name')})")
                    return ip
        except Exception as e:
            logger.debug(f"[WindowsNetworkAdapter] IP Helper LAN discovery unavailable: {e}")
        # 2. OS default-route source address.
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(EGRESS_PROBE_TIMEOUT)
            s.connect(EGRESS_PROBE_TARGET)
            ip = s.getsockname()[0]
            s.close()
            if not _is_loopback_or_nonlan(ip):
                logger.debug(f"[WindowsNetworkAdapter] LAN IP candidate (default route): {ip}")
                return ip
        except Exception as e:
            logger.debug(f"[WindowsNetworkAdapter] Default-route LAN discovery failed: {e}")
        return None

    def get_system_dns_servers(self) -> list[str]:
        """System DNS servers (IPv4) — used for DIRECT-routed domains.

        Reads the active adapter's DNS via ``Get-DnsClientServerAddress``
        (or ``ipconfig`` fallback); POSIX via resolv.conf / scutil.  These are
        LOCAL resolvers (router/gateway) — the right choice for direct domains
        on networks where foreign DNS (8.8.8.8 / 1.1.1.1) is blocked or
        tampered with (e.g. Iran).
        """
        servers: list = []
        try:
            if os.name == "nt":
                try:
                    out = subprocess.run(
                        [
                            CMD_POWERSHELL,
                            "-NoProfile",
                            "-Command",
                            "Get-DnsClientServerAddress -AddressFamily IPv4 | "
                            "Where-Object {$_.ServerAddresses.Count -gt 0} | "
                            "ForEach-Object {$_.ServerAddresses} | Select-Object -Unique",
                        ],
                        capture_output=True,
                        text=True,
                        timeout=5,
                        creationflags=get_process_adapter().get_subprocess_flags(),
                        startupinfo=get_process_adapter().get_startupinfo(),
                    )
                    for line in (out.stdout or "").splitlines():
                        line = line.strip()
                        # Skip the TUN adapter's own subnet DNS if present —
                        # that loops back into sing-box (systemic via the
                        # TUN subnet, never a string prefix).
                        if line and not is_own_tun_address(line):
                            servers.append(line)
                except Exception:
                    pass
                # Fallback: ipconfig
                if not servers:
                    out = subprocess.run(
                        [CMD_IPCONFIG, "/all"],
                        capture_output=True,
                        text=True,
                        timeout=5,
                        creationflags=get_process_adapter().get_subprocess_flags(),
                        startupinfo=get_process_adapter().get_startupinfo(),
                    )
                    lines = (out.stdout or "").splitlines()
                    for i, line in enumerate(lines):
                        if "DNS Servers" in line and i + 1 < len(lines):
                            nxt = lines[i + 1].strip()
                            if nxt and nxt[0].isdigit():
                                servers.append(nxt.split()[0])
            elif os.name == "posix":
                if os.uname().sysname == "Darwin":
                    out = subprocess.run(["scutil", "--dns"], capture_output=True, text=True, timeout=5)
                    for line in (out.stdout or "").splitlines():
                        line = line.strip()
                        if "nameserver" in line and "[" not in line:
                            parts = line.split()
                            if len(parts) >= 2:
                                servers.append(parts[-1])
                else:
                    with open("/etc/resolv.conf") as f:
                        for line in f:
                            parts = line.split()
                            if len(parts) >= 2 and parts[0] == "nameserver":
                                servers.append(parts[1])
        except Exception:
            pass
        return servers

    def get_primary_interface(self) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
        """(name, ip, subnet, gateway) of the default-route interface.

        IP Helper candidates first (systemic: IF_TYPE + OperStatus + gateway),
        then the OS route table for the default gateway.
        """
        # 1. IP Helper physical candidates — systemic, no name blacklists.
        try:
            for cand in self.get_physical_nic_candidates():
                ip = cand.get("ip")
                gateway = cand.get("gateway")
                if ip and gateway:
                    subnet = _get_subnet(ip)
                    logger.info(
                        f"[WindowsNetworkAdapter] Detected primary interface: "
                        f"{cand.get('name')} ({ip}, {subnet}, gateway)"
                    )
                    return cand.get("name"), ip, subnet, gateway
        except Exception as e:
            logger.debug(f"[WindowsNetworkAdapter] IP Helper primary-interface detection failed: {e}")

        # 2. OS route table — default gateway picks the physical NIC.
        try:
            result = subprocess.run(
                [CMD_ROUTE, "print", "0.0.0.0"],
                capture_output=True,
                text=True,
                timeout=ROUTE_COMMAND_TIMEOUT,
                check=False,
                creationflags=get_process_adapter().get_subprocess_flags(),
                startupinfo=get_process_adapter().get_startupinfo(),
            )
            if result.returncode != 0:
                logger.error(f"[WindowsNetworkAdapter] Failed to get route table: {result.stderr}")
                return None, None, None, None
            # Looking for line like: "0.0.0.0  0.0.0.0  192.168.1.1  192.168.1.10  25"
            for line in result.stdout.split("\n"):
                if "0.0.0.0" in line and line.count("0.0.0.0") >= 2:
                    parts = line.split()
                    if len(parts) >= 4:
                        gateway = parts[2]
                        interface_ip = parts[3]
                        if not _is_valid_ip(gateway) or not _is_valid_ip(interface_ip):
                            continue
                        # TUN adapters carry no default gateway (IP Helper
                        # already filtered them); skip if one slipped in.
                        if is_own_tun_address(interface_ip):
                            logger.warning(f"[WindowsNetworkAdapter] Ignored potential TUN interface: {interface_ip}")
                            continue
                        interface_name = self._get_interface_name(interface_ip)
                        subnet = _get_subnet(interface_ip)
                        logger.info(
                            f"[WindowsNetworkAdapter] Detected primary interface: "
                            f"{interface_name} ({interface_ip}, {subnet}, {gateway})"
                        )
                        return interface_name, interface_ip, subnet, gateway
            logger.warning("[WindowsNetworkAdapter] Could not detect primary interface from route table")
            return None, None, None, None
        except subprocess.TimeoutExpired:
            logger.error("[WindowsNetworkAdapter] Timeout while getting route table")
            return None, None, None, None
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"[WindowsNetworkAdapter] Error detecting primary interface: {e}")
            return None, None, None, None
        except Exception as e:
            logger.error(f"[WindowsNetworkAdapter] Unexpected error detecting primary interface: {e}")
            return None, None, None, None

    # -- internals -----------------------------------------------------
    @staticmethod
    def _get_interface_name(ip: str) -> Optional[str]:
        """Get interface name from IP address using ipconfig."""
        if not _is_valid_ip(ip):
            return None

        try:
            result = subprocess.run(
                [CMD_IPCONFIG],
                capture_output=True,
                text=True,
                timeout=IPCONFIG_COMMAND_TIMEOUT,
                check=False,
                creationflags=get_process_adapter().get_subprocess_flags(),
                startupinfo=get_process_adapter().get_startupinfo(),
            )
            if result.returncode != 0:
                logger.warning("[WindowsNetworkAdapter] Failed to run ipconfig")
                return None

            # Parse ipconfig output
            current_adapter = None
            for line in result.stdout.split("\n"):
                # Check for adapter name
                if "adapter" in line.lower():
                    match = re.search(r"adapter (.+?):", line, re.IGNORECASE)
                    if match:
                        current_adapter = match.group(1).strip()
                # Check for IPv4 address
                if "IPv4 Address" in line and ip in line:
                    return current_adapter
            return None
        except subprocess.TimeoutExpired:
            logger.warning("[WindowsNetworkAdapter] Timeout while running ipconfig")
            return None
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"[WindowsNetworkAdapter] Error getting interface name: {e}")
            return None
        except Exception as e:
            logger.error(f"[WindowsNetworkAdapter] Unexpected error getting interface name: {e}")
            return None

    def ping_mtu(self, host: str, payload_size: int, timeout: int) -> bool:
        """Ping host with Don't Fragment (DF) flag set for the given payload size on Windows."""
        try:
            cmd = [
                "ping",
                "-n",
                "1",
                "-w",
                str(timeout * 1000),
                "-f",
                "-l",
                str(payload_size),
                host,
            ]
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout + 1,
                creationflags=get_process_adapter().get_subprocess_flags(),
                startupinfo=get_process_adapter().get_startupinfo(),
                check=False,
            )
            return result.returncode == 0
        except Exception as e:
            logger.debug(f"[WindowsNetworkAdapter] MTU ping failed for size {payload_size}: {e}")
            return False

    def is_interface_ready(self, interface_name: str, expected_ip: Optional[str] = None) -> bool:
        """Check if a network interface is created, up, and bound to the expected IP."""
        import psutil

        target_lower = interface_name.lower()
        aliases = (target_lower, "singtun", "xenray-tun", "tun0", "utun9", "sing-tun")

        try:
            addrs = psutil.net_if_addrs()
            stats = psutil.net_if_stats()

            found_iface = None
            for iface in addrs:
                ilow = iface.lower()
                if ilow in aliases or any(a in ilow for a in ("singtun", "xenray-tun")):
                    found_iface = iface
                    break

            if not found_iface:
                return False

            if expected_ip:
                expected = parse_address(expected_ip.split("/")[0])
                if expected is None:
                    return False
                # Family-agnostic and normalised. psutil reports IPv4 as AF_INET
                # and IPv6 as AF_INET6 with a %scope suffix, so filtering on
                # AF_INET and comparing raw strings meant an expected ULA could
                # never match: IPv4 became ready, IPv6 never did.
                observed = [parse_address(a.address.split("%")[0]) for a in addrs[found_iface]]
                if not any(value == expected for value in observed if value is not None):
                    return False
                if expected.version == 6 and not self.is_ipv6_address_usable(found_iface, expected):
                    return False

            if_stat = stats.get(found_iface)
            if if_stat and not if_stat.isup:
                return False

            return True
        except Exception as e:
            logger.debug(f"[WindowsNetworkAdapter] Error checking interface readiness: {e}")
            return False

    def get_interface_addresses(self, interface_name: str) -> list[str]:
        """Every address bound to the TUN adapter — readiness diagnostics only."""
        import psutil

        target = interface_name.lower()
        try:
            for name, addrs in psutil.net_if_addrs().items():
                low = name.lower()
                if low == target or "singtun" in low or "xenray-tun" in low:
                    return [a.address for a in addrs]
        except Exception as e:
            logger.debug(f"[WindowsNetworkAdapter] address enumeration failed: {e}")
        return []

    def is_ipv6_address_usable(self, interface_name: str, address) -> bool:
        """False only when Windows says the address is not usable *yet*.

        A fresh address stays ``Tentative`` until duplicate-address detection
        finishes; presence alone would then report a tunnel that carries no
        IPv6. An unreadable state is a pass — missing evidence is not evidence
        against the adapter.
        """
        script = (
            f"Get-NetIPAddress -InterfaceAlias '{interface_name}' -AddressFamily IPv6 "
            "-ErrorAction Stop | Select-Object IPAddress,AddressState | ConvertTo-Json -Compress"
        )
        try:
            out = subprocess.run(
                [CMD_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=get_process_adapter().get_subprocess_flags(),
            )
        except (OSError, subprocess.SubprocessError):
            return True
        if out.returncode != 0 or not (out.stdout or "").strip():
            return True
        try:
            rows = json.loads(out.stdout)
        except ValueError:
            return True
        for row in rows if isinstance(rows, list) else [rows]:
            if parse_address(str(row.get("IPAddress", "")).split("%")[0]) == address:
                # ConvertTo-Json serialises the enum as its number: 4 = Preferred,
                # 1 = Tentative, 2 = Deprecated, 3 = Duplicate.
                return row.get("AddressState", _IPV6_PREFERRED) in _IPV6_USABLE_STATES
        return True

    def __init__(self):
        self._watcher: Optional[WindowsInterfaceWatcher] = None

    def start_interface_watcher(self, on_change_callback: Callable[[], None]) -> None:
        """Start background interface watcher using NotifyIpInterfaceChange (with polling fallback)."""
        self.stop_interface_watcher()
        self._watcher = WindowsInterfaceWatcher(on_change_callback)
        self._watcher.start()

    def stop_interface_watcher(self) -> None:
        """Stop background interface watcher."""
        if self._watcher:
            self._watcher.stop()
            self._watcher = None


class WindowsInterfaceWatcher:
    """Watches for physical network interface / IP / link status changes on Windows.

    Uses Win32 NotifyIpInterfaceChange with a 1.5s debounce and physical NIC state
    filtering to suppress internal TUN route/adapter mutations and echo loops.
    Falls back to 5-second polling if NotifyIpInterfaceChange is unavailable.
    """

    DEBOUNCE_SECONDS = 1.5

    # Sentinel returned when no physical adapter with a default gateway is found
    # (cable unplugged, WiFi disconnected, etc.). Using a distinct sentinel lets
    # _debounced_handler distinguish "network down" from "query failed".
    _NETWORK_DOWN = ("__down__", None, -1)

    def __init__(self, callback: Callable[[], None]):
        self._callback = callback
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._notification_handle = ctypes.c_void_p(0)
        self._cb_func = None
        self._debounce_timer: Optional[threading.Timer] = None
        self._timer_lock = threading.Lock()
        self._last_physical_state: Optional[tuple] = None

    def _get_current_physical_state(self) -> tuple:
        """Query the primary physical adapter state (GUID/name, gateway, ifindex).

        Returns:
            A 3-tuple ``(guid_or_name, gateway, ifindex)`` when a physical
            adapter with a routable gateway exists, or ``_NETWORK_DOWN`` when
            no qualifying adapter is found (cable unplugged / Wi-Fi off / DHCP
            not yet acquired).  Never returns ``None`` — callers can always
            compare against ``_NETWORK_DOWN`` for the "offline" case.
        """
        try:
            candidates = get_physical_nic_candidates()
            if candidates:
                primary = candidates[0]
                return (
                    primary.get("guid") or primary.get("name"),
                    primary.get("gateway"),
                    primary.get("ifindex"),
                )
        except Exception as e:
            logger.debug(f"[WindowsInterfaceWatcher] Error querying physical state: {e}")
        return self._NETWORK_DOWN

    def _debounced_handler(self):
        if self._stop_event.is_set():
            return
        try:
            current_state = self._get_current_physical_state()

            # First event after start: establish baseline. Never fire on the
            # initial sample — that would race with the tunnel coming up.
            if self._last_physical_state is None:
                self._last_physical_state = current_state
                logger.debug(
                    f"[WindowsInterfaceWatcher] Baseline physical state established: "
                    f"{'DOWN (no NIC/gateway)' if current_state == self._NETWORK_DOWN else current_state}"
                )
                return

            # No change at all — this was a TUN/virtual adapter mutation echo.
            if current_state == self._last_physical_state:
                logger.debug(
                    f"[WindowsInterfaceWatcher] Suppressing event: physical state unchanged "
                    f"({'DOWN' if current_state == self._NETWORK_DOWN else str(current_state)})"
                )
                return

            # State changed (includes transitions to/from NETWORK_DOWN).
            old_state = self._last_physical_state
            self._last_physical_state = current_state

            if current_state == self._NETWORK_DOWN:
                logger.info(
                    f"[WindowsInterfaceWatcher] Physical network DISCONNECTED: "
                    f"{old_state} -> DOWN (cable/WiFi unplugged)"
                )
            elif old_state == self._NETWORK_DOWN:
                logger.info(f"[WindowsInterfaceWatcher] Physical network RECONNECTED: " f"DOWN -> {current_state}")
            else:
                logger.info(
                    f"[WindowsInterfaceWatcher] Physical network interface CHANGED: " f"{old_state} -> {current_state}"
                )

            self._callback()
        except Exception as e:
            logger.debug(f"[WindowsInterfaceWatcher] Debounced handler error: {e}")

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._last_physical_state = self._get_current_physical_state()
        logger.debug(f"[WindowsInterfaceWatcher] Starting with initial physical baseline: {self._last_physical_state}")
        self._thread = threading.Thread(target=self._run, daemon=True, name="WindowsInterfaceWatcher")
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        with self._timer_lock:
            if self._debounce_timer is not None:
                self._debounce_timer.cancel()
                self._debounce_timer = None

        if hasattr(ctypes, "windll") and self._notification_handle.value:
            try:
                ctypes.windll.iphlpapi.CancelMibChangeNotify2(self._notification_handle)
            except Exception:
                pass
            self._notification_handle = ctypes.c_void_p(0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    def _run(self):
        use_polling = True
        if hasattr(ctypes, "windll"):
            try:
                iphlpapi = ctypes.windll.iphlpapi
                if hasattr(iphlpapi, "NotifyIpInterfaceChange"):
                    PIPINTERFACE_CHANGE_CALLBACK = ctypes.WINFUNCTYPE(
                        None,
                        ctypes.c_void_p,
                        ctypes.c_void_p,
                        ctypes.c_int,
                    )

                    def _on_ip_change(caller_context, row, notif_type):
                        # Collapse rapid bursts of NotifyIpInterfaceChange into a single 1.5s debounce
                        with self._timer_lock:
                            if self._debounce_timer is not None:
                                self._debounce_timer.cancel()
                            self._debounce_timer = threading.Timer(self.DEBOUNCE_SECONDS, self._debounced_handler)
                            self._debounce_timer.daemon = True
                            self._debounce_timer.start()

                    self._cb_func = PIPINTERFACE_CHANGE_CALLBACK(_on_ip_change)
                    handle = ctypes.c_void_p(0)
                    ret = iphlpapi.NotifyIpInterfaceChange(
                        socket.AF_UNSPEC,  # catch both AF_INET and AF_INET6 events
                        self._cb_func,
                        None,
                        False,
                        ctypes.byref(handle),
                    )
                    if ret == 0:
                        self._notification_handle = handle
                        use_polling = False
                        logger.info("[WindowsInterfaceWatcher] NotifyIpInterfaceChange registered successfully")
            except Exception as e:
                logger.debug(f"[WindowsInterfaceWatcher] Failed NotifyIpInterfaceChange setup: {e}")

        if use_polling:
            while not self._stop_event.is_set():
                self._stop_event.wait(5.0)
                if self._stop_event.is_set():
                    break
                try:
                    self._debounced_handler()
                except Exception as e:
                    logger.debug(f"[WindowsInterfaceWatcher] Polling error: {e}")
        else:
            while not self._stop_event.is_set():
                self._stop_event.wait(2.0)


__all__ = ["WindowsNetworkAdapter", "WindowsInterfaceWatcher"]
