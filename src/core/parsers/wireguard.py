"""Native WireGuard (wg / wg-quick) configuration parser and Xray-core converter."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.core.constants import PROTOCOL_WIREGUARD
from src.core.parsers.base import build_minimal_config
from src.utils.ip_classification import parse_endpoint

_SECTION_RE = re.compile(r"^\s*\[([^\[\]]+)\]\s*$")
_WIREGUARD_SECTION_HINT_RE = re.compile(r"(?im)^\s*\[(?:interface|peer)\]\s*(?:#.*)?$")

_INTERFACE_SCALAR_KEYS = {"privatekey", "mtu", "listenport", "fwmark", "table", "saveconfig"}
_INTERFACE_LIST_KEYS = {"address", "dns", "preup", "postup", "predown", "postdown"}
_INTERFACE_ALL_KEYS = _INTERFACE_SCALAR_KEYS | _INTERFACE_LIST_KEYS

_PEER_SCALAR_KEYS = {"publickey", "presharedkey", "endpoint", "persistentkeepalive"}
_PEER_LIST_KEYS = {"allowedips"}
_PEER_ALL_KEYS = _PEER_SCALAR_KEYS | _PEER_LIST_KEYS

_UNSUPPORTED_WG_QUICK_KEYS = {
    "preup",
    "postup",
    "predown",
    "postdown",
    "table",
    "saveconfig",
    "listenport",
    "fwmark",
}

_WIREGUARD_KEY_BYTES = 32
_MIN_MTU = 68
_MAX_MTU = 65535
_MAX_KEEPALIVE = 65535


class WireguardParseError(ValueError):
    """Base error for WireGuard parsing and Xray compatibility failures."""


class WireguardSyntaxError(WireguardParseError):
    """Malformed WireGuard INI syntax, unknown section/property, or duplicate scalar."""


class WireguardValueError(WireguardParseError):
    """Invalid WireGuard key, IP/CIDR, endpoint, port, MTU, or keepalive value."""


class WireguardCompatibilityError(WireguardParseError):
    """Valid WireGuard directive or structure that cannot be represented in Xray."""


@dataclass
class _ParsedInterface:
    private_key: Optional[str] = None
    private_key_line: int = 0
    addresses: List[tuple[str, int]] = field(default_factory=list)
    dns: List[tuple[str, int]] = field(default_factory=list)
    mtu: Optional[tuple[str, int]] = None
    unsupported: List[tuple[str, int]] = field(default_factory=list)
    seen_scalars: set[str] = field(default_factory=set)


@dataclass
class _ParsedPeer:
    start_line: int
    public_key: Optional[str] = None
    preshared_key: Optional[str] = None
    endpoint: Optional[tuple[str, int]] = None
    allowed_ips: List[tuple[str, int]] = field(default_factory=list)
    keepalive: Optional[tuple[str, int]] = None
    seen_scalars: set[str] = field(default_factory=set)


def _strip_wg_comment(line: str) -> str:
    """Strip wg(8) '#' comments without treating ';' as a comment delimiter."""
    idx = line.find("#")
    if idx != -1:
        return line[:idx]
    return line


def _validate_wg_key(value: str, field_name: str, line_no: int) -> str:
    """Validate a Base64-encoded 32-byte WireGuard key without exposing key material."""
    raw = value.strip()
    if not raw:
        raise WireguardValueError(f"Line {line_no}: WireGuard {field_name} cannot be empty")
    try:
        decoded = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise WireguardValueError(f"Line {line_no}: Invalid WireGuard {field_name}: must be valid Base64") from exc
    if len(decoded) != _WIREGUARD_KEY_BYTES:
        raise WireguardValueError(
            f"Line {line_no}: Invalid WireGuard {field_name}: "
            f"expected {_WIREGUARD_KEY_BYTES}-byte key, got {len(decoded)} bytes"
        )
    return raw


def _split_csv(value: str, field_name: str, line_no: int) -> List[str]:
    """Split a comma-separated directive value into non-empty stripped items."""
    parts = [part.strip() for part in value.split(",")]
    if not parts or any(not part for part in parts):
        raise WireguardValueError(f"Line {line_no}: Invalid WireGuard {field_name}: empty item in comma-separated list")
    return parts


def _parse_interface_addresses(entries: List[tuple[str, int]]) -> List[str]:
    """Validate Interface.Address entries as IPv4/IPv6 interface CIDRs or IPs."""
    normalized: List[str] = []
    for raw_val, line_no in entries:
        for item in _split_csv(raw_val, "Address", line_no):
            try:
                iface = ipaddress.ip_interface(item)
            except ValueError as exc:
                raise WireguardValueError(f"Line {line_no}: Invalid WireGuard Address entry '{item}'") from exc
            normalized.append(str(iface))
    return normalized


def _parse_dns_ips(entries: List[tuple[str, int]]) -> List[str]:
    """Validate Interface.DNS entries as IPv4/IPv6 addresses for Xray remoteDNS."""
    normalized: List[str] = []
    for raw_val, line_no in entries:
        for item in _split_csv(raw_val, "DNS", line_no):
            try:
                ip_obj = ipaddress.ip_address(item)
            except ValueError as exc:
                raise WireguardCompatibilityError(
                    f"Line {line_no}: WireGuard DNS entry '{item}' is not an IP address "
                    f"(Xray remoteDNS does not support search domains or hostnames)"
                ) from exc
            normalized.append(str(ip_obj))
    return normalized


def _parse_mtu(raw_val: str, line_no: int) -> int:
    """Validate Interface.MTU integer."""
    raw = raw_val.strip()
    try:
        mtu = int(raw)
    except ValueError as exc:
        raise WireguardValueError(f"Line {line_no}: Invalid WireGuard MTU '{raw}' (expected integer)") from exc
    if mtu < _MIN_MTU or mtu > _MAX_MTU:
        raise WireguardValueError(
            f"Line {line_no}: Invalid WireGuard MTU {mtu} (must be between {_MIN_MTU} and {_MAX_MTU})"
        )
    return mtu


def _parse_endpoint_str(raw_val: str, line_no: int) -> str:
    """Validate Peer.Endpoint (host:port or [ipv6]:port) and return normalized endpoint."""
    raw = raw_val.strip()
    parsed = parse_endpoint(raw)
    if not parsed:
        raise WireguardValueError(f"Line {line_no}: Invalid WireGuard Endpoint '{raw}'")
    host, port = parsed
    if not host or port is None or port < 1 or port > 65535:
        raise WireguardValueError(
            f"Line {line_no}: Invalid WireGuard Endpoint '{raw}' (host and port 1-65535 required)"
        )
    try:
        ip_obj = ipaddress.ip_address(host)
        if isinstance(ip_obj, ipaddress.IPv6Address):
            return f"[{ip_obj}]:{port}"
        return f"{ip_obj}:{port}"
    except ValueError:
        return f"{host}:{port}"


def _parse_allowed_ips(entries: List[tuple[str, int]]) -> List[str]:
    """Validate Peer.AllowedIPs entries as IPv4/IPv6 CIDRs."""
    normalized: List[str] = []
    for raw_val, line_no in entries:
        for item in _split_csv(raw_val, "AllowedIPs", line_no):
            try:
                net = ipaddress.ip_network(item, strict=False)
            except ValueError as exc:
                raise WireguardValueError(f"Line {line_no}: Invalid WireGuard AllowedIPs CIDR '{item}'") from exc
            normalized.append(str(net))
    return normalized


def _parse_keepalive(raw_val: str, line_no: int) -> int:
    """Validate Peer.PersistentKeepalive ('off' -> 0, or 0..65535)."""
    raw = raw_val.strip().lower()
    if raw == "off":
        return 0
    try:
        keepalive = int(raw)
    except ValueError as exc:
        raise WireguardValueError(f"Line {line_no}: Invalid WireGuard PersistentKeepalive '{raw_val.strip()}'") from exc
    if keepalive < 0 or keepalive > _MAX_KEEPALIVE:
        raise WireguardValueError(
            f"Line {line_no}: Invalid WireGuard PersistentKeepalive {keepalive} "
            f"(must be between 0 and {_MAX_KEEPALIVE})"
        )
    return keepalive


def _parse_sections(cleaned_text: str) -> tuple[_ParsedInterface, List[_ParsedPeer]]:
    """Parse WireGuard wg/wg-quick text into structured sections without Xray conversion."""
    iface: Optional[_ParsedInterface] = None
    peers: List[_ParsedPeer] = []
    current_section: Optional[str] = None
    current_peer: Optional[_ParsedPeer] = None

    for line_no, raw_line in enumerate(cleaned_text.splitlines(), start=1):
        line = _strip_wg_comment(raw_line).strip()
        if not line:
            continue

        sec_match = _SECTION_RE.match(line)
        if sec_match:
            sec_name = sec_match.group(1).strip().lower()
            if sec_name == "interface":
                if iface is not None:
                    raise WireguardSyntaxError(f"Line {line_no}: Duplicate [Interface] section")
                iface = _ParsedInterface()
                current_section = "Interface"
                current_peer = None
            elif sec_name == "peer":
                current_peer = _ParsedPeer(start_line=line_no)
                peers.append(current_peer)
                current_section = "Peer"
            else:
                raise WireguardSyntaxError(f"Line {line_no}: Unsupported section '[{sec_match.group(1).strip()}]'")
            continue

        if current_section is None:
            raise WireguardSyntaxError(f"Line {line_no}: Directive outside any section")

        if "=" not in line:
            raise WireguardSyntaxError(f"Line {line_no}: Malformed directive (expected 'Key = Value')")

        raw_key, raw_val = line.split("=", 1)
        key_display = raw_key.strip()
        key = key_display.lower()
        val = raw_val.strip()

        if not key:
            raise WireguardSyntaxError(f"Line {line_no}: Missing property name")

        if current_section == "Interface":
            assert iface is not None
            if key not in _INTERFACE_ALL_KEYS:
                raise WireguardSyntaxError(f"Line {line_no}: Unknown WireGuard property '{key_display}' in [Interface]")
            if key in _INTERFACE_SCALAR_KEYS:
                if key in iface.seen_scalars:
                    raise WireguardSyntaxError(
                        f"Line {line_no}: Duplicate scalar property '{key_display}' in [Interface]"
                    )
                iface.seen_scalars.add(key)

            if key in _UNSUPPORTED_WG_QUICK_KEYS:
                iface.unsupported.append((key_display, line_no))
            elif key == "privatekey":
                iface.private_key = val
                iface.private_key_line = line_no
            elif key == "address":
                iface.addresses.append((val, line_no))
            elif key == "dns":
                iface.dns.append((val, line_no))
            elif key == "mtu":
                iface.mtu = (val, line_no)
        else:
            assert current_peer is not None
            if key not in _PEER_ALL_KEYS:
                raise WireguardSyntaxError(f"Line {line_no}: Unknown WireGuard property '{key_display}' in [Peer]")
            if key in _PEER_SCALAR_KEYS:
                if key in current_peer.seen_scalars:
                    raise WireguardSyntaxError(f"Line {line_no}: Duplicate scalar property '{key_display}' in [Peer]")
                current_peer.seen_scalars.add(key)

            if key == "publickey":
                current_peer.public_key = _validate_wg_key(val, f"Peer (#{len(peers)}) PublicKey", line_no)
            elif key == "presharedkey":
                current_peer.preshared_key = _validate_wg_key(val, f"Peer (#{len(peers)}) PresharedKey", line_no)
            elif key == "endpoint":
                current_peer.endpoint = (val, line_no)
            elif key == "allowedips":
                current_peer.allowed_ips.append((val, line_no))
            elif key == "persistentkeepalive":
                current_peer.keepalive = (val, line_no)

    if iface is None:
        raise WireguardSyntaxError("Missing required [Interface] section")
    if not peers:
        raise WireguardSyntaxError("Missing required [Peer] section")
    if iface.private_key is None:
        raise WireguardSyntaxError("Missing required PrivateKey in [Interface] section")

    return iface, peers


class WireguardParser:
    """Parses standard WireGuard wg/wg-quick .conf text into Xray-core outbound JSON."""

    @staticmethod
    def is_wireguard_config(text: str) -> bool:
        """Return True if the text looks like a WireGuard wg/wg-quick INI configuration."""
        if not isinstance(text, str):
            return False
        cleaned = text.lstrip("\ufeff").strip()
        if not cleaned:
            return False
        return bool(_WIREGUARD_SECTION_HINT_RE.search(cleaned))

    @staticmethod
    def parse(text: str, name: Optional[str] = None) -> Dict[str, Any]:
        """Parse WireGuard configuration text into a XenRay profile dict."""
        if not isinstance(text, str):
            raise WireguardSyntaxError("WireGuard configuration must be text")

        cleaned = text.lstrip("\ufeff")
        if not cleaned.strip():
            raise WireguardSyntaxError("WireGuard configuration is empty")

        iface, peers = _parse_sections(cleaned)

        if iface.unsupported:
            directive, line_no = iface.unsupported[0]
            raise WireguardCompatibilityError(
                f"Line {line_no}: Valid WireGuard directive '{directive}' has no Xray WireGuard outbound equivalent"
            )

        assert iface.private_key is not None
        secret_key = _validate_wg_key(iface.private_key, "PrivateKey", iface.private_key_line)

        settings: Dict[str, Any] = {
            "secretKey": secret_key,
            "peers": [],
        }

        if iface.addresses:
            settings["address"] = _parse_interface_addresses(iface.addresses)

        if iface.mtu is not None:
            settings["mtu"] = _parse_mtu(iface.mtu[0], iface.mtu[1])

        if iface.dns:
            settings["remoteDNS"] = _parse_dns_ips(iface.dns)

        seen_peer_keys: set[str] = set()
        for idx, peer in enumerate(peers, start=1):
            if peer.public_key is None:
                raise WireguardSyntaxError(f"Line {peer.start_line}: Missing required PublicKey in [Peer] #{idx}")
            if peer.public_key in seen_peer_keys:
                raise WireguardSyntaxError(
                    f"Line {peer.start_line}: Duplicate PublicKey across [Peer] sections (Peer #{idx})"
                )
            seen_peer_keys.add(peer.public_key)

            if peer.endpoint is None:
                raise WireguardCompatibilityError(
                    f"Line {peer.start_line}: Valid WireGuard configuration, but [Peer] #{idx} has no Endpoint "
                    f"and cannot be represented as an Xray client outbound"
                )

            # Pass explicit [] when AllowedIPs is omitted so Xray does not apply its
            # nil-slice fallback of ["0.0.0.0/0", "::0/0"] and silently broaden routing.
            allowed_ips = _parse_allowed_ips(peer.allowed_ips) if peer.allowed_ips else []

            peer_obj: Dict[str, Any] = {
                "endpoint": _parse_endpoint_str(peer.endpoint[0], peer.endpoint[1]),
                "publicKey": peer.public_key,
                "allowedIPs": allowed_ips,
            }

            if peer.preshared_key is not None:
                peer_obj["preSharedKey"] = peer.preshared_key

            if peer.keepalive is not None:
                peer_obj["keepAlive"] = _parse_keepalive(peer.keepalive[0], peer.keepalive[1])

            settings["peers"].append(peer_obj)

        outbound = {
            "tag": "proxy",
            "protocol": PROTOCOL_WIREGUARD,
            "settings": settings,
        }

        profile_name = name.strip() if isinstance(name, str) and name.strip() else ""
        if not profile_name:
            first_endpoint = settings["peers"][0]["endpoint"]
            host, _ = parse_endpoint(first_endpoint) or (first_endpoint, None)
            profile_name = f"WireGuard ({host})" if host else "WireGuard"

        return {
            "name": profile_name,
            "config": build_minimal_config(outbound),
        }
