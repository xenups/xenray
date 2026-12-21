"""Xray-core dialMode (Decoy222 / OOB / TTL) non-mutating validation and diagnostics.

Mirrors the exact parsing and validation rules from ``patterniha/Xray-core@v26.12.20``:
- ``transport/internet/dialmode.go``
- ``transport/internet/decoy/decoy.go``
- ``infra/conf/transport_sockopt.go``

This module is strictly non-mutating: XenRay never injects, removes, or overwrites
``streamSettings.sockopt.dialMode`` in imported configurations.
"""

from __future__ import annotations

import ipaddress
import os
import re
import sys
from dataclasses import dataclass
from typing import Optional

from loguru import logger

from src.utils.platform_utils import PlatformUtils

DECOY_DIAGNOSTICS_ENV = "XENRAY_DECOY_DIAGNOSTICS"

# Exact dialMode presets from PattN (Global.DialModePresets)
DIAL_MODE_PRESETS: tuple[str, ...] = (
    "oob.0",
    "oob.0,0",
    "ttl.10",
    "Decoy222.auto.chatgpt.com",
)

TCP_COMPATIBLE_NETWORKS = frozenset(
    {"", "tcp", "raw", "ws", "websocket", "grpc", "gun", "http", "h2", "httpupgrade", "splithttp", "xhttp"}
)

_DECOY_PREFIX = "Decoy222."
_DECOY_METHODS = {
    "hello": "hello",
    "clienthello": "hello",
    "swap": "swap",
    "fullhello": "swap",
    "hex": "hex",
    "get": "get",
    "post": "post",
    "embed": "embed",
}
_DECOY_DROPS = {"auto", "ipopt", "md5"}
_HOST_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


@dataclass(frozen=True)
class ParsedDialMode:
    """Parsed representation of an Xray dialMode string."""

    raw: str
    has_decoy222: bool = False
    decoy_embedded: bool = False
    has_oob: bool = False
    has_ttl: bool = False


def get_platform_key(platform_name: Optional[str] = None) -> str:
    """Return normalized platform key: 'windows', 'linux', 'darwin', etc."""
    plat = (platform_name or sys.platform).lower()
    if plat.startswith("win"):
        return "windows"
    if plat.startswith("linux"):
        return "linux"
    if plat == "darwin" or plat.startswith("mac"):
        return "darwin"
    if plat == "android":
        return "android"
    return plat


def is_decoy222_supported(platform_name: Optional[str] = None) -> bool:
    """Decoy222 (non-embed) is supported on Linux, Android, and Windows — NOT macOS."""
    return get_platform_key(platform_name) in ("windows", "linux", "android")


def is_oob_ttl_supported(platform_name: Optional[str] = None) -> bool:
    """OOB and TTL dialModes are supported on Windows, Linux, Android, and macOS."""
    return get_platform_key(platform_name) in ("windows", "linux", "android", "darwin")


def _is_valid_decoy_hostname(name: str) -> bool:
    if not name or len(name) > 253:
        return False
    try:
        ipaddress.ip_address(name)
        return False
    except ValueError:
        pass
    labels = name.split(".")
    return all(bool(_HOST_LABEL_RE.match(label)) for label in labels)


def _parse_decoy222(spec: str) -> tuple[bool, bool]:
    """Parse Decoy222 spec after 'Decoy222.'. Returns (valid, is_embed)."""
    if not spec:
        return False, False

    def cut(s: str) -> tuple[str, str]:
        if "." in s:
            w, r = s.split(".", 1)
            return w, r
        return s, ""

    word, rest = cut(spec)
    if word == "strict":
        word, rest = cut(rest)
    if word == "transmitfile" and "." in rest:
        word, rest = cut(rest)
    if word in ("hellostart", "hostname") and "." in rest:
        return False, False

    method = "hello"
    if word in _DECOY_METHODS and (word == "hex" or "." in rest):
        method = _DECOY_METHODS[word]
        word, rest = cut(rest)

    name = word
    explicit_drop = False
    drop_kind = "auto"

    if rest != "":
        name = f"{word}.{rest}"
        if word == "auto-ipopt":
            return False, False
        if word in _DECOY_DROPS:
            drop_kind = word
            name = rest
            explicit_drop = True
        elif word.isdigit():
            ttl_val = int(word)
            if 1 <= ttl_val <= 255 and str(ttl_val) == word:
                drop_kind = "ttl"
                name = rest
                explicit_drop = True
            else:
                return False, False

    if method == "embed" and drop_kind not in ("auto", "ttl"):
        return False, False

    if method == "hex":
        hex_str = name[2:] if name.startswith("0x") else name
        if not hex_str or len(hex_str) % 2 != 0:
            return False, False
        try:
            raw_bytes = bytes.fromhex(hex_str)
        except ValueError:
            return False, False
        return len(raw_bytes) > 5, False

    if not _is_valid_decoy_hostname(name) or (not explicit_drop and "." not in name):
        return False, False

    return True, method == "embed"


def parse_dial_mode(dial_mode: str) -> tuple[Optional[ParsedDialMode], Optional[str]]:
    """Parse and validate an Xray dialMode string.

    Returns ``(ParsedDialMode, None)`` on success or ``(None, error_message)`` on failure.
    """
    if not isinstance(dial_mode, str) or not dial_mode:
        return None, "dialMode cannot be empty."

    if dial_mode != dial_mode.strip():
        return None, "dialMode must not have leading or trailing whitespace."

    seen: set[str] = set()
    has_decoy = False
    decoy_embed = False
    has_oob = False
    has_ttl = False

    for entry in dial_mode.split(";"):
        if entry.startswith(_DECOY_PREFIX):
            spec = entry[len(_DECOY_PREFIX) :]
            valid, is_embed = _parse_decoy222(spec)
            if not valid or "Decoy222" in seen:
                return None, f"Invalid Decoy222 dialMode syntax: {dial_mode}"
            seen.add("Decoy222")
            has_decoy = True
            decoy_embed = is_embed
            continue

        if "." not in entry:
            return None, f"Unsupported dialMode option: {entry or dial_mode}"

        head, list_part = entry.split(".", 1)
        name = ""
        family = ""
        for candidate in ("oob", "ttl"):
            if head == candidate:
                name, family = candidate, ""
                break
            if head == f"{candidate}4":
                name, family = candidate, "4"
                break
            if head == f"{candidate}6":
                name, family = candidate, "6"
                break

        if not name:
            return None, f"Unsupported dialMode option: {entry}"

        key = f"{name}{family}"
        if key in seen:
            return None, f"Duplicate {key} option in dialMode: {dial_mode}"
        seen.add(key)

        if not list_part:
            return None, f"Empty value list in dialMode: {dial_mode}"

        min_val = 1 if name == "ttl" else 0
        for part in list_part.split(","):
            if part == "_":
                continue
            if not part.isdigit():
                return None, f"Invalid step value '{part}' in dialMode: {dial_mode}"
            val = int(part)
            if val < min_val or val > 255:
                return None, f"Step value {val} out of range ({min_val}..255) in dialMode: {dial_mode}"

        if name == "oob":
            has_oob = True
        else:
            has_ttl = True

    for base in ("oob", "ttl"):
        if base in seen and (f"{base}4" in seen or f"{base}6" in seen):
            return None, f'dialMode "{base}" cannot be combined with "{base}4" or "{base}6".'

    if has_decoy and len(seen) > 1:
        return None, 'dialMode "Decoy222" cannot be combined with "oob" or "ttl".'

    return (
        ParsedDialMode(
            raw=dial_mode,
            has_decoy222=has_decoy,
            decoy_embedded=decoy_embed,
            has_oob=has_oob,
            has_ttl=has_ttl,
        ),
        None,
    )


def validate_dial_mode(
    dial_mode: str,
    platform_name: Optional[str] = None,
) -> tuple[bool, Optional[str]]:
    """Validate dialMode syntax and platform support."""
    parsed, err = parse_dial_mode(dial_mode)
    if err or parsed is None:
        return False, err

    if parsed.has_decoy222 and not parsed.decoy_embedded and not is_decoy222_supported(platform_name):
        return False, 'dialMode "Decoy222" is supported only on Linux, Android, and Windows (not macOS).'

    return True, None


def _has_fragment_finalmask(stream_settings: dict) -> bool:
    """Return True if streamSettings configures a finalmask/tcpmask that fragments ClientHello."""
    finalmask = stream_settings.get("finalmask")
    if isinstance(finalmask, dict):
        for key in ("tcp", "tcp4", "tcp6"):
            masks = finalmask.get(key)
            if isinstance(masks, list):
                for mask in masks:
                    if isinstance(mask, dict) and str(mask.get("type", "")).lower() == "fragment":
                        return True
    for key in ("tcpmasks", "tcp4masks", "tcp6masks"):
        masks = stream_settings.get(key)
        if isinstance(masks, list):
            for mask in masks:
                if isinstance(mask, dict) and str(mask.get("type", "")).lower() == "fragment":
                    return True
    return False


def validate_outbound_compatibility(
    outbound: dict,
    dial_mode: str,
    platform_name: Optional[str] = None,
) -> tuple[bool, list[str]]:
    """Validate whether ``dial_mode`` is compatible with ``outbound`` and current platform."""
    ok, err = validate_dial_mode(dial_mode, platform_name=platform_name)
    if not ok:
        return False, [err or "Invalid dialMode"]

    parsed, _ = parse_dial_mode(dial_mode)
    if parsed is None or not parsed.has_decoy222:
        return True, []

    errors: list[str] = []
    stream = outbound.get("streamSettings") or {}
    if not isinstance(stream, dict):
        stream = {}

    network = str(stream.get("network", "") or "").lower()
    if network and network not in TCP_COMPATIBLE_NETWORKS:
        errors.append(f'dialMode "Decoy222" requires a TCP transport (incompatible with network "{network}").')

    sockopt = stream.get("sockopt") or {}
    if isinstance(sockopt, dict):
        tfo = sockopt.get("tcpFastOpen")
        tfo_enabled = (tfo is True) or (isinstance(tfo, (int, float)) and not isinstance(tfo, bool) and tfo > 0)
        if tfo_enabled:
            errors.append('dialMode "Decoy222" cannot be combined with tcpFastOpen.')
        if sockopt.get("tcpMptcp") is True:
            errors.append('dialMode "Decoy222" cannot be combined with tcpMptcp.')

    if _has_fragment_finalmask(stream):
        errors.append('dialMode "Decoy222" cannot be combined with a fragment finalmask.')

    return len(errors) == 0, errors


def get_outbound_dial_mode(outbound: dict) -> Optional[str]:
    """Return non-empty ``streamSettings.sockopt.dialMode`` from an outbound, or None."""
    if not isinstance(outbound, dict):
        return None
    stream = outbound.get("streamSettings")
    if not isinstance(stream, dict):
        return None
    sockopt = stream.get("sockopt")
    if not isinstance(sockopt, dict):
        return None
    dial_mode = sockopt.get("dialMode")
    if isinstance(dial_mode, str) and dial_mode != "":
        return dial_mode
    return None


def validate_config_dial_modes(
    config: dict,
    platform_name: Optional[str] = None,
) -> tuple[bool, list[str]]:
    """Non-mutating validation of any ``dialMode`` already present in ``config``.

    Never injects, modifies, or removes ``dialMode`` or ``sockopt`` fields.
    """
    outbounds = config.get("outbounds", [])
    if not isinstance(outbounds, list):
        return True, []

    all_errors: list[str] = []
    for outbound in outbounds:
        dial_mode = get_outbound_dial_mode(outbound)
        if dial_mode is None:
            continue

        tag = outbound.get("tag", "<untagged>")
        sockopt = (outbound.get("streamSettings") or {}).get("sockopt") or {}
        if isinstance(sockopt, dict) and sockopt.get("dialerProxy"):
            logger.warning(
                f'[DialMode] Outbound "{tag}" sets dialMode "{dial_mode}" together with '
                f'dialerProxy "{sockopt["dialerProxy"]}" (Xray applies dialMode on the dialer outbound).'
            )

        ok, errs = validate_outbound_compatibility(outbound, dial_mode, platform_name=platform_name)
        if not ok:
            all_errors.extend(f'Outbound "{tag}": {e}' for e in errs)

    return len(all_errors) == 0, all_errors


def is_decoy_diagnostics_enabled() -> bool:
    """Return True when XENRAY_DECOY_DIAGNOSTICS opt-in runtime debug mode is active."""
    return os.getenv(DECOY_DIAGNOSTICS_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def get_decoy_diagnostics_log_path() -> str:
    """Return the dedicated persistent Xray log file path for Decoy222 diagnostics."""
    return os.path.join(PlatformUtils.get_temp_dir(), "xenray_decoy_diagnostics.log")


def summarize_outbound_for_diagnostics(outbound: dict, legacy_sni_spoof_enabled: bool) -> dict[str, object]:
    """Return a credential-free diagnostic summary of an outbound (never logs UUIDs/passwords)."""
    stream = outbound.get("streamSettings") if isinstance(outbound, dict) else {}
    if not isinstance(stream, dict):
        stream = {}
    tls = stream.get("tlsSettings") or stream.get("realitySettings") or {}
    server_name = tls.get("serverName") if isinstance(tls, dict) else None
    return {
        "tag": outbound.get("tag", "<untagged>") if isinstance(outbound, dict) else "<unknown>",
        "protocol": outbound.get("protocol", "<unknown>") if isinstance(outbound, dict) else "<unknown>",
        "network": stream.get("network", "tcp") or "tcp",
        "dial_mode": get_outbound_dial_mode(outbound),
        "server_name": server_name or "<none>",
        "legacy_sni_spoof_enabled": bool(legacy_sni_spoof_enabled),
    }
