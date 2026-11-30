"""Address classification must come from the parser, never from string prefixes."""

import pytest

from src.utils.ip_classification import (
    Ipv6Kind,
    classify_ipv6,
    host_prefix,
    is_host_capable_ipv6,
    is_ipv6,
    is_network_prefix,
    parse_address,
    parse_endpoint,
    parse_interface,
)


@pytest.mark.parametrize(
    "address, kind",
    [
        # Global unicast (Internet-routable) — including privacy/temporary ones,
        # which are ordinary addresses from a routing point of view.
        ("2a02:4540:24:5::1", Ipv6Kind.GLOBAL_UNICAST),
        ("2606:4700:4700::1111", Ipv6Kind.GLOBAL_UNICAST),
        ("2a02:4540:24:5:1a2b:3c4d:5e6f:7a8b", Ipv6Kind.GLOBAL_UNICAST),
        # ULA: private but legitimately routed on NAT66 hosts.
        ("fc00::1", Ipv6Kind.ULA),
        ("fd12:3456:789a::5", Ipv6Kind.ULA),
        ("fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff", Ipv6Kind.ULA),
        # The whole FE80::/10 range, not just the "fe80" prefix.
        ("fe80::1", Ipv6Kind.LINK_LOCAL),
        ("fe81::1", Ipv6Kind.LINK_LOCAL),
        ("fea0::1", Ipv6Kind.LINK_LOCAL),
        ("febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff", Ipv6Kind.LINK_LOCAL),
        ("fe80::1%12", Ipv6Kind.LINK_LOCAL),
        ("::1", Ipv6Kind.LOOPBACK),
        ("::", Ipv6Kind.UNSPECIFIED),
        ("ff02::1", Ipv6Kind.MULTICAST),
        ("ff0e::1", Ipv6Kind.MULTICAST),
        ("::ffff:1.2.3.4", Ipv6Kind.IPV4_MAPPED),
        # Special-purpose ranges that are not native host addresses.
        ("fec0::1", Ipv6Kind.OTHER),  # deprecated site-local
        ("2002::1", Ipv6Kind.OTHER),  # 6to4
        ("100::1", Ipv6Kind.OTHER),  # discard-only
        ("2001::1", Ipv6Kind.OTHER),  # Teredo
        # CIDR and whitespace are tolerated; only the address matters here.
        ("  2a02:4540::1/64 ", Ipv6Kind.GLOBAL_UNICAST),
        ("fd12::5/126", Ipv6Kind.ULA),
    ],
)
def test_classification_table(address, kind):
    assert classify_ipv6(address) is kind


@pytest.mark.parametrize("value", ["192.168.70.106", "bogus", "", "  ", None, 42, "fd12::zz"])
def test_non_ipv6_input_is_not_classified(value):
    assert classify_ipv6(value) is None
    assert is_ipv6(value) is False


@pytest.mark.parametrize(
    "address, expected",
    [
        ("2a02:4540::1", True),
        ("fd12::1", True),
        ("fe80::1", False),
        ("fe80::1%12", False),
        ("::1", False),
        ("::", False),
        ("ff02::1", False),
        ("::ffff:1.2.3.4", False),
        ("fec0::1", False),
        ("192.168.1.1", False),
        ("nonsense", False),
    ],
)
def test_host_capable_ipv6(address, expected):
    assert is_host_capable_ipv6(address) is expected


@pytest.mark.parametrize(
    "address, expected",
    [
        ("188.114.99.6", "188.114.99.6/32"),
        ("2606:4700:4700::1111", "2606:4700:4700::1111/128"),
        ("2606:4700:4700::1111/128", "2606:4700:4700::1111/128"),
        ("fe80::1%12", "fe80::1%12/128"),
        ("bogus", None),
        ("", None),
    ],
)
def test_host_prefix_is_family_correct(address, expected):
    assert host_prefix(address) == expected


def test_parse_tolerates_but_reports_invalid():
    assert str(parse_address("192.168.1.1")) == "192.168.1.1"
    assert parse_address("300.1.1.1") is None


def test_a_network_prefix_is_not_a_host_route():
    """Turning 10.0.0.0/8 into 10.0.0.0/32 would bypass the range the user listed."""
    assert host_prefix("10.0.0.0/8") is None
    assert host_prefix("fd12:3456:789a::/64") is None
    assert host_prefix("10.0.0.1/32") == "10.0.0.1/32"
    assert is_network_prefix("10.0.0.0/8")
    assert not is_network_prefix("10.0.0.1/32")


@pytest.mark.parametrize("value,prefix", [("10.0.0.1/30", 30), ("fd12::1/64", 64), ("1.2.3.4", None)])
def test_interface_parsing_keeps_a_valid_prefix(value, prefix):
    assert parse_interface(value)[1] == prefix


@pytest.mark.parametrize("value", ["1.2.3.4/33", "::1/129", "1.2.3.4/-1", "1.2.3.4/abc", "1.2.3.4/", "/24", ""])
def test_invalid_cidr_is_rejected_not_stripped(value):
    assert parse_address(value) is None
    assert parse_interface(value) is None


@pytest.mark.parametrize("value", ["fe80::1%12", "fe80::1%12/64"])
def test_scoped_addresses_keep_their_scope(value):
    assert classify_ipv6(value) is Ipv6Kind.LINK_LOCAL


@pytest.mark.parametrize(
    "value,expected",
    [
        ("1.2.3.4", ("1.2.3.4", None)),
        ("2606:4700:4700::1111", ("2606:4700:4700::1111", None)),
        ("1.2.3.4:443", ("1.2.3.4", 443)),
        ("[2606:4700:4700::1111]:443", ("2606:4700:4700::1111", 443)),
        ("[::1]", ("::1", None)),
        ("dns.example", ("dns.example", None)),
        ("dns.example:853", ("dns.example", 853)),
        ("fe80::1%12", ("fe80::1%12", None)),
    ],
)
def test_endpoint_parsing(value, expected):
    assert parse_endpoint(value) == expected


@pytest.mark.parametrize("value", ["", ":443", "[2606::1]:abc", "host:notaport", "[2606::1", None, 42])
def test_invalid_endpoints(value):
    assert parse_endpoint(value) is None
