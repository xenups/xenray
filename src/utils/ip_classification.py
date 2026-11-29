"""IP address classification by parsed semantics, not string prefixes.

Every decision about an address goes through :mod:`ipaddress`: a prefix check
like ``startswith("fe80")`` covers one sixteenth of FE80::/10 and none of the
rest, and says nothing about state such as loopback, multicast or IPv4-mapping.
"""

from __future__ import annotations

from enum import Enum
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network
from typing import Optional, Tuple, Union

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


def _split_cidr(text: str) -> Optional[Tuple[str, Optional[int]]]:
    """``address`` plus a *validated* prefix length, or None when malformed.

    A prefix that is present but not a number ("1.2.3.4/abc") is an error, not
    something to strip and forget: silently dropping it would turn a network
    into a single host and a typo into a working route.
    """
    body, slash, suffix = text.partition("/")
    if not slash:
        return body, None
    if not suffix.isdigit():
        return None
    return body, int(suffix)


def parse_address(text: object) -> Optional[IPAddress]:
    """Parse one address, tolerating whitespace and ``%scope``; CIDR is validated.

    Returns None for anything unparseable instead of raising. A prefix length out
    of range for its family is unparseable too — it is part of the input's
    meaning, not noise to discard.
    """
    if not isinstance(text, str):
        return None
    split = _split_cidr(text.strip())
    if split is None:
        return None
    body, prefix = split
    if not body:
        return None
    try:
        address = ip_address(body)
    except ValueError:
        return None
    if prefix is not None and not 0 <= prefix <= address.max_prefixlen:
        return None
    return address


def parse_interface(text: object) -> Optional[Tuple[IPAddress, Optional[int]]]:
    """``(address, prefix_length)`` for an interface-style value like ``10.0.0.1/30``."""
    address = parse_address(text)
    if address is None:
        return None
    split = _split_cidr(str(text).strip())
    return address, (split[1] if split else None)


def is_network_prefix(text: object) -> bool:
    """True when the value names a network rather than a host (``10.0.0.0/8``)."""
    parsed = parse_interface(text)
    if parsed is None:
        return False
    address, prefix = parsed
    return prefix is not None and prefix < address.max_prefixlen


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


def is_ipv4(text: object) -> bool:
    """True when the text is an IPv4 address; the mirror of :func:`is_ipv6`."""
    return isinstance(parse_address(text), IPv4Address)


def host_prefix(text: object) -> Optional[str]:
    """The single-host CIDR for an address: ``/32`` or ``/128``, by family.

    Replaces ``":" in ip`` checks. A value that names a network (``10.0.0.0/8``)
    yields None rather than a host route: turning it into ``/32`` would bypass
    exactly the range the caller listed.
    """
    parsed = parse_interface(text)
    if parsed is None:
        return None
    address, prefix = parsed
    if prefix is not None and prefix != address.max_prefixlen:
        return None
    return f"{address}/{address.max_prefixlen}"


def parse_endpoint(text: object) -> Optional[Tuple[str, Optional[int]]]:
    """Split ``host[:port]``, IPv6-aware.

    ``rpartition(":")`` cannot tell a port from the last group of a bare IPv6
    literal (``2606:4700:4700::1111`` ends in a numeric segment), so the value is
    parsed as an address first and only then treated as host[:port].
    """
    if not isinstance(text, str):
        return None
    value = text.strip()
    if not value:
        return None
    if value.startswith("["):  # [v6]:port
        if "]" not in value:
            return None
        host, _, rest = value[1:].partition("]")
        if not host or (rest and not rest.startswith(":")):
            return None
        port = rest[1:]
        if port and not port.isdigit():
            return None
        return host, (int(port) if port else None)
    if parse_address(value) is not None:  # bare v4/v6 literal, no port
        return value, None
    if ":" not in value:  # bare host name, no port
        return value, None
    host, separator, port = value.rpartition(":")
    if not separator or not host or not port.isdigit():
        return None
    return host, int(port)
