"""TUN network allocation must avoid the networks the host already uses.

A fixed prefix hijacks whatever real route it happens to cover — the previous
10.0.0.1/16 covered every 10.0.x LAN — so candidates are validated against the
live route table and interface prefixes before one is chosen.
"""

import socket
from ipaddress import ip_network
from unittest.mock import Mock, patch

import pytest

from src.core.constants import TUN_GATEWAY_IPV4, TUN_IPV4_CANDIDATES
from src.core.tun_network_plan import (
    TunNetworkExhausted,
    TunNetworkPlan,
    detect_plan_from_host,
    interface_network_prefixes,
    plan_tun_networks,
)


class _Rng:
    """A scripted random source, so the /48 global ID is predictable in tests."""

    def __init__(self, *values):
        self.values = list(values)

    def getrandbits(self, bits):
        return self.values.pop(0) & ((1 << bits) - 1)


def test_no_conflicts_takes_the_first_ipv4_candidate_and_a_fresh_ula():
    plan = plan_tun_networks([], capture_ipv6=True)
    assert plan.ipv4 == TUN_GATEWAY_IPV4
    assert ip_network(plan.ipv6, strict=False).subnet_of(ip_network("fd00::/8"))
    assert plan.captures_ipv6


def test_ipv4_only_host_gets_no_ipv6_network():
    plan = plan_tun_networks([], capture_ipv6=False)
    assert plan.ipv6 is None
    assert plan.addresses() == [plan.ipv4]


def test_default_networks_are_not_the_broad_prefixes_they_replaced():
    for candidate in TUN_IPV4_CANDIDATES:
        assert ip_network(candidate, strict=False).prefixlen >= 30


def test_existing_ipv4_subnet_collision_moves_to_the_next_candidate():
    plan = plan_tun_networks(["172.18.0.0/16"], capture_ipv6=False)
    assert plan.ipv4 == TUN_IPV4_CANDIDATES[1]


def test_an_allocated_ula_never_lands_on_an_existing_route():
    taken = "fd12:3456:789a::/64"  # global ID 0x123456789a already in use
    plan = plan_tun_networks([taken], capture_ipv6=True, rng=_Rng(0x123456789A, 0xABCDEF0123))
    assert plan.ipv6.startswith("fdab:cdef:123:")
    assert not ip_network(plan.ipv6, strict=False).overlaps(ip_network(taken))


def test_routes_and_prefixes_are_both_considered():
    occupied = ["fd12:3456:789a::/64", "172.18.0.0/30"]
    plan = plan_tun_networks(occupied, capture_ipv6=True, rng=_Rng(0x123456789A, 0xABCDEF0123))
    assert plan.ipv4 == TUN_IPV4_CANDIDATES[1]
    assert plan.ipv6.startswith("fdab:cdef:123:")


def test_dual_stack_conflicts_are_tracked_per_family():
    """An IPv4 conflict must not cost the IPv6 allocation, and vice versa."""
    plan = plan_tun_networks(["172.18.0.0/30", "172.19.0.0/30"], capture_ipv6=True)
    assert plan.ipv4 == TUN_IPV4_CANDIDATES[2]
    assert plan.ipv6 is not None


def test_exhaustion_fails_instead_of_hijacking_a_route():
    with pytest.raises(TunNetworkExhausted):
        plan_tun_networks(list(TUN_IPV4_CANDIDATES), capture_ipv6=False)
    # a source that keeps drawing the same taken global ID never frees a /126
    plan_tun_networks([], capture_ipv6=False)
    with pytest.raises(TunNetworkExhausted):
        plan_tun_networks(["fd12:3456:789a::/64"], capture_ipv6=True, rng=_Rng(*[0x123456789A] * 8))


def test_unparseable_occupants_are_ignored_not_fatal():
    plan = plan_tun_networks(["", "not-a-network", None], capture_ipv6=True)
    assert plan.ipv4 == TUN_GATEWAY_IPV4
    assert plan.ipv6 is not None


def test_selection_is_stable_for_one_connection_and_fresh_for_the_next():
    rng = _Rng(0x1111111111, 0x2222222222)
    first = plan_tun_networks(["172.18.0.0/30"], capture_ipv6=True, rng=rng)
    same = plan_tun_networks(["172.18.0.0/30"], capture_ipv6=True, rng=_Rng(0x1111111111))
    assert first == same  # a fixed source allocates the same plan
    assert first != plan_tun_networks(["172.18.0.0/30"], capture_ipv6=True, rng=_Rng(0x2222222222))


def test_selection_changes_when_a_conflicting_route_appears():
    before = plan_tun_networks(["172.18.0.0/30"], capture_ipv6=True)
    after = plan_tun_networks(["172.18.0.0/30", "172.19.0.0/30"], capture_ipv6=True)
    assert before.ipv4 != after.ipv4


def test_addresses_are_ipv4_first_and_host_prefix_correct():
    plan = TunNetworkPlan(ipv4="172.18.0.1/30", ipv6="fd42::1/126")
    assert plan.addresses() == ["172.18.0.1/30", "fd42::1/126"]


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
    assert plan.ipv6 is not None  # an unreadable table must not cost the IPv6 plan


def test_plan_tracks_host_state_across_a_network_change():
    """IPv6 appearing after connect is visible on the next plan, which is why the
    interface-change handler re-runs the whole connect path."""
    without_v6 = plan_tun_networks(["192.168.70.0/24"], capture_ipv6=False)
    with_v6 = plan_tun_networks(["192.168.70.0/24"], capture_ipv6=True)
    assert without_v6.ipv6 is None
    assert with_v6.ipv6 is not None
    assert with_v6.addresses()[-1] == with_v6.ipv6
