"""TUN network allocation must avoid the networks the host already uses.

A fixed prefix hijacks whatever real route it happens to cover — the previous
10.0.0.1/16 covered every 10.0.x LAN — so candidates are validated against the
live route table and interface prefixes before one is chosen.
"""

import socket
from ipaddress import ip_network
from unittest.mock import Mock, patch

import pytest

from src.core.constants import TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6, TUN_IPV4_CANDIDATES, TUN_IPV6_CANDIDATES
from src.core.tun_network_plan import (
    TunNetworkExhausted,
    TunNetworkPlan,
    detect_plan_from_host,
    interface_network_prefixes,
    plan_tun_networks,
)


def test_no_conflicts_takes_the_first_candidate_of_each_family():
    plan = plan_tun_networks([], capture_ipv6=True)
    assert plan.ipv4 == TUN_GATEWAY_IPV4
    assert plan.ipv6 == TUN_GATEWAY_IPV6
    assert plan.captures_ipv6


def test_ipv4_only_host_gets_no_ipv6_network():
    plan = plan_tun_networks([], capture_ipv6=False)
    assert plan.ipv6 is None
    assert plan.addresses() == [plan.ipv4]


def test_default_networks_are_not_the_broad_prefixes_they_replaced():
    for candidate in TUN_IPV4_CANDIDATES:
        assert ip_network(candidate, strict=False).prefixlen >= 30
    for candidate in TUN_IPV6_CANDIDATES:
        assert ip_network(candidate, strict=False).prefixlen == 126


def test_existing_ipv4_subnet_collision_moves_to_the_next_candidate():
    plan = plan_tun_networks(["172.18.0.0/16"], capture_ipv6=False)
    assert plan.ipv4 == TUN_IPV4_CANDIDATES[1]


def test_existing_ula_collision_moves_to_the_next_candidate():
    plan = plan_tun_networks(["fc00::172:18:0:0/126"], capture_ipv6=True)
    assert plan.ipv6 == TUN_IPV6_CANDIDATES[1]


def test_routes_and_prefixes_are_both_considered():
    occupied = ["fd12:3456:789a::/64", "fc00::172:18:0:0/126", "172.18.0.0/30"]
    plan = plan_tun_networks(occupied, capture_ipv6=True)
    assert plan.ipv4 == TUN_IPV4_CANDIDATES[1]
    assert plan.ipv6 == TUN_IPV6_CANDIDATES[1]


def test_dual_stack_conflicts_are_tracked_per_family():
    """An IPv4 conflict must not consume an IPv6 candidate, and vice versa."""
    plan = plan_tun_networks(["172.18.0.0/30", "172.19.0.0/30"], capture_ipv6=True)
    assert plan.ipv4 == TUN_IPV4_CANDIDATES[2]
    assert plan.ipv6 == TUN_IPV6_CANDIDATES[0]


def test_exhaustion_fails_instead_of_hijacking_a_route():
    with pytest.raises(TunNetworkExhausted):
        plan_tun_networks(list(TUN_IPV4_CANDIDATES), capture_ipv6=False)
    with pytest.raises(TunNetworkExhausted):
        plan_tun_networks(list(TUN_IPV6_CANDIDATES), capture_ipv6=True)


def test_unparseable_occupants_are_ignored_not_fatal():
    plan = plan_tun_networks(["", "not-a-network", None, "fc00::172:18:0:0/126"], capture_ipv6=True)
    assert plan.ipv4 == TUN_GATEWAY_IPV4
    assert plan.ipv6 == TUN_IPV6_CANDIDATES[1]


def test_selection_is_stable_for_unchanged_host_state():
    first = plan_tun_networks(["172.18.0.0/30"], capture_ipv6=True)
    second = plan_tun_networks(["172.18.0.0/30"], capture_ipv6=True)
    assert first == second


def test_selection_changes_when_a_conflicting_route_appears():
    before = plan_tun_networks(["172.18.0.0/30"], capture_ipv6=True)
    after = plan_tun_networks(["172.18.0.0/30", "172.19.0.0/30"], capture_ipv6=True)
    assert before.ipv4 != after.ipv4


def test_addresses_are_ipv4_first_and_host_prefix_correct():
    plan = TunNetworkPlan(ipv4="172.18.0.1/30", ipv6="fc00::172:18:0:1/126")
    assert plan.addresses() == ["172.18.0.1/30", "fc00::172:18:0:1/126"]


def _addr(family, address, netmask):
    return Mock(family=family, address=address, netmask=netmask)


def test_interface_prefixes_come_from_bound_addresses():
    addrs = {
        "Ethernet 3": [_addr(socket.AF_INET, "192.168.70.106", "255.255.255.0")],
        # Windows reports IPv6 masks as non-contiguous text; the prefix still counts.
        "Wi-Fi": [_addr(socket.AF_INET6, "fd12:3456:789a::5", "ffff:ffff:ffff:ffff::")],
    }
    with patch("psutil.net_if_addrs", return_value=addrs):
        prefixes = interface_network_prefixes()
    assert "192.168.70.0/24" in prefixes
    assert "fd12:3456:789a::/64" in prefixes


def test_interface_scan_handles_a_scoped_address():
    addrs = {"Ethernet 3": [_addr(socket.AF_INET6, "fe80::1%12", "ffff:ffff:ffff:ffff::")]}
    with patch("psutil.net_if_addrs", return_value=addrs):
        assert interface_network_prefixes() == ["fe80::/64"]


def test_interface_scan_survives_a_missing_or_bogus_netmask():
    addrs = {
        "Ethernet 3": [
            _addr(socket.AF_INET, "192.168.70.106", None),
            _addr(socket.AF_INET, "10.0.0.5", "255.0.255.0"),
        ]
    }
    with patch("psutil.net_if_addrs", return_value=addrs):
        assert interface_network_prefixes() == []


def test_detect_combines_interface_prefixes_with_route_prefixes():
    adapter = Mock()
    adapter.get_route_table.return_value = [{"destination": "172.18.0.0/30"}, {"destination": "::/0"}]
    addrs = {"Ethernet 3": [_addr(socket.AF_INET, "192.168.70.106", "255.255.255.0")]}
    with (
        patch("psutil.net_if_addrs", return_value=addrs),
        patch("src.platform.factory.get_network_adapter", return_value=adapter),
    ):
        plan = detect_plan_from_host(capture_ipv6=False)
    assert plan.ipv4 == TUN_IPV4_CANDIDATES[1]


def test_detect_survives_an_unavailable_route_table():
    adapter = Mock()
    adapter.get_route_table.side_effect = RuntimeError("ip: command not found")
    with (
        patch("psutil.net_if_addrs", return_value={}),
        patch("src.platform.factory.get_network_adapter", return_value=adapter),
    ):
        plan = detect_plan_from_host(capture_ipv6=True)
    assert plan.ipv4 == TUN_GATEWAY_IPV4
    assert plan.ipv6 == TUN_GATEWAY_IPV6


def test_plan_tracks_host_state_across_a_network_change():
    """IPv6 appearing after connect is visible on the next plan, which is why the
    interface-change handler re-runs the whole connect path."""
    without_v6 = plan_tun_networks(["192.168.70.0/24"], capture_ipv6=False)
    with_v6 = plan_tun_networks(["192.168.70.0/24"], capture_ipv6=True)
    assert without_v6.ipv6 is None
    assert with_v6.ipv6 == TUN_GATEWAY_IPV6
    assert with_v6.addresses()[-1] == TUN_GATEWAY_IPV6
