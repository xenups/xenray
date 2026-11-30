"""Windows route table reading: the evidence that decides IPv6 capture.

Regressions for two real defects:

* ``Get-NetRoute`` reports ``AddressFamily`` as IPv4 = 2, **IPv6 = 23** - not 6.
  Mapping anything but 23 to IPv4 made a dual-stack host (a live
  ``2a01:5ec0::/...`` default route) look IPv6-less, so the TUN stayed IPv4-only.
* Windows prefers a default route by ``EffectiveMetric = RouteMetric +
  InterfaceMetric``, not by ``RouteMetric`` alone, so a low route metric on a
  high-metric interface is not the preferred path.
"""

import json
from unittest.mock import Mock, patch

import pytest

from src.platform.windows.network import WindowsNetworkAdapter, read_route_table


def _v6(ifindex=11, alias="Ethernet 3", route_metric=256, gateway="fe80::9aa9:42ff:fe54:c11b"):
    return {
        "AddressFamily": 23,
        "DestinationPrefix": "::/0",
        "InterfaceIndex": ifindex,
        "InterfaceAlias": alias,
        "NextHop": gateway,
        "RouteMetric": route_metric,
    }


def _v4(ifindex=11, alias="Ethernet 3", route_metric=25):
    return {
        "AddressFamily": 2,
        "DestinationPrefix": "0.0.0.0/0",
        "InterfaceIndex": ifindex,
        "InterfaceAlias": alias,
        "NextHop": "192.168.70.1",
        "RouteMetric": route_metric,
    }


def _iface(ifindex, metric, family=23):
    return {"AddressFamily": family, "InterfaceIndex": ifindex, "InterfaceMetric": metric}


def _payload(routes=(), interfaces=()):
    return json.dumps({"routes": list(routes), "interfaces": list(interfaces)})


def _run(stdout):
    return Mock(returncode=0, stdout=stdout, stderr="")


def _read(routes=(), interfaces=()):
    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
        patch("subprocess.run", return_value=_run(_payload(routes, interfaces))),
    ):
        return read_route_table()


# ---------------------------------------------------------------------------
# AddressFamily: strict mapping, never a fallback to IPv4
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "family,expected",
    [(2, 4), (23, 6), (4, 4), (6, 6), ("IPv4", 4), ("IPv6", 6), ("ipv6", 6)],
)
def test_known_address_families(family, expected):
    rows = _read([dict(_v6(), AddressFamily=family)], [_iface(11, 5)])
    assert [row["family"] for row in rows] == [expected]


@pytest.mark.parametrize("family", [None, 0, 99, "IPv9", "", "6"])
def test_unknown_address_family_is_skipped_not_ipv4(family):
    rows = _read([dict(_v6(), AddressFamily=family)], [_iface(11, 5)])
    assert rows == []


def test_mixed_families_are_kept_apart():
    rows = _read([_v6(), _v4()], [_iface(11, 5, 23), _iface(11, 5, 2)])
    assert {row["destination"]: row["family"] for row in rows} == {"::/0": 6, "0.0.0.0/0": 4}


# ---------------------------------------------------------------------------
# Effective metric: RouteMetric + InterfaceMetric
# ---------------------------------------------------------------------------


def test_interface_metric_is_joined_by_index_and_family():
    rows = _read([_v6()], [_iface(11, 25), _iface(11, 5000, family=2)])
    assert rows[0]["metric"] == 256
    assert rows[0]["interface_metric"] == 25
    assert rows[0]["effective_metric"] == 281


def test_missing_interface_metric_leaves_only_the_route_metric():
    rows = _read([_v6()], [])
    assert rows[0]["interface_metric"] == 0
    assert rows[0]["effective_metric"] == rows[0]["metric"]


def test_lower_route_metric_on_a_worse_interface_loses():
    """Route A: 256 + 9000 = 9256. Route B: 300 + 5 = 305. Windows picks B."""
    a = _v6(ifindex=11, alias="TAP-Windows Adapter V9", route_metric=256)
    b = _v6(ifindex=30, alias="Ethernet 3", route_metric=300)
    adapter = WindowsNetworkAdapter()
    adapter._route_table_cache = None
    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
        patch("subprocess.run", return_value=_run(_payload([a, b], [_iface(11, 9000), _iface(30, 5)]))),
    ):
        assert adapter.get_ipv6_default_route()["interface"] == "Ethernet 3"


def test_interface_metric_change_flips_the_winner():
    a = _v6(ifindex=11, alias="Ethernet 3", route_metric=256)
    b = _v6(ifindex=30, alias="Tailscale", route_metric=300)

    def winner(metrics):
        interfaces = [_iface(11, metrics[0]), _iface(30, metrics[1])]
        adapter = WindowsNetworkAdapter()
        adapter._route_table_cache = None
        with (
            patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
            patch("subprocess.run", return_value=_run(_payload([a, b], interfaces))),
        ):
            return adapter.get_ipv6_default_route()["interface"]

    assert winner((5, 9000)) == "Ethernet 3"
    assert winner((9000, 5)) == "Tailscale"


def test_equal_effective_metrics_break_on_interface_index():
    """Same metric twice must answer the same way every time, not by list order."""
    a = _v6(ifindex=30, alias="Tailscale", route_metric=256)
    b = _v6(ifindex=11, alias="Ethernet 3", route_metric=256)
    interfaces = [_iface(30, 5), _iface(11, 5)]
    for routes in ([a, b], [b, a]):
        adapter = WindowsNetworkAdapter()
        adapter._route_table_cache = None
        with (
            patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
            patch("subprocess.run", return_value=_run(_payload(routes, interfaces))),
        ):
            assert adapter.get_ipv6_default_route()["interface"] == "Ethernet 3"


# ---------------------------------------------------------------------------
# Payload shapes and failures
# ---------------------------------------------------------------------------


def test_single_object_payload_is_accepted():
    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
        patch("subprocess.run", return_value=_run(json.dumps(_v6()))),
    ):
        assert len(read_route_table()) == 1


@pytest.mark.parametrize("stdout", ["", "not json", "{}", '{"routes": null, "interfaces": null}'])
def test_unreadable_output_yields_no_rows(stdout):
    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
        patch("subprocess.run", return_value=_run(stdout)),
    ):
        assert read_route_table() == []


def test_powershell_failure_is_silent():
    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
        patch("subprocess.run", return_value=Mock(returncode=1, stdout="", stderr="denied")),
    ):
        assert read_route_table() == []
    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
        patch("subprocess.run", side_effect=OSError("powershell missing")),
    ):
        assert read_route_table() == []


def test_route_table_is_cached_briefly():
    adapter = WindowsNetworkAdapter()
    adapter._route_table_cache = None
    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
        patch("subprocess.run", return_value=_run(_payload([_v4()], [_iface(11, 5, 2)]))) as run,
    ):
        adapter.get_route_table()
        adapter.get_route_table()
    assert run.call_count == 1


def test_read_route_table_hides_console_window():
    fake_adapter = Mock()
    fake_adapter.get_subprocess_flags.return_value = 0x08000000
    fake_startupinfo = object()
    fake_adapter.get_startupinfo.return_value = fake_startupinfo

    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=None),
        patch("src.platform.windows.network.get_process_adapter", return_value=fake_adapter),
        patch("subprocess.run", return_value=_run(_payload([_v4()], [_iface(11, 5, 2)]))) as run,
    ):
        read_route_table()

    kwargs = run.call_args.kwargs
    assert kwargs["creationflags"] == 0x08000000
    assert kwargs["startupinfo"] is fake_startupinfo


def test_read_route_table_prefers_iphlpapi_without_subprocess():
    fake_rows = [{"family": 4, "destination": "0.0.0.0/0", "effective_metric": 25}]
    with (
        patch("src.platform.windows.network._read_route_table_iphlpapi", return_value=fake_rows),
        patch("subprocess.run") as run,
    ):
        assert read_route_table() == fake_rows
    run.assert_not_called()
