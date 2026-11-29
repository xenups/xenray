"""IPv6 capture on the TUN: host probe, config shape, and core acceptance.

The old behaviour was IPv4-only everywhere, which on a host that has IPv6 means
every IPv6 packet leaves through the physical NIC untunnelled. Capture is now
driven by the real host state, so these tests pin that state explicitly instead
of depending on the machine running the suite.
"""

import json
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from src.core.constants import TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6, TUN_ROUTE_IPV4, TUN_ROUTE_IPV6
from src.core.singbox.builders.route_config_builder import RouteConfigBuilder
from src.services.connection.tun_injector import TunInjector
from src.utils.network_utils import NetworkUtils, _detect_host_ipv6, _has_capturable_ipv6, _interface_can_carry_ipv6

_REAL_SEAM = NetworkUtils.tunnel_ipv6_available  # captured before the autouse fixture patches it
TUN_NAME = "xenray-tun"
BIN_DIR = Path(__file__).resolve().parent.parent / "bin"


def _addr(family, address):
    return Mock(family=family, address=address)


def _stats(up: bool = True):
    return Mock(isup=up)


def _detect(addrs_by_iface: dict, stats_by_iface: dict | None = None) -> bool:
    """Run the probe; interfaces default to "up" unless a stats entry says otherwise."""
    stats = stats_by_iface if stats_by_iface is not None else {name: _stats() for name in addrs_by_iface}
    with patch("psutil.net_if_addrs", return_value=addrs_by_iface), patch(
        "psutil.net_if_stats", return_value=stats
    ), patch(
        "src.utils.platform_utils.PlatformUtils.get_tun_interface_name",
        return_value=TUN_NAME,
    ):
        return _detect_host_ipv6()


# ---------------------------------------------------------------------------
# Host probe
# ---------------------------------------------------------------------------


def test_ipv4_only_host_has_no_tunnel_ipv6():
    assert not _detect({"Ethernet 3": [_addr(socket.AF_INET, "192.168.70.106")]})


def test_loopback_and_link_local_are_not_host_ipv6():
    addrs = [
        _addr(socket.AF_INET6, "::1"),
        _addr(socket.AF_INET6, "fe80::1%12"),
    ]
    assert not _detect({"Ethernet 3": addrs})


def test_global_ipv6_is_detected():
    assert _detect({"Ethernet 3": [_addr(socket.AF_INET6, "2a02:4540:24:5::1")]})


def test_ula_is_detected_because_nat66_hosts_still_leak():
    assert _detect({"Ethernet 3": [_addr(socket.AF_INET6, "fd12:3456:789a::1")]})


def test_our_own_tun_address_does_not_count_as_host_support():
    """Otherwise the tunnel's own ULA would report itself as host IPv6 forever."""
    assert not _detect({TUN_NAME: [_addr(socket.AF_INET6, "fc00::10:0:0:1")]})


def test_probe_failure_degrades_to_ipv4_only():
    with patch("psutil.net_if_addrs", side_effect=OSError("no psutil")):
        assert _detect_host_ipv6() is False


def test_down_interface_does_not_enable_capture():
    """A disconnected adapter keeps its address but routes nothing."""
    assert not _detect(
        {"Ethernet 3": [_addr(socket.AF_INET6, "2a02:4540:24:5::1")]},
        {"Ethernet 3": _stats(up=False)},
    )


def test_interface_missing_from_stats_is_ineligible():
    assert not _detect(
        {"Ethernet 3": [_addr(socket.AF_INET6, "2a02:4540:24:5::1")]},
        {},
    )


def test_virtual_adapters_cannot_enable_capture():
    """Stale hypervisor/VPN/tethering adapters advertise addresses they cannot route."""
    for name in (
        "vEthernet (WSL)",
        "Hyper-V Virtual Ethernet Adapter",
        "VMware Network Adapter VMnet8",
        "Teredo Tunneling Pseudo-Interface",
        "Local Area Connection* 12",
        "Tailscale",
        "docker0",
    ):
        assert not _detect({name: [_addr(socket.AF_INET6, "2a02:4540:24:5::1")]}), name


def test_real_interface_wins_when_a_virtual_one_is_also_present():
    addrs = {
        "vEthernet (WSL)": [_addr(socket.AF_INET6, "fd00::1")],
        "Ethernet 3": [_addr(socket.AF_INET6, "fd12:3456:789a::5")],
    }
    assert _detect(addrs)


def test_interface_eligibility_is_explicit():
    assert _interface_can_carry_ipv6("Ethernet 3", _stats(), TUN_NAME)
    assert not _interface_can_carry_ipv6(TUN_NAME, _stats(), TUN_NAME)
    assert not _interface_can_carry_ipv6("Ethernet 3", _stats(up=False), TUN_NAME)
    assert not _interface_can_carry_ipv6("Ethernet 3", None, TUN_NAME)
    assert not _interface_can_carry_ipv6("vEthernet (WSL)", _stats(), TUN_NAME)


def test_capturable_address_selection():
    assert _has_capturable_ipv6([_addr(socket.AF_INET6, "fd12:3456:789a::1")])
    assert _has_capturable_ipv6([_addr(socket.AF_INET6, "2a02:4540:24:5::1")])
    assert not _has_capturable_ipv6([_addr(socket.AF_INET6, "fe80::1%12")])
    assert not _has_capturable_ipv6([_addr(socket.AF_INET6, "::1")])
    assert not _has_capturable_ipv6([_addr(socket.AF_INET, "192.168.70.106")])
    assert not _has_capturable_ipv6([])


def test_public_seam_delegates_to_the_probe(monkeypatch):
    monkeypatch.setattr(NetworkUtils, "tunnel_ipv6_available", _REAL_SEAM)
    with patch("src.utils.network_utils._detect_host_ipv6", return_value=True) as probe:
        assert NetworkUtils.tunnel_ipv6_available() is True
    probe.assert_called_once()


# ---------------------------------------------------------------------------
# Config shape
# ---------------------------------------------------------------------------


def test_ipv6_prefix_leaves_room_for_a_peer_address():
    """A /128 breaks sing-box's gateway derivation and systemd-resolved."""
    assert TUN_GATEWAY_IPV6.endswith("/126")
    assert TUN_ROUTE_IPV6 == "::/0"


def test_singbox_tun_is_ipv4_only_without_host_ipv6():
    inbound = RouteConfigBuilder().build_inbounds(mtu=1420)[0]
    assert inbound["address"] == [TUN_GATEWAY_IPV4]


def test_singbox_tun_captures_ipv6_when_the_host_has_it():
    inbound = RouteConfigBuilder().build_inbounds(mtu=1420, ipv6=True)[0]
    assert inbound["address"] == [TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6]


def test_singbox_builder_uses_the_host_probe(monkeypatch):
    from src.core.config_builders.singbox_config_builder import SingboxConfigBuilder

    monkeypatch.setattr(NetworkUtils, "tunnel_ipv6_available", staticmethod(lambda: True))
    cfg = SingboxConfigBuilder().build(socks_port=10805, proxy_server_ip=["188.114.99.6"])
    assert cfg["inbounds"][0]["address"] == [TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6]


def _injector() -> TunInjector:
    ctx = Mock()
    ctx.routing.load_toggles.return_value = {}
    ctx.routing.load_rules.return_value = {"direct": [], "proxy": [], "block": []}
    ctx.settings.get_sni_spoof_enabled.return_value = False
    return TunInjector(ctx)


def _injected(ipv6: bool) -> dict:
    config = {"inbounds": [], "outbounds": [{"protocol": "freedom", "tag": "direct"}], "routing": {"rules": []}}
    with patch.object(NetworkUtils, "tunnel_ipv6_available", staticmethod(lambda: ipv6)):
        _injector().inject(config, dns_servers=["1.1.1.1"], mtu=1420)
    return config


def test_xray_tun_address_and_route_move_together():
    settings = _injected(True)["inbounds"][0]["settings"]
    assert settings["gateway"] == [TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6]
    assert settings["autoSystemRoutingTable"] == [TUN_ROUTE_IPV4, TUN_ROUTE_IPV6]


def test_xray_tun_stays_ipv4_only_without_host_ipv6():
    """A ::/0 with no IPv6 address is not a working v6 path either."""
    settings = _injected(False)["inbounds"][0]["settings"]
    assert settings["gateway"] == [TUN_GATEWAY_IPV4]
    assert settings["autoSystemRoutingTable"] == [TUN_ROUTE_IPV4]
    assert "::/0" not in settings["autoSystemRoutingTable"]


def test_loop_breaker_uses_the_host_prefix_for_ipv6_proxy_servers():
    """/32 on an IPv6 literal is a valid CIDR and bypasses a whole provider."""
    builder = RouteConfigBuilder()
    rules: list = []
    builder.inject_loop_breakers(
        rules,
        [],
        proxy_ips=["188.114.99.6", "2606:4700:4700::1111"],
        proxy_domains=[],
    )
    cidrs = [r["ip_cidr"] for r in rules]
    assert "188.114.99.6/32" in cidrs
    assert "2606:4700:4700::1111/128" in cidrs


# ---------------------------------------------------------------------------
# The cores must accept the generated configuration
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ipv6", [False, True])
def test_singbox_accepts_generated_tun_config(tmp_path, ipv6):
    binary = BIN_DIR / "sing-box.exe" if sys.platform == "win32" else BIN_DIR / "sing-box"
    if not binary.exists():
        pytest.skip(f"{binary.name} not present (bin/ is not committed)")
    from src.core.config_builders.singbox_config_builder import SingboxConfigBuilder

    with patch.object(NetworkUtils, "tunnel_ipv6_available", staticmethod(lambda: ipv6)):
        cfg = SingboxConfigBuilder().build(socks_port=10805, proxy_server_ip=["188.114.99.6"])
    path = tmp_path / "sb.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    result = subprocess.run([str(binary), "check", "-c", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("ipv6", [False, True])
def test_xray_accepts_generated_tun_config(tmp_path, ipv6):
    binary = BIN_DIR / "xray.exe" if sys.platform == "win32" else BIN_DIR / "xray"
    if not binary.exists():
        pytest.skip(f"{binary.name} not present (bin/ is not committed)")
    config = {
        "inbounds": [],
        "outbounds": [{"protocol": "freedom", "tag": "direct"}],
        "routing": {"rules": [], "domainStrategy": "AsIs"},
    }
    with patch.object(NetworkUtils, "tunnel_ipv6_available", staticmethod(lambda: ipv6)):
        _injector().inject(config, dns_servers=["1.1.1.1"], mtu=1420, proxy_server_ips=["188.114.99.6"])
    path = tmp_path / "xray.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    result = subprocess.run([str(binary), "-test", "-config", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
