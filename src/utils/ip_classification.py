"""IP address classification by parsed semantics, not string prefixes.

Every decision about an address goes through :mod:`ipaddress`: a prefix check
like ``startswith("fe80")`` covers one sixteenth of FE80::/10 and none of the
rest, and says nothing about state such as loopback, multicast or IPv4-mapping.
"""

from __future__ import annotations

from enum import Enum
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network
from typing import Optional, Union

IPAddress = Union[IPv4Address, IPv6Address]

ULA = "fc00::/7"
LINK_LOCAL = "fe80::/10"
# Special-purpose ranges that are not native host unicast addresses: deprecated
# site-local, Teredo and 6to4 tunnels, and the discard-only prefix. Some of them
# report is_global, so they are separated before the global check.
NON_HOST_RANGES = ("fec0::/10", "2001::/32", "2002::/16", "100::/64")


class Ipv6Kind(str, Enum):
    """What an IPv6 address is, in terms this client reasons about."""

    GLOBAL_UNICAST = "global_unicast"  # potentially Internet-routable
    ULA = "ula"  # private but legitimately routed (NAT66)
    LINK_LOCAL = "link_local"  # interface-scoped, never proof of Internet IPv6
    LOOPBACK = "loopback"
    UNSPECIFIED = "unspecified"  # :: — not a usable host address
    MULTICAST = "multicast"  # never a unicast source
    IPV4_MAPPED = "ipv4_mapped"  # an IPv4 address wearing a v6 costume
    OTHER = "other"  # reserved / deprecated ranges (site-local, 6to4 border, ...)


def parse_address(text: object) -> Optional[IPAddress]:
    """Parse one address, tolerating whitespace, CIDR suffix and ``%scope``.

    Returns None for anything unparseable instead of raising; callers decide
    whether that is an error. ``::ffff:1.2.3.4`` stays an IPv6Address so the
    IPv4-mapping check downstream can see it.
    """
    if not isinstance(text, str):
        return None
    candidate = text.strip().split("/")[0]
    if not candidate:
        return None
    try:
        return ip_address(candidate)
    except ValueError:
        return None


def classify_ipv6(text: object) -> Optional[Ipv6Kind]:
    """Classify an IPv6 address, or None when the input is not one.

    Order matters: IPv4-mapped addresses report private/global flags from the
    embedded IPv4 address, so they are separated before the range checks.
    """
    address = parse_address(text)
    if not isinstance(address, IPv6Address):
        return None
    if address.ipv4_mapped is not None:
        return Ipv6Kind.IPV4_MAPPED
    if address.is_loopback:
        return Ipv6Kind.LOOPBACK
    if address.is_unspecified:
        return Ipv6Kind.UNSPECIFIED
    if address.is_multicast:
        return Ipv6Kind.MULTICAST
    if address.is_link_local:
        return Ipv6Kind.LINK_LOCAL
    if any(address in ip_network(r) for r in NON_HOST_RANGES):
        return Ipv6Kind.OTHER
    if address in ip_network(ULA):
        return Ipv6Kind.ULA
    if address.is_global:
        return Ipv6Kind.GLOBAL_UNICAST
    return Ipv6Kind.OTHER


def is_host_capable_ipv6(text: object) -> bool:
    """An address a host could actually route IPv6 traffic to the Internet with.

    ULA counts (NAT66 hosts hold only ``fc00::/7``); link-local, loopback,
    unspecified, multicast and IPv4-mapped do not.
    """
    return classify_ipv6(text) in (Ipv6Kind.GLOBAL_UNICAST, Ipv6Kind.ULA)


def is_ipv6(text: object) -> bool:
    """True when the text is an IPv6 address (IPv4-mapped included)."""
    return isinstance(parse_address(text), IPv6Address)


def host_prefix(text: object) -> Optional[str]:
    """The single-host CIDR for an address: ``/32`` or ``/128``, by family.

    Replaces ``":" in ip`` checks: the answer comes from the parsed address,
    and unparseable input returns None rather than a wrong prefix.
    """
    address = parse_address(text)
    if address is None:
        return None
    return f"{address}/{32 if isinstance(address, IPv4Address) else 128}"
