"""Windows route table reading: the evidence that decides IPv6 capture.

Regression for a real defect: ``Get-NetRoute`` reports ``AddressFamily`` as
IPv4 = 2, **IPv6 = 23** — not 6. Mapping anything but 23 to IPv4 made a
dual-stack host (a live 2a01:5ec0::/… default route) look IPv6-less, so the TUN
stayed IPv4-only and every IPv6 packet left through the physical NIC.
"""

import json
from unittest.mock import Mock, patch

from src.platform.windows.network import WindowsNetworkAdapter, read_route_table


def _route_json(*rows):
    return json.dumps(list(rows))


V6_DEFAULT = {
    "AddressFamily": 23,
    "DestinationPrefix": "::/0",
    "InterfaceIndex": 11,
    "InterfaceAlias": "Ethernet 3",
    "NextHop": "fe80::9aa9:42ff:fe54:c11b",
    "RouteMetric": 256,
}
V4_DEFAULT = {
    "AddressFamily": 2,
    "DestinationPrefix": "0.0.0.0/0",
    "InterfaceIndex": 11,
    "InterfaceAlias": "Ethernet 3",
    "NextHop": "192.168.70.1",
    "RouteMetric": 25,
}


def _run(stdout):
    return Mock(returncode=0, stdout=stdout, stderr="")


def test_address_family_23_is_ipv6():
    with patch("subprocess.run", return_value=_run(_route_json(V6_DEFAULT, V4_DEFAULT))):
        rows = read_route_table()
    families = {row["destination"]: row["family"] for row in rows}
    assert families["::/0"] == 6
    assert families["0.0.0.0/0"] == 4


def test_ipv6_default_route_is_visible_through_the_adapter():
    adapter = WindowsNetworkAdapter()
    adapter._route_table_cache = None
    with patch("subprocess.run", return_value=_run(_route_json(V6_DEFAULT, V4_DEFAULT))):
        route = adapter.get_ipv6_default_route()
    assert route["interface"] == "Ethernet 3"
    assert route["ifindex"] == 11
    assert route["gateway"].startswith("fe80::")


def test_lowest_metric_default_route_wins():
    slower = dict(V6_DEFAULT, RouteMetric=9000, InterfaceAlias="TAP-Windows Adapter V9")
    adapter = WindowsNetworkAdapter()
    adapter._route_table_cache = None
    with patch("subprocess.run", return_value=_run(_route_json(slower, V6_DEFAULT))):
        assert adapter.get_ipv6_default_route()["interface"] == "Ethernet 3"


def test_single_object_payload_is_accepted():
    with patch("subprocess.run", return_value=_run(json.dumps(V6_DEFAULT))):
        assert len(read_route_table()) == 1


def test_unreadable_output_yields_no_rows():
    for stdout in ("", "not json", "{}"):
        with patch("subprocess.run", return_value=_run(stdout)):
            rows = read_route_table()
        assert rows == [] or rows[0]["destination"] is None


def test_powershell_failure_is_silent():
    with patch("subprocess.run", return_value=Mock(returncode=1, stdout="", stderr="denied")):
        assert read_route_table() == []
    with patch("subprocess.run", side_effect=OSError("powershell missing")):
        assert read_route_table() == []


def test_route_table_is_cached_briefly():
    adapter = WindowsNetworkAdapter()
    adapter._route_table_cache = None
    with patch("subprocess.run", return_value=_run(_route_json(V4_DEFAULT))) as run:
        adapter.get_route_table()
        adapter.get_route_table()
    assert run.call_count == 1
