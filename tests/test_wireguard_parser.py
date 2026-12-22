"""Comprehensive unit and Xray-core compatibility tests for WireguardParser."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path

import pytest

from src.core.parsers.wireguard import (
    WireguardCompatibilityError,
    WireguardParseError,
    WireguardParser,
    WireguardSyntaxError,
    WireguardValueError,
)
from src.utils.link_parser import LinkParser

KEY_PRIV = base64.b64encode(b"\x01" * 32).decode("ascii")
KEY_PUB_1 = base64.b64encode(b"\x02" * 32).decode("ascii")
KEY_PUB_2 = base64.b64encode(b"\x03" * 32).decode("ascii")
KEY_PSK = base64.b64encode(b"\x04" * 32).decode("ascii")

XRAY_BIN = Path("bin/xray.exe") if os.name == "nt" else Path("bin/xray")


def test_parse_valid_single_peer_minimal_with_omitted_optional_fields():
    conf = f"""
[Interface]
PrivateKey = {KEY_PRIV}

[Peer]
PublicKey = {KEY_PUB_1}
Endpoint = vpn.example.com:51820
"""
    res = WireguardParser.parse(conf)
    assert res["name"] == "WireGuard (vpn.example.com)"
    proxy = res["config"]["outbounds"][0]
    assert proxy == {
        "tag": "proxy",
        "protocol": "wireguard",
        "settings": {
            "secretKey": KEY_PRIV,
            "peers": [
                {
                    "endpoint": "vpn.example.com:51820",
                    "publicKey": KEY_PUB_1,
                    "allowedIPs": [],
                }
            ],
        },
    }
    assert "address" not in proxy["settings"]
    assert "mtu" not in proxy["settings"]
    assert "remoteDNS" not in proxy["settings"]
    assert "preSharedKey" not in proxy["settings"]["peers"][0]
    assert "keepAlive" not in proxy["settings"]["peers"][0]


def test_parse_valid_multi_peer_repeated_directives_and_bom():
    conf = (
        "\ufeff"
        f"""
# Full config with repeated list directives
[interface]
privatekey = {KEY_PRIV}  # inline comment
address = 10.10.0.2/32
address = fd00::2/128
dns = 1.1.1.1
dns = 2606:4700:4700::1111, 8.8.8.8
mtu = 1420

[peer]
publickey = {KEY_PUB_1}
presharedkey = {KEY_PSK}
endpoint = [2001:db8::1]:51820
allowedips = 0.0.0.0/0
allowedips = ::/0
persistentkeepalive = 25

[Peer]
PublicKey = {KEY_PUB_2}
Endpoint = 198.51.100.2:51821
AllowedIPs = 10.20.0.0/16
PersistentKeepalive = off
"""
    )
    res = LinkParser.parse_wireguard(conf, name="CustomWG")
    assert res["name"] == "CustomWG"
    settings = res["config"]["outbounds"][0]["settings"]
    assert settings == {
        "secretKey": KEY_PRIV,
        "address": ["10.10.0.2/32", "fd00::2/128"],
        "mtu": 1420,
        "remoteDNS": ["1.1.1.1", "2606:4700:4700::1111", "8.8.8.8"],
        "peers": [
            {
                "endpoint": "[2001:db8::1]:51820",
                "publicKey": KEY_PUB_1,
                "preSharedKey": KEY_PSK,
                "keepAlive": 25,
                "allowedIPs": ["0.0.0.0/0", "::/0"],
            },
            {
                "endpoint": "198.51.100.2:51821",
                "publicKey": KEY_PUB_2,
                "keepAlive": 0,
                "allowedIPs": ["10.20.0.0/16"],
            },
        ],
    }


def test_parse_keepalive_zero():
    conf = f"""
[Interface]
PrivateKey = {KEY_PRIV}
Address = 10.10.0.2/32

[Peer]
PublicKey = {KEY_PUB_1}
Endpoint = vpn.example.com:51820
AllowedIPs = 0.0.0.0/0
PersistentKeepalive = 0
"""
    res = WireguardParser.parse(conf)
    assert res["config"]["outbounds"][0]["settings"]["peers"][0]["keepAlive"] == 0


@pytest.mark.parametrize(
    "bad_conf,exc_type,expected_fragment",
    [
        ("", WireguardSyntaxError, "empty"),
        (f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820", WireguardSyntaxError, "[Interface]"),
        (f"[Interface]\nPrivateKey = {KEY_PRIV}", WireguardSyntaxError, "[Peer]"),
        (
            f"[Interface]\nAddress = 10.0.0.2/32\n[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardSyntaxError,
            "PrivateKey",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n[Unknown]\nFoo = bar\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardSyntaxError,
            "Unsupported section",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\nUnknownKey = 1\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardSyntaxError,
            "Unknown WireGuard property",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\nMalformedLine\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardSyntaxError,
            "Malformed",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n[Interface]\nPrivateKey = {KEY_PRIV}\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardSyntaxError,
            "Duplicate [Interface]",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\nMTU = 1420\nMTU = 1400\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardSyntaxError,
            "Duplicate scalar",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = b.com:51820",
            WireguardSyntaxError,
            "Duplicate PublicKey",
        ),
        (
            f"[Interface]\nPrivateKey = not-base64!\n[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardValueError,
            "Base64",
        ),
        (
            f"[Interface]\nPrivateKey = {base64.b64encode(b'short').decode()}\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardValueError,
            "32-byte",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n[Peer]\nPublicKey = bad\nEndpoint = a.com:51820",
            WireguardValueError,
            "PublicKey",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nPresharedKey = bad\nEndpoint = a.com:51820",
            WireguardValueError,
            "PresharedKey",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = example.com",
            WireguardValueError,
            "Endpoint",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = example.com:99999",
            WireguardValueError,
            "Endpoint",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820\nAllowedIPs = 10.0.0.0/99",
            WireguardValueError,
            "AllowedIPs",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\nAddress = 999.0.0.1/32\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardValueError,
            "Address",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\nMTU = 0\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardValueError,
            "MTU",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\nMTU = 1420 ; semicolon is not a wg comment\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardValueError,
            "MTU",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820\nPersistentKeepalive = -5",
            WireguardValueError,
            "PersistentKeepalive",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\n" f"[Peer]\nPublicKey = {KEY_PUB_1}\nAllowedIPs = 0.0.0.0/0",
            WireguardCompatibilityError,
            "no Endpoint",
        ),
        (
            f"[Interface]\nPrivateKey = {KEY_PRIV}\nDNS = corp.internal\n"
            f"[Peer]\nPublicKey = {KEY_PUB_1}\nEndpoint = a.com:51820",
            WireguardCompatibilityError,
            "remoteDNS",
        ),
    ],
)
def test_parse_invalid_or_incompatible_configs(bad_conf, exc_type, expected_fragment):
    with pytest.raises(exc_type) as exc_info:
        WireguardParser.parse(bad_conf)
    assert isinstance(exc_info.value, WireguardParseError)
    assert expected_fragment in str(exc_info.value)
    assert KEY_PRIV not in str(exc_info.value)


@pytest.mark.parametrize(
    "directive,value",
    [
        ("PreUp", "echo pwned"),
        ("PostUp", "iptables -A FORWARD -i %i -j ACCEPT"),
        ("PreDown", "echo down"),
        ("PostDown", "iptables -D FORWARD -i %i -j ACCEPT"),
        ("Table", "off"),
        ("SaveConfig", "true"),
        ("ListenPort", "51820"),
        ("FwMark", "0xca6c"),
    ],
)
def test_unsupported_wg_quick_directives_rejected_and_never_executed(monkeypatch, directive, value):
    called = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: called.append((a, kw)))
    monkeypatch.setattr(os, "system", lambda cmd: called.append(cmd))

    conf = f"""
[Interface]
PrivateKey = {KEY_PRIV}
Address = 10.10.0.2/32
{directive} = {value}

[Peer]
PublicKey = {KEY_PUB_1}
Endpoint = vpn.example.com:51820
AllowedIPs = 0.0.0.0/0
"""
    with pytest.raises(WireguardCompatibilityError, match=directive):
        WireguardParser.parse(conf)
    assert called == []


@pytest.mark.skipif(not XRAY_BIN.exists(), reason="Pinned Xray 26.12.20 binary not present")
def test_generated_wireguard_configs_pass_xray_run_test():
    configs = [
        f"""
[Interface]
PrivateKey = {KEY_PRIV}
Address = 10.10.0.2/32, fd00::2/128
DNS = 1.1.1.1, 1.0.0.1
MTU = 1420

[Peer]
PublicKey = {KEY_PUB_1}
PresharedKey = {KEY_PSK}
Endpoint = [2001:db8::1]:51820
AllowedIPs = 0.0.0.0/0, ::/0
PersistentKeepalive = 25

[Peer]
PublicKey = {KEY_PUB_2}
Endpoint = second.example.com:51820
AllowedIPs = 10.20.0.0/16
PersistentKeepalive = off
""",
        # Minimal config with omitted Address and omitted AllowedIPs -> explicit []
        f"""
[Interface]
PrivateKey = {KEY_PRIV}

[Peer]
PublicKey = {KEY_PUB_1}
Endpoint = minimal.example.com:51820
""",
    ]
    for conf in configs:
        parsed = WireguardParser.parse(conf)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(parsed["config"], tmp)
            tmp_path = tmp.name
        try:
            proc = subprocess.run([str(XRAY_BIN), "run", "-test", "-c", tmp_path], capture_output=True, text=True)
            assert proc.returncode == 0, f"Xray run -test failed: {proc.stdout}\n{proc.stderr}"
        finally:
            os.unlink(tmp_path)
