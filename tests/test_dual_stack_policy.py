"""The parts of dual-stack behaviour that must stay explicit, not incidental.

Nothing here claims IPv6 Internet delivery works: it pins the decisions the code
makes, so a future change cannot silently flip them.
"""

from ipaddress import ip_network

from src.core.constants import TUN_GATEWAY_IPV4, TUN_ROUTE_IPV4, TUN_ROUTE_IPV6
from src.core.singbox.builders.dns_config_builder import DnsConfigBuilder
from src.core.tun_network_plan import plan_tun_networks as _plan
from src.utils.ip_classification import is_host_capable_ipv6

TUN_GATEWAY_IPV6 = _plan([], capture_ipv6=True).ipv6


def test_singbox_dns_strategy_is_declared_and_ipv4_only():
    """AAAA lookups are suppressed on purpose.

    ``strategy: ipv4_only`` makes sing-box ignore AAAA answers, so a hostname
    never resolves to an address the tunnel cannot carry. Switching it requires
    an IPv6 outbound decision first, which this test refuses to assume.
    """
    dns = DnsConfigBuilder().build(local_dns_server=None)
    assert dns["strategy"] == "ipv4_only"


def test_tun_address_and_route_families_are_paired():
    """An address without its default route (or the reverse) is not a capture."""
    assert ip_network(TUN_GATEWAY_IPV4, strict=False).version == ip_network(TUN_ROUTE_IPV4).version == 4
    assert ip_network(TUN_GATEWAY_IPV6, strict=False).version == ip_network(TUN_ROUTE_IPV6).version == 6
    assert TUN_ROUTE_IPV4.partition("/")[2] == "0" and TUN_ROUTE_IPV6 == "::/0"
    assert TUN_GATEWAY_IPV6.endswith("/126"), "a host prefix breaks gateway derivation"


def test_ipv6_capture_is_only_claimed_for_real_host_capability():
    assert is_host_capable_ipv6("2a02:4540:24:5::1")  # global
    assert is_host_capable_ipv6("fd12:3456:789a::5")  # ULA / NAT66
    assert not is_host_capable_ipv6("fe80::1")  # link-local only
