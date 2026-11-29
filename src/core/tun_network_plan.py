"""Pick the TUN interface networks from what the host is actually using.

A fixed TUN prefix is a collision waiting to happen: 10.0.0.1/16 (the previous
value) overlaps every LAN in 10.0.0.0/16, and a ULA that clashes with a docker
bridge or another VPN takes that route over. This module walks a small pool of
candidates and keeps the first one that overlaps neither an interface prefix nor
a route the OS already installed. The result is stable for as long as the host
state is, which is exactly the lifetime of one connection attempt.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from ipaddress import ip_network
from typing import Iterable, Optional

from src.core.constants import (
    TUN_IPV4_CANDIDATES,
    TUN_IPV6_PREFIXLEN,
    TUN_ULA_ATTEMPTS,
    TUN_ULA_GLOBAL_ID_BITS,
    TUN_ULA_PREFIX,
)
from src.core.logger import logger
from src.utils.ip_classification import parse_address


class TunNetworkExhausted(RuntimeError):
    """No candidate network is free; connecting anyway would hijack a real route."""


@dataclass(frozen=True)
class TunNetworkPlan:
    """The interface networks one connection will install."""

    ipv4: str
    ipv6: Optional[str] = None
    ipv4_reason: str = ""
    ipv6_reason: str = ""

    def addresses(self) -> list[str]:
        """TUN addresses in the order the cores expect them (IPv4 first)."""
        return [self.ipv4] + ([self.ipv6] if self.ipv6 else [])

    @property
    def captures_ipv6(self) -> bool:
        return self.ipv6 is not None


def _network_of(cidr: str):
    try:
        return ip_network(cidr, strict=False)
    except ValueError:
        return None


def _prefix_length(netmask: str) -> Optional[int]:
    """Leading-one count of a netmask, tolerating the non-contiguous masks Windows
    reports for IPv6 (``ffff:ffff:ffff:ffff::``), which ``ip_network`` rejects."""
    mask = parse_address(netmask)
    if mask is None:
        return None
    bits = bin(int.from_bytes(mask.packed, "big"))[2:].zfill(mask.max_prefixlen)
    if "01" in bits:
        return None
    return bits.count("1")


def interface_network_prefixes() -> list[str]:
    """CIDR of every address currently bound to any local interface.

    psutil reads these per platform, so no name or ordering assumptions leak in.
    """
    prefixes: list[str] = []
    try:
        import psutil

        for addrs in psutil.net_if_addrs().values():
            for addr in addrs:
                address = parse_address(addr.address)
                if addr.netmask is None or address is None:
                    continue
                length = _prefix_length(addr.netmask)
                if length is None:
                    continue
                try:
                    prefixes.append(str(ip_network(f"{address}/{length}", strict=False)))
                except ValueError:
                    continue
    except Exception as e:  # psutil missing/blocked is not fatal: routes still apply
        logger.debug(f"[TunNetworkPlan] interface prefix scan failed: {e}")
    return prefixes


def _first_free(candidates: tuple[str, ...], taken: list, family: str) -> str:
    for candidate in candidates:
        network = _network_of(candidate)
        if network is None:
            continue
        clash = next((t for t in taken if t.version == network.version and t.overlaps(network)), None)
        if clash is None:
            return candidate
        logger.debug(f"[TunNetworkPlan] {candidate} overlaps {clash} — next candidate")
    raise TunNetworkExhausted(f"no free {family} TUN network among {len(candidates)} candidates")


def allocate_ula_network(taken: list, rng=None) -> str:
    """A free RFC 4193 /126 for the TUN, or TunNetworkExhausted.

    RFC 4193: locally assigned addresses live in ``fd00::/8`` (the L bit set,
    ``fc00::/8`` is still undefined) and carry a 40-bit global ID, so the
    allocated prefix is ``fd00::/8 + global_id`` — a /48 — with the TUN subnet
    taken from its start. The ID is random per connection: a fixed one would
    collide with the next XenRay installation on the same LAN. ``rng`` is
    injectable so tests can pin it.
    """
    rng = rng or random.SystemRandom()
    base = int(ip_network(TUN_ULA_PREFIX).network_address)
    spent = [net for net in taken if net.version == 6]
    for _ in range(TUN_ULA_ATTEMPTS):
        global_id = rng.getrandbits(TUN_ULA_GLOBAL_ID_BITS)
        subnet = ip_network((base | (global_id << 80), 48))  # fd00::/8 + 40-bit global ID
        candidate = ip_network((int(subnet.network_address), TUN_IPV6_PREFIXLEN))
        clash = next((net for net in spent if net.overlaps(candidate)), None)
        if clash is None:
            return f"{candidate.network_address + 1}/{TUN_IPV6_PREFIXLEN}"
        logger.debug(f"[TunNetworkPlan] ULA {candidate} overlaps {clash} — new global ID")
    raise TunNetworkExhausted(f"no free IPv6 TUN network after {TUN_ULA_ATTEMPTS} ULA draws")


def plan_tun_networks(occupied: Iterable[str], capture_ipv6: bool, rng=None) -> TunNetworkPlan:
    """First candidate of each family that overlaps nothing the host already uses.

    Raises :class:`TunNetworkExhausted` when every candidate collides — silently
    falling back to a conflicting prefix would black-hole real traffic, so the
    caller must abort the connection instead.
    """
    taken = [net for net in (_network_of(cidr) for cidr in occupied if cidr) if net is not None]
    ipv4 = _first_free(TUN_IPV4_CANDIDATES, taken, "IPv4")
    if not capture_ipv6:
        return TunNetworkPlan(ipv4=ipv4, ipv6=None, ipv4_reason="free", ipv6_reason="host has no IPv6 path")
    ipv6 = allocate_ula_network(taken, rng)
    return TunNetworkPlan(ipv4=ipv4, ipv6=ipv6, ipv4_reason="free", ipv6_reason="free")


def detect_plan_from_host(capture_ipv6: bool, rng=None) -> TunNetworkPlan:
    """Read the host's own prefixes and routes, then allocate.

    Interface prefixes and route destinations both count: a prefix can be routed
    without being bound (VPN, docker network) and bound without being routed, and
    either one collides with a TUN network.
    """
    from src.platform.factory import get_network_adapter

    occupied = list(interface_network_prefixes())
    try:
        # A default route covers every candidate and is not a collision: the
        # more specific TUN route wins. Only concrete prefixes conflict.
        occupied.extend(
            row["destination"]
            for row in get_network_adapter().get_route_table()
            if row.get("destination") and row["destination"] not in ("0.0.0.0/0", "::/0")
        )
    except Exception as e:
        logger.debug(f"[TunNetworkPlan] route table unavailable: {e}")
    plan = plan_tun_networks(occupied, capture_ipv6, rng)
    logger.info(
        f"[TunNetworkPlan] TUN networks: {plan.ipv4} ({plan.ipv4_reason}), "
        f"{plan.ipv6 or 'IPv6 off'} ({plan.ipv6_reason})"
    )
    return plan


def ipv6_tunnel_plan() -> Optional[TunNetworkPlan]:
    """The plan when this host routes IPv6, else None — the caller's only decision."""
    from src.utils.network_utils import NetworkUtils

    if not NetworkUtils.tunnel_ipv6_available():
        return None
    return detect_plan_from_host(capture_ipv6=True)


__all__ = [
    "TunNetworkExhausted",
    "allocate_ula_network",
    "TunNetworkPlan",
    "detect_plan_from_host",
    "interface_network_prefixes",
    "plan_tun_networks",
]
