"""IPv6 capture on the TUN: host routing evidence, config shape, core acceptance.

The old behaviour was IPv4-only everywhere, which on a host that has IPv6 means
every IPv6 packet leaves through the physical NIC untunnelled. Capture now
follows the host's actual ``::/0`` route, so these tests pin the route and the
egress interface's addresses instead of depending on the machine running the
suite.
"""

import json
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from src.core.constants import TUN_GATEWAY_IPV4, TUN_ROUTE_IPV4, TUN_ROUTE_IPV6
from src.core.singbox.builders.route_config_builder import RouteConfigBuilder
from src.core.tun_network_plan import TunNetworkPlan
from src.core.tun_network_plan import plan_tun_networks as _plan
from src.services.connection.tun_injector import TunInjector
from src.utils.network_utils import Ipv6State, NetworkUtils, _detect_host_ipv6, _detect_host_ipv6_state

TUN_GATEWAY_IPV6 = _plan([], capture_ipv6=True).ipv6

_REAL_SEAM = NetworkUtils.tunnel_ipv6_available  # captured before the autouse fixture patches it
TUN_NAME = "xenray-tun"
BIN_DIR = Path(__file__).resolve().parent.parent / "bin"


def _addr(family, address):
    return Mock(family=family, address=address)


@contextmanager
def _pinned(ipv6: bool):
    """Pin the host's IPv6 state and the TUN allocation derived from it."""
    plan = TunNetworkPlan(ipv4=TUN_GATEWAY_IPV4, ipv6=TUN_GATEWAY_IPV6 if ipv6 else None)
    with (
        patch.object(NetworkUtils, "tunnel_ipv6_available", staticmethod(lambda: ipv6)),
        patch("src.core.config_builders.singbox_config_builder.detect_plan_from_host", return_value=plan),
        patch("src.services.connection.tun_injector.detect_plan_from_host", return_value=plan),
    ):
        yield plan


def _route(interface="Ethernet 3", ifindex=7, metric=25):
    return {
        "family": 6,
        "destination": "::/0",
        "interface": interface,
        "ifindex": ifindex,
        "gateway": "fe80::1",
        "metric": metric,
    }


def _state(table=None, addrs_by_iface=None, table_error=None, addrs_error=None):
    """Run the probe against a fixed route table and interface address book."""
    addrs = addrs_by_iface if addrs_by_iface is not None else {}
    adapter = Mock()
    if table_error is not None:
        adapter.get_route_table.side_effect = table_error
        adapter.get_ipv6_default_route.side_effect = table_error
    else:
        adapter.get_route_table.return_value = [] if table is None else table
        adapter.get_ipv6_default_route.return_value = (table or [None])[0]
    with (
        patch("src.utils.network_utils.get_network_adapter", return_value=adapter),
        patch("psutil.net_if_addrs", side_effect=addrs_error, return_value=addrs),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value=TUN_NAME),
    ):
        return _detect_host_ipv6_state()


# ---------------------------------------------------------------------------
# Host probe: routing evidence, not adapter names
# ---------------------------------------------------------------------------


def test_ipv4_only_host_has_no_tunnel_ipv6():
    state = _state(
        table=[{"family": 4, "destination": "0.0.0.0/0", "interface": "Ethernet 3"}],
        addrs_by_iface={"Ethernet 3": [_addr(socket.AF_INET, "192.168.70.106")]},
    )
    assert state is Ipv6State.UNAVAILABLE


def test_available_needs_a_route_and_a_usable_address():
    addrs = {"Ethernet 3": [_addr(socket.AF_INET6, "2a02:4540:24:5::1")]}
    assert _state([_route()], addrs) is Ipv6State.AVAILABLE


def test_route_without_a_usable_address_is_unavailable():
    """A ::/0 pointing at an interface that holds only link-local is not a v6 path."""
    addrs = {"Ethernet 3": [_addr(socket.AF_INET6, "fe80::1%12")]}
    assert _state([_route()], addrs) is Ipv6State.UNAVAILABLE


def test_ula_egress_counts_because_nat66_hosts_still_leak():
    addrs = {"Ethernet 3": [_addr(socket.AF_INET6, "fd12:3456:789a::5")]}
    assert _state([_route()], addrs) is Ipv6State.AVAILABLE


def test_our_own_tun_default_route_is_never_the_upstream():
    """While connected the TUN installs ::/0; that must not feed its own decision."""
    addrs = {TUN_NAME: [_addr(socket.AF_INET6, "fd42::1")]}
    assert _state([_route(interface=TUN_NAME)], addrs) is Ipv6State.UNAVAILABLE


def test_virtual_adapter_with_a_real_default_route_counts():
    """Eligibility follows routing, not the adapter's pedigree: a VPN or tether is a path."""
    addrs = {"Tailscale": [_addr(socket.AF_INET6, "fd7a:115c:a1e0::1")]}
    assert _state([_route(interface="Tailscale")], addrs) is Ipv6State.AVAILABLE


def test_virtual_adapter_without_a_default_route_does_not():
    addrs = {
        "vEthernet (WSL)": [_addr(socket.AF_INET6, "fd00::1")],
        "Ethernet 3": [_addr(socket.AF_INET6, "fe80::1%12")],
    }
    assert (
        _state([{"family": 4, "destination": "0.0.0.0/0", "interface": "Ethernet 3"}], addrs) is Ipv6State.UNAVAILABLE
    )


def test_the_lowest_effective_metric_wins_two_v6_defaults():
    addrs = {"Ethernet 3": [_addr(socket.AF_INET6, "2a02:4540::1")]}
    slower = dict(_route(), effective_metric=9000)
    faster = dict(_route(interface="Tailscale"), effective_metric=5)
    addrs["Tailscale"] = [_addr(socket.AF_INET6, "fd7a:115c:a1e0::1")]
    state = _state([slower, faster], addrs)
    assert state is Ipv6State.AVAILABLE


# ---------------------------------------------------------------------------
# Unknown is not "no IPv6"
# ---------------------------------------------------------------------------


def test_route_table_failure_is_unknown_not_unavailable():
    state = _state(table_error=RuntimeError("powershell missing"))
    assert state is Ipv6State.UNKNOWN
    assert state is not Ipv6State.UNAVAILABLE


def test_unreadable_route_table_is_unknown():
    """The reader returns [] both for "no routes" and "cannot read" - say so."""
    assert _state(table=[]) is Ipv6State.UNKNOWN


def test_address_enumeration_failure_is_unknown():
    state = _state([_route()], addrs_error=OSError("psutil unavailable"))
    assert state is Ipv6State.UNKNOWN


def test_route_without_an_interface_name_is_unknown():
    assert (
        _state([_route(interface=None)], {"Ethernet 3": [_addr(socket.AF_INET6, "2a02:4540::1")]}) is Ipv6State.UNKNOWN
    )


def test_unknown_captures_conservatively():
    """Leaving IPv6 outside the tunnel is the failure; an unused ULA costs nothing."""
    adapter = Mock()
    adapter.get_route_table.side_effect = RuntimeError("powershell missing")
    with (
        patch("src.utils.network_utils.get_network_adapter", return_value=adapter),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value=TUN_NAME),
    ):
        assert _detect_host_ipv6() is True


def test_public_seam_exposes_the_state(monkeypatch):
    monkeypatch.setattr(NetworkUtils, "tunnel_ipv6_state", classmethod(lambda cls: Ipv6State.AVAILABLE))
    assert NetworkUtils.tunnel_ipv6_state() is Ipv6State.AVAILABLE
    assert {state.value for state in Ipv6State} == {"available", "unavailable", "unknown"}


def test_public_seam_delegates_to_the_probe(monkeypatch):
    monkeypatch.setattr(NetworkUtils, "tunnel_ipv6_available", _REAL_SEAM)
    addrs = {"Ethernet 3": [_addr(socket.AF_INET6, "2a02:4540:24:5::1")]}
    adapter = Mock()
    adapter.get_route_table.return_value = [_route()]
    with (
        patch("src.utils.network_utils.get_network_adapter", return_value=adapter),
        patch("psutil.net_if_addrs", return_value=addrs),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value=TUN_NAME),
    ):
        assert NetworkUtils.tunnel_ipv6_available() is True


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
    inbound = RouteConfigBuilder().build_inbounds(mtu=1420, ipv6=True, tun_ipv6=TUN_GATEWAY_IPV6)[0]
    assert inbound["address"] == [TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6]


def test_tun_address_is_never_a_constant():
    """No fallback address: without one from the plan the adapter stays IPv4-only."""
    inbound = RouteConfigBuilder().build_inbounds(mtu=1420, ipv6=True)[0]
    assert inbound["address"] == [TUN_GATEWAY_IPV4]


def test_singbox_builder_uses_the_host_probe():
    from src.core.config_builders.singbox_config_builder import SingboxConfigBuilder

    with _pinned(True):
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
    with _pinned(ipv6):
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

    with _pinned(ipv6):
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
    with _pinned(ipv6):
        _injector().inject(config, dns_servers=["1.1.1.1"], mtu=1420, proxy_server_ips=["188.114.99.6"])
    path = tmp_path / "xray.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    result = subprocess.run([str(binary), "-test", "-config", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
