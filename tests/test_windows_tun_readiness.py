"""Windows TUN readiness must see IPv6, and must not mistake presence for usable.

Production failure this covers:

    TUN interface 'SINGTUN' not ready after 34 attempts (5.0s)
    missing fd00::172:18:0:1

IPv4 passed and IPv6 never could: ``is_interface_ready`` collected only
``AF_INET`` addresses and compared raw strings, so an expected ULA was never in
the compared list no matter how long the wait ran.
"""

import json
import socket
import time
from ipaddress import ip_address as ipaddress_address
from unittest.mock import Mock, patch

import pytest

from src.platform.windows.network import WindowsNetworkAdapter

TUN = "SINGTUN"
V4 = "172.19.0.1"
V6 = "fd42:1234:5678::1"


def _addr(family, address):
    return Mock(family=family, address=address, netmask=None)


def _adapter(addrs, up=True):
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    with (
        patch("psutil.net_if_addrs", return_value={TUN: addrs}),
        patch("psutil.net_if_stats", return_value={TUN: Mock(isup=up)}),
        patch.object(WindowsNetworkAdapter, "is_ipv6_address_usable", return_value=True),
    ):
        return adapter


def _ready(addrs, expected, up=True, usable=True):
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    with (
        patch("psutil.net_if_addrs", return_value={TUN: addrs}),
        patch("psutil.net_if_stats", return_value={TUN: Mock(isup=up)}),
        patch.object(WindowsNetworkAdapter, "is_ipv6_address_usable", return_value=usable),
    ):
        return adapter.is_interface_ready(TUN, expected)


def test_both_families_ready():
    addrs = [_addr(socket.AF_INET, V4), _addr(socket.AF_INET6, V6)]
    assert _ready(addrs, f"{V4}/30")
    assert _ready(addrs, f"{V6}/126")


def test_ipv4_ready_ipv6_missing_is_not_ready():
    """The reported failure: v4 was fine, the ULA was never matched."""
    addrs = [_addr(socket.AF_INET, V4)]
    assert _ready(addrs, f"{V4}/30") is True
    assert _ready(addrs, f"{V6}/126") is False


def test_ipv6_compared_by_value_not_by_string():
    addrs = [_addr(socket.AF_INET6, "FD42:1234:5678:0:0:0:0:1")]
    assert _ready(addrs, f"{V6}/126") is True


def test_a_scope_suffix_on_a_link_local_does_not_break_comparison():
    addrs = [_addr(socket.AF_INET6, "fe80::1%11"), _addr(socket.AF_INET6, V6)]
    assert _ready(addrs, f"{V6}/126") is True


def test_a_different_interface_does_not_satisfy_readiness():
    other = _addr(socket.AF_INET6, V6)
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    with (
        patch("psutil.net_if_addrs", return_value={"Ethernet 3": [other]}),
        patch("psutil.net_if_stats", return_value={"Ethernet 3": Mock(isup=True)}),
    ):
        assert adapter.is_interface_ready(TUN, f"{V6}/126") is False


def test_an_interface_that_is_down_is_not_ready():
    addrs = [_addr(socket.AF_INET, V4), _addr(socket.AF_INET6, V6)]
    assert _ready(addrs, f"{V6}/126", up=False) is False


def test_a_tentative_address_is_not_counted_as_configured():
    addrs = [_addr(socket.AF_INET6, V6)]
    assert _ready(addrs, f"{V6}/126", usable=False) is False


def test_address_enumeration_failure_reads_as_not_ready():
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    with patch("psutil.net_if_addrs", side_effect=OSError("GetAdaptersAddresses failed")):
        assert adapter.is_interface_ready(TUN, f"{V6}/126") is False


def test_unusable_address_state_unknown_does_not_block_readiness():
    """If Windows cannot report the state we do not override what we observed."""
    addrs = [_addr(socket.AF_INET6, V6)]
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    with (
        patch("psutil.net_if_addrs", return_value={TUN: addrs}),
        patch("psutil.net_if_stats", return_value={TUN: Mock(isup=True)}),
        patch("subprocess.run", side_effect=OSError("powershell missing")),
    ):
        assert adapter.is_interface_ready(TUN, f"{V6}/126") is True


def test_observed_addresses_are_reported_for_diagnostics():
    addrs = [_addr(socket.AF_INET, V4), _addr(socket.AF_INET6, V6)]
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    with patch("psutil.net_if_addrs", return_value={TUN: addrs}):
        assert adapter.get_interface_addresses(TUN) == [V4, V6]


# ---------------------------------------------------------------------------
# Bounded wait: a stuck adapter fails, it does not hang
# ---------------------------------------------------------------------------


@pytest.fixture()
def service():
    from src.services.core_engines.singbox_service import SingboxService

    svc = SingboxService.__new__(SingboxService)
    svc._proc = Mock()
    svc._proc.is_running.return_value = True
    return svc


def test_the_wait_is_bounded_and_reports_what_it_saw(service):
    adapter = Mock()
    adapter.is_interface_ready.return_value = False
    adapter.get_interface_addresses.return_value = [V4]

    started = time.monotonic()
    with (
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value=TUN),
    ):
        assert service._wait_for_tun_ready([f"{V4}/30", f"{V6}/126"], timeout=0.3, poll_interval=0.05) is False
    assert time.monotonic() - started < 3.0


def test_a_dead_core_fails_the_wait_immediately(service):
    service._proc.is_running.return_value = False
    with (
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=Mock()),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value=TUN),
    ):
        assert service._wait_for_tun_ready([f"{V4}/30"], timeout=2.0) is False


# ---------------------------------------------------------------------------
# AddressState: ConvertTo-Json emits the enum number, 4 = Preferred
# ---------------------------------------------------------------------------


def _state_rows(state, address=V6):
    return json.dumps([{"IPAddress": address, "AddressState": state}])


@pytest.mark.parametrize(
    "state, usable",
    [(4, True), ("Preferred", True), (1, False), (2, False), (3, False)],
)
def test_address_state_decides_usability(state, usable):
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    with patch("subprocess.run", return_value=Mock(returncode=0, stdout=_state_rows(state))):
        assert adapter.is_ipv6_address_usable(TUN, ipaddress_address(V6)) is usable


def test_a_scoped_row_still_matches_its_address():
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    rows = json.dumps([{"IPAddress": "fe80::1%11", "AddressState": 4}])
    with patch("subprocess.run", return_value=Mock(returncode=0, stdout=rows)):
        assert adapter.is_ipv6_address_usable(TUN, ipaddress_address("fe80::1")) is True


def test_an_address_the_os_does_not_list_is_not_judged_here():
    adapter = WindowsNetworkAdapter.__new__(WindowsNetworkAdapter)
    with patch("subprocess.run", return_value=Mock(returncode=0, stdout=_state_rows(1, "fd00::9"))):
        assert adapter.is_ipv6_address_usable(TUN, ipaddress_address(V6)) is True
