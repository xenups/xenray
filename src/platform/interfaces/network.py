"""Network interface and NIC discovery abstraction contract."""

from __future__ import annotations

import subprocess
from abc import ABC, abstractmethod
from ipaddress import ip_network
from typing import Optional

from src.utils.ip_classification import parse_address


class INetworkAdapter(ABC):
    """Physical-NIC discovery: IP + DNS, no name blacklists or IP heuristics."""

    @abstractmethod
    def get_physical_nic_candidates(self) -> list[dict]:
        """Physical, up, gateway-bearing adapters: [{"name","ip","iftype",
        "operstatus","gateway"}]. Empty when none/unavailable."""

    @abstractmethod
    def get_physical_lan_ip(self) -> Optional[str]:
        """Primary physical LAN IPv4, or None if unavailable (never fabricated)."""

    @abstractmethod
    def get_system_dns_servers(self) -> list[str]:
        """System DNS servers (physical adapters only)."""

    @abstractmethod
    def get_primary_interface(self):
        """(name, ip, subnet, gateway) of the default-route interface."""

    @abstractmethod
    def ping_mtu(self, host: str, payload_size: int, timeout: int) -> bool:
        """Ping host with Don't Fragment (DF) flag set for the given payload size."""

    def is_interface_ready(self, interface_name: str, expected_ip: Optional[str] = None) -> bool:
        """Check if a network interface is created, up, and bound to the expected IP."""
        return False

    def get_interface_addresses(self, interface_name: str) -> list[str]:
        """Every address bound to *interface_name*, for readiness diagnostics."""
        return []

    def get_route_table(self) -> list[dict]:
        """Rows of ``{"family", "destination", "interface", "ifindex", "gateway", "metric"}``.

        Only what the OS actually routes decides whether the host has IPv6 worth
        capturing and which prefixes a TUN network must avoid; adapter names and
        their order say nothing about either. Implementations that cannot
        enumerate routes return an empty list, which callers read as "unknown".
        """
        return _read_posix_route_table()

    def get_ipv6_default_route(self) -> Optional[dict]:
        """The preferred ``::/0`` route, or None when the host has no IPv6 path.

        Windows prefers a default route by route metric *plus* interface metric
        (EffectiveMetric), not by RouteMetric alone, so the comparison reads the
        joined value when the platform provides one. Equal metrics break on
        interface index, which keeps the answer stable across calls.
        """
        candidates = [r for r in self.get_route_table() if r.get("family") == 6 and r.get("destination") == "::/0"]
        if not candidates:
            return None
        return min(
            candidates, key=lambda row: (effective_metric(row), row.get("ifindex") or 0, row.get("interface") or "")
        )

    def start_interface_watcher(self, on_change_callback) -> None:
        """Start listening for network interface changes (link flap, gateway change)."""
        pass

    def stop_interface_watcher(self) -> None:
        """Stop listening for network interface changes."""
        pass


def _run(command: list[str]) -> Optional[str]:
    """stdout when the command *ran* (empty output included), None when it did not.

    The caller must be able to tell "no routes" from "no ``ip`` executable" —
    collapsing both into "" makes a missing tool look like an empty route table
    and silently drops IPv6.
    """
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout


def _read_posix_route_table() -> list[dict]:
    """iproute2 (Linux) or BSD ``netstat -rn`` (macOS) route rows, both families.

    Each family is queried and falls back on its own, so a broken IPv6 invocation
    cannot discard IPv4 rows and vice versa. net-tools needs ``-A inet6`` (its
    ``-f inet6`` silently prints the IPv4 table); BSD needs ``-f inet6``. Both
    are tried, and rows are validated against the requested family, so a table
    that came back unfiltered contributes nothing.
    """
    rows: list[dict] = []
    for family, ip_flag, netstat_family in ((4, "-4", "inet"), (6, "-6", "inet6")):
        output = _run(["ip", ip_flag, "route", "show"])
        if output is not None:
            rows.extend(_parse_ip_route(output, family))
            continue
        for netstat_args in (["-A", netstat_family], ["-f", netstat_family]):
            fallback = _run(["netstat", "-rn", *netstat_args])
            if fallback is None:
                continue
            parsed = _parse_netstat(fallback, family)
            if parsed:
                rows.extend(parsed)
                break
    return rows


def _normalise_destination(destination: str, family: int) -> Optional[str]:
    """A CIDR for a route destination, or None when the token is not one.

    short-cut: BSD netstat prints abbreviated destinations ("127", "link#4");
    only well-formed CIDRs and bare addresses are kept, so those rows are dropped
    rather than guessed. Upgrade if a platform turns out to need them.
    """
    if destination == "default":
        return "::/0" if family == 6 else "0.0.0.0/0"
    if "/" in destination:
        try:
            return str(ip_network(destination, strict=False))
        except ValueError:
            return None
    address = parse_address(destination)
    if address is None or address.version != family:
        return None
    return f"{address}/{address.max_prefixlen}"


def _parse_ip_route(output: str, family: int) -> list[dict]:
    rows = []
    for line in output.splitlines():
        tokens = line.split()
        if not tokens or tokens[0] in ("unreachable", "blackhole", "prohibit", "throw"):
            continue
        destination = _normalise_destination(tokens[0], family)
        if destination is None:
            continue
        row = {
            "family": family,
            "destination": destination,
            "interface": None,
            "ifindex": None,
            "gateway": None,
            "metric": 0,
        }
        for index, token in enumerate(tokens):
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if token == "dev":
                row["interface"] = following
            elif token == "via":
                row["gateway"] = following
            elif token == "metric" and following:
                try:
                    row["metric"] = int(following)
                except ValueError:
                    pass
        rows.append(row)
    return rows


def _parse_netstat(output: str, family: int) -> list[dict]:
    """Rows from net-tools (Linux) or BSD netstat, in either column order.

    Short rows (<4 tokens) and anything whose destination is not a concrete
    prefix of the requested family are dropped, including header lines and a
    table the tool failed to filter.
    """
    rows = []
    for line in output.splitlines():
        tokens = line.split()
        if len(tokens) < 4:
            continue
        text = tokens[0]
        if family == 4 and "." in tokens[2]:  # net-tools: destination + dotted netmask
            text = f"{tokens[0]}/{tokens[2]}"
        destination = _normalise_destination(text, family)
        if destination is None:
            continue
        metric = tokens[3] if tokens[3].isdigit() else 0
        rows.append(
            {
                "family": family,
                "destination": destination,
                "interface": tokens[-1],
                "ifindex": None,
                "gateway": tokens[1],
                "metric": int(metric),
            }
        )
    return rows


def effective_metric(row: dict) -> int:
    """Route preference: the platform's effective metric when it has one.

    Windows: EffectiveMetric = RouteMetric + InterfaceMetric. Linux/macOS rows
    arrive with the metric the kernel would use, so ``metric`` is enough there.
    """
    explicit = row.get("effective_metric")
    if isinstance(explicit, int):
        return explicit
    value = row.get("metric")
    return value if isinstance(value, int) else 0


def effective_route(routes: list, destination: str) -> Optional[dict]:
    """The route the OS would use for *destination*, or None when unknown.

    Longest prefix wins, then the lowest effective metric, then interface index.
    Presence of an address is not the same as a working path: with the LAN
    bypass installed, a broad 172.16.0.0/12 route also covers a 172.19.0.0/30
    TUN subnet, and only the prefix length tells them apart.
    """
    address = parse_address(destination)
    if address is None:
        return None
    matches = []
    for row in routes:
        if row.get("family") != address.version:
            continue
        try:
            network = ip_network(str(row.get("destination")), strict=False)
        except ValueError:
            continue
        if address in network:
            matches.append((network.prefixlen, row))
    if not matches:
        return None
    longest = max(prefixlen for prefixlen, _ in matches)
    best = [row for prefixlen, row in matches if prefixlen == longest]
    return min(best, key=lambda row: (effective_metric(row), row.get("ifindex") or 0, row.get("interface") or ""))
