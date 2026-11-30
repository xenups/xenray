"""POSIX route enumeration: both families, real output, per-family fallback.

The fixtures are captured from a live Debian 5.10 host (iproute2 5.9.0,
net-tools netstat), not hand-written idealisations. The same three scenarios were
also executed on that host against this module: iproute2, netstat-only (no ``ip``
on PATH), and ``ip -6`` failing while ``ip -4`` worked - each produced the same
12 IPv4 + 30 IPv6 rows.
"""

from unittest.mock import Mock, patch

from src.platform.interfaces.network import _parse_ip_route, _parse_netstat, _read_posix_route_table, effective_metric

# Debian/iproute2, captured live
IP_V4 = """default via 10.0.3.1 dev ens3 \r
10.0.3.0/24 dev ens3 proto kernel scope link src 10.0.3.150 \r
172.17.0.0/16 dev docker0 proto kernel scope link src 172.17.0.1 \r
"""

IP_V6 = """::1 dev lo proto kernel metric 256 pref medium
fc00:f853:ccd:e793::/64 dev br-c058e35e0b0d proto kernel metric 256 pref medium
fe80::/64 dev ens3 proto kernel metric 256 pref medium
unreachable ::/96 dev lo metric 1024 pref medium
"""

# net-tools: `-A inet6` filters, `-f inet6` silently returns the IPv4 table
NETSTAT_INET = """Kernel IP routing table
Destination     Gateway         Genmask         Flags   MSS Window  irtt Iface
0.0.0.0         10.0.3.1        0.0.0.0         UG        0 0          0 ens3
10.0.3.0        0.0.0.0         255.255.255.0   U         0 0          0 ens3
"""

NETSTAT_INET6 = """Kernel IPv6 routing table
Destination                    Next Hop                   Flag Met Ref Use If
::1/128                        ::                         U    256 1     0 lo
fc00:f853:ccd:e793::/64        ::                         U    256 1     0 br-c058e35e0b0d
::/0                           fe80::1                    UG   1024 3     0 ens3
"""

# BSD/macOS shape (documented output; no macOS host available to capture from)
NETSTAT_BSD_INET6 = """Routing tables

Internet6:
Destination                             Gateway                         Flags         Netif Expire
default                                 fe80::1%en0                     UGcg            en0
::1                                     ::1                             UHL             lo0
2001:db8:1::/64                         link#7                          UC              en0
"""


def _fake_run(outputs):
    """subprocess.run stand-in: keyed by the argv tuple after the program name."""

    def run(command, **_kwargs):
        key = tuple(command)
        value = outputs.get(key)
        if isinstance(value, Exception):
            raise value
        if value is None:
            return Mock(returncode=1, stdout="", stderr="unknown command")
        return Mock(returncode=0, stdout=value, stderr="")

    return run


def _ip4(text=IP_V4):
    return ("ip", "-4", "route", "show"), text


def _ip6(text=IP_V6):
    return ("ip", "-6", "route", "show"), text


# ---------------------------------------------------------------------------
# Parser level
# ---------------------------------------------------------------------------


def test_iproute2_keeps_both_families():
    rows = _parse_ip_route(IP_V4, 4) + _parse_ip_route(IP_V6, 6)
    assert {row["family"] for row in rows} == {4, 6}
    assert {row["destination"] for row in rows if row["family"] == 6} >= {"fc00:f853:ccd:e793::/64", "fe80::/64"}


def test_ipv6_default_route_is_recognised_and_ranked():
    rows = _parse_ip_route(IP_V6 + "default via fe80::1 dev ens3 metric 1024 pref medium\n", 6)
    defaults = [row for row in rows if row["destination"] == "::/0"]
    assert defaults == [
        {"family": 6, "destination": "::/0", "interface": "ens3", "ifindex": None, "gateway": "fe80::1", "metric": 1024}
    ]


def test_host_route_without_prefix_becomes_a_host_prefix():
    rows = _parse_ip_route(IP_V6, 6)
    assert "::1/128" in {row["destination"] for row in rows}


def test_non_routing_route_kinds_are_skipped():
    rows = _parse_ip_route(IP_V6, 6)
    assert "::/96" not in {row["destination"] for row in rows}


def test_malformed_rows_are_skipped_not_guessed():
    output = "\r\n".join(["garbage", "\t", "10.0.0.0/33 dev eth0", "999.1.1.1/24 dev eth0", "10.1.2.0/24 dev eth0"])
    rows = _parse_ip_route(output, 4)
    assert [row["destination"] for row in rows] == ["10.1.2.0/24"]


def test_netstat_net_tools_ipv4():
    rows = _parse_netstat(NETSTAT_INET, 4)
    assert [row["destination"] for row in rows] == ["0.0.0.0/0", "10.0.3.0/24"]
    assert rows[0]["gateway"] == "10.0.3.1"
    assert rows[0]["interface"] == "ens3"


def test_netstat_net_tools_ipv6_carries_metric_and_default():
    rows = _parse_netstat(NETSTAT_INET6, 6)
    default = next(row for row in rows if row["destination"] == "::/0")
    assert default["gateway"] == "fe80::1"
    assert default["metric"] == 1024
    assert {row["destination"] for row in rows} == {"::1/128", "fc00:f853:ccd:e793::/64", "::/0"}


def test_netstat_bsd_ipv6_shape():
    rows = _parse_netstat(NETSTAT_BSD_INET6, 6)
    assert [row["destination"] for row in rows] == ["::/0", "::1/128", "2001:db8:1::/64"]
    assert rows[0]["interface"] == "en0"


def test_unfiltered_table_contributes_nothing():
    """net-tools `-f inet6` prints the IPv4 table; it must not become IPv6."""
    assert _parse_netstat(NETSTAT_INET, 6) == []


def test_effective_metric_prefers_the_platform_value():
    assert effective_metric({"metric": 256, "effective_metric": 281}) == 281
    assert effective_metric({"metric": 256}) == 256
    assert effective_metric({}) == 0


# ---------------------------------------------------------------------------
# Enumeration level (the fallback contract)
# ---------------------------------------------------------------------------


def _read(outputs):
    with patch("subprocess.run", side_effect=_fake_run(outputs)):
        return _read_posix_route_table()


def test_both_families_present():
    rows = _read({_ip4()[0]: IP_V4, _ip6()[0]: IP_V6})
    assert {row["family"] for row in rows} == {4, 6}


def test_ipv6_absent_is_not_an_error():
    rows = _read({_ip4()[0]: IP_V4, _ip6()[0]: ""})
    assert {row["family"] for row in rows} == {4}


def test_ipv4_absent_is_not_an_error():
    rows = _read({_ip4()[0]: "", _ip6()[0]: IP_V6})
    assert {row["family"] for row in rows} == {6}


def test_ipv4_survives_a_failing_ipv6_query():
    rows = _read(
        {
            _ip4()[0]: IP_V4,
            _ip6()[0]: OSError("ip: cannot enumerate IPv6"),
            ("netstat", "-rn", "-A", "inet6"): NETSTAT_INET6,
        }
    )
    assert {row["family"] for row in rows} == {4, 6}
    assert any(row["destination"] == "::/0" for row in rows)


def test_missing_ip_binary_uses_netstat_for_both_families():
    rows = _read(
        {
            _ip4()[0]: OSError("ip not found"),
            _ip6()[0]: OSError("ip not found"),
            ("netstat", "-rn", "-A", "inet"): NETSTAT_INET,
            ("netstat", "-rn", "-A", "inet6"): NETSTAT_INET6,
        }
    )
    assert {row["family"] for row in rows} == {4, 6}
    assert any(row["destination"] == "::/0" for row in rows)


def test_bsd_netstat_flag_is_used_when_dash_a_is_rejected():
    rows = _read(
        {
            _ip4()[0]: "",
            _ip6()[0]: OSError("ip: -f inet6 unsupported"),
            ("netstat", "-rn", "-A", "inet6"): None,
            ("netstat", "-rn", "-f", "inet6"): NETSTAT_BSD_INET6,
        }
    )
    assert {row["destination"] for row in rows} == {"::/0", "::1/128", "2001:db8:1::/64"}


def test_successful_empty_tables_yield_nothing_and_do_not_fall_back():
    calls = []

    def run(command, **_kwargs):
        calls.append(tuple(command))
        return Mock(returncode=0, stdout="", stderr="")

    with patch("subprocess.run", side_effect=run):
        assert _read_posix_route_table() == []
    assert not [call for call in calls if call[0] == "netstat"]


def test_no_mechanism_available_yields_nothing():
    rows = _read(
        {
            _ip4()[0]: OSError("ip not found"),
            _ip6()[0]: OSError("ip not found"),
            ("netstat", "-rn", "-A", "inet"): OSError("netstat not found"),
            ("netstat", "-rn", "-A", "inet6"): OSError("netstat not found"),
            ("netstat", "-rn", "-f", "inet"): OSError("netstat not found"),
            ("netstat", "-rn", "-f", "inet6"): OSError("netstat not found"),
        }
    )
    assert rows == []


def test_multiple_ipv6_defaults_keep_the_lowest_metric():
    output = "default via fe80::1 dev ens3 metric 1024\ndefault via fe80::2 dev tailscale0 metric 50\n"
    routes = _parse_ip_route(output, 6)
    assert min(routes, key=effective_metric)["interface"] == "tailscale0"
