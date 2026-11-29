"""The TUN IPv6 prefix must be a real RFC 4193 locally assigned ULA.

RFC 4193 puts locally assigned addresses in ``fd00::/8`` — the L bit set.
``fc00::/8`` is still undefined, and the previous fixed candidates
(``fc00::172:18:0:1/126`` …) also made every installation choose the same
address, so two XenRay clients on one LAN collided and nothing was random.
"""

import ipaddress
import random
from unittest.mock import Mock

import pytest

from src.core.config_builders.singbox_config_builder import SingboxConfigBuilder
from src.core.tun_network_plan import TunNetworkExhausted, TunNetworkPlan, allocate_ula_network, plan_tun_networks
from src.services.connection.tun_injector import TunInjector

ULA = ipaddress.ip_network("fd00::/8")
LOCAL_ASSIGNED = ipaddress.ip_network("fd00::/8")
UNDEFINED = ipaddress.ip_network("fc00::/8")


class ScriptedRng:
    def __init__(self, *values):
        self.values = list(values)

    def getrandbits(self, bits):
        return self.values.pop(0)


def _tun(address: str) -> ipaddress.IPv6Network:
    return ipaddress.ip_network(address, strict=False)


def test_every_allocated_address_is_locally_assigned():
    for _ in range(200):
        address = allocate_ula_network([], random.Random())
        assert ipaddress.ip_address(address.split("/")[0]) in LOCAL_ASSIGNED


def test_nothing_outside_fd00_is_ever_produced():
    """fc00::/8 is not "ULA but worse" — it is not assigned for local use."""
    for _ in range(200):
        network = _tun(allocate_ula_network([]))
        assert network.subnet_of(ULA)
        assert not network.subnet_of(UNDEFINED)


def test_the_address_sits_in_a_48_with_a_126_inside_it():
    address = allocate_ula_network([], random.Random(9))
    host = ipaddress.ip_address(address.split("/")[0])
    tun = _tun(address)

    assert tun.prefixlen == 126
    assert host in tun
    # the /48 that RFC 4193 describes is the ULA prefix plus the global ID
    prefix_48 = ipaddress.ip_network(f"{host}/48", strict=False)
    assert prefix_48.subnet_of(ULA)
    assert tun.subnet_of(prefix_48)


def test_the_host_address_is_the_first_usable_member():
    """Peer derivation (sing-box gateway, systemd-resolved) assumes ::1/::2."""
    tun = _tun(allocate_ula_network([], random.Random(11)))
    assert str(tun.network_address + 1) == allocate_ula_network([], random.Random(11)).split("/")[0]


def test_the_global_id_is_not_sequential():
    draws = {allocate_ula_network([], random.Random(seed)) for seed in range(50)}
    assert len(draws) == 50
    prefixes = {str(ipaddress.ip_network(f"{d.split('/')[0]}/48", strict=False)) for d in draws}
    assert len(prefixes) == 50


def test_a_taken_prefix_is_skipped_not_reused():
    taken = "fd12:3456:789a::/64"
    address = allocate_ula_network([ipaddress.ip_network(taken)], ScriptedRng(0x123456789A, 0x0FEDCBA987))
    assert not _tun(address).overlaps(ipaddress.ip_network(taken))


def test_an_unrelenting_source_exhausts_instead_of_colliding():
    taken = [ipaddress.ip_network("fd12:3456:789a::/64")]
    with pytest.raises(TunNetworkExhausted):
        allocate_ula_network(taken, ScriptedRng(*[0x123456789A] * 8))


def test_ipv4_collisions_are_untouched_by_the_ula_allocation():
    plan = plan_tun_networks(["172.18.0.0/30"], capture_ipv6=True)
    assert plan.ipv4 == "172.19.0.1/30"
    assert plan.ipv6 is not None


def test_the_plan_cannot_be_mutated_after_allocation():
    plan = plan_tun_networks([], capture_ipv6=True)
    with pytest.raises(Exception):
        plan.ipv6 = "fd00::1/126"


def test_one_plan_reaches_both_cores_unchanged():
    plan = plan_tun_networks([], capture_ipv6=True)
    cfg = SingboxConfigBuilder().build(socks_port=10805, proxy_server_ip=["188.114.99.6"], plan=plan)
    assert cfg["inbounds"][0]["address"] == [plan.ipv4, plan.ipv6]

    ctx = Mock()
    ctx.routing.load_toggles.return_value = {}
    ctx.routing.load_rules.return_value = {"direct": [], "proxy": [], "block": []}
    ctx.settings.get_sni_spoof_enabled.return_value = False
    config = {"inbounds": [], "outbounds": [{"protocol": "freedom", "tag": "direct"}], "routing": {"rules": []}}
    TunInjector(ctx).inject(config, dns_servers=["1.1.1.1"], mtu=1420, plan=plan)
    assert config["inbounds"][0]["settings"]["gateway"] == [plan.ipv4, plan.ipv6]


def test_the_documented_plan_carries_the_ula_as_an_address():
    plan = TunNetworkPlan(ipv4="172.19.0.1/30", ipv6="fd42:1234:5678::1/126")
    assert plan.addresses() == ["172.19.0.1/30", "fd42:1234:5678::1/126"]
    assert plan.captures_ipv6
