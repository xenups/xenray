"""Lifecycle: partial startup failures must not look like success or leak state.

Two shapes from the audit:
- a live core whose TUN adapter never came up reported "Connected";
- a connect cancelled mid-flight was never torn down, because disconnect() had
  already seen no connection and skipped teardown.
"""

from unittest.mock import MagicMock, Mock, patch

import pytest

from src.core.connection_manager import ConnectionManager
from src.core.constants import TUN_GATEWAY_IPV4
from src.core.tun_network_plan import plan_tun_networks as _plan
from src.services.core_engines.singbox_service import SingboxService

TUN_GATEWAY_IPV6 = _plan([], capture_ipv6=True).ipv6


@pytest.fixture
def service():
    with patch("src.utils.process_utils.ProcessUtils.is_running", return_value=True):
        svc = SingboxService()
    svc._proc = MagicMock()
    svc._proc.is_running.return_value = True
    svc._proc.pid = 4321
    return svc


def test_startup_aborts_when_the_tun_adapter_never_appears(service):
    """Live process, no adapter: nothing is captured, so it is not a connection."""
    with (
        patch("src.platform.factory._is_windows", return_value=True),
        patch(
            "src.platform.windows.network.WindowsNetworkAdapter.get_primary_interface",
            return_value=("Wi-Fi", "192.168.1.10", "192.168.1.0/24", "192.168.1.1"),
        ),
        patch("src.platform.windows.settings._suppress_smhr"),
        patch.object(service, "_wait_for_xray_ready", return_value=True),
        patch.object(service, "_write_config_and_start", return_value=True),
        patch.object(service, "_wait_for_tun_ready", return_value=False),
        patch.object(service._route_manager, "setup_routes"),
        patch.object(service._route_manager, "cleanup_routes") as cleanup,
    ):
        assert service.start(xray_socks_port=10805) is None
    cleanup.assert_called_once()
    service._proc.write_pid_file.assert_not_called()
    # The core was spawned before the adapter could be verified: it must die.
    # SingboxProcessManager.stop() is what kills it, clears PID state, removes
    # the PID file and closes the log.
    service._proc.stop.assert_called_once()


def test_startup_succeeds_when_the_tun_adapter_is_ready(service):
    with (
        patch("src.platform.factory._is_windows", return_value=True),
        patch(
            "src.platform.windows.network.WindowsNetworkAdapter.get_primary_interface",
            return_value=("Wi-Fi", "192.168.1.10", "192.168.1.0/24", "192.168.1.1"),
        ),
        patch("src.platform.windows.settings._suppress_smhr"),
        patch.object(service, "_wait_for_xray_ready", return_value=True),
        patch.object(service, "_write_config_and_start", return_value=True),
        patch.object(service, "_wait_for_tun_ready", return_value=True),
        patch.object(service._route_manager, "setup_routes"),
        patch.object(service._route_manager, "cleanup_routes"),
    ):
        assert service.start(xray_socks_port=10805) == 4321
    service._proc.stop.assert_not_called()


def _manager() -> ConnectionManager:
    with (
        patch("src.utils.process_utils.ProcessUtils.is_running", return_value=False),
        patch("src.utils.process_utils.ProcessUtils.cleanup_orphaned_core"),
    ):
        return ConnectionManager(Mock())


def test_cancelled_connect_tears_down_what_it_started():
    """disconnect() ran while it was still connecting: unwind here instead."""
    manager = _manager()
    info = {"engine": "singbox", "pid": 42}
    manager._orchestrator = Mock()

    def establish(*_args, **_kwargs):
        manager._session_id += 1  # the racing disconnect()/connect() bumped it
        return True, info

    manager._orchestrator.establish_connection.side_effect = establish

    assert manager.connect("config.json", "vpn") is False
    manager._orchestrator.teardown_connection.assert_called_once_with(info)
    assert manager._current_connection is None


def test_failed_connect_does_not_tear_down_twice():
    manager = _manager()
    manager._orchestrator = Mock()
    manager._orchestrator.establish_connection.return_value = (False, None)

    assert manager.connect("config.json", "vpn") is False
    manager._orchestrator.teardown_connection.assert_not_called()


# ---------------------------------------------------------------------------
# IPv6 readiness
# ---------------------------------------------------------------------------


V4 = TUN_GATEWAY_IPV4.split("/")[0]
V6 = TUN_GATEWAY_IPV6.split("/")[0]


def _adapter_ready_for(*ready_ips):
    adapter = MagicMock()
    adapter.is_interface_ready.side_effect = lambda _name, ip: ip in ready_ips
    return adapter


def _tun_config(*addresses):
    return {
        "inbounds": [{"type": "tun", "tag": "tun-in", "address": list(addresses)}],
        "outbounds": [],
        "route": {},
    }


@pytest.mark.parametrize(
    "addresses, ready, expected",
    [
        ([TUN_GATEWAY_IPV4], [V4], True),  # IPv4-only host keeps working
        ([TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6], [V4], False),  # IPv6 missing
        ([TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6], [V4, V6], True),  # both families
        ([TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6], [V6], False),  # IPv4 missing
    ],
)
def test_tun_readiness_covers_every_configured_address(service, addresses, ready, expected):
    adapter = _adapter_ready_for(*ready)
    with (
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value="SINGTUN"),
    ):
        assert (
            service._wait_for_tun_ready([a.split("/")[0] for a in addresses], timeout=0.2, poll_interval=0.02)
            is expected
        )


def test_tun_readiness_defaults_to_ipv4_when_no_config_is_given(service):
    adapter = _adapter_ready_for(V4)
    assert V4 == TUN_GATEWAY_IPV4.split("/")[0], "the default must be the configured TUN gateway"
    with (
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value="SINGTUN"),
    ):
        assert service._wait_for_tun_ready(timeout=0.2, poll_interval=0.02) is True


def test_startup_fails_and_kills_the_core_when_ipv6_never_appears(service):
    """The config asked for IPv6; an IPv4-only adapter is not a ready tunnel."""
    adapter = _adapter_ready_for(V4)
    adapter.get_primary_interface.return_value = ("Wi-Fi", "192.168.1.10", "192.168.1.0/24", "192.168.1.1")
    adapter.get_system_dns_servers.return_value = ["1.1.1.1"]
    service._config_builder = MagicMock()
    service._config_builder.build.return_value = _tun_config(TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6)

    with (
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value="SINGTUN"),
        patch("src.platform.windows.settings._suppress_smhr"),
        patch.object(service, "_pre_launch_cleanup"),
        patch.object(service, "_wait_for_xray_ready", return_value=True),
        patch.object(service, "_write_config_and_start", return_value=True),
        patch.object(service._route_manager, "setup_routes"),
        patch.object(service._route_manager, "cleanup_routes") as cleanup,
    ):
        assert service.start(xray_socks_port=10805) is None
    cleanup.assert_called_once()
    service._proc.stop.assert_called_once()


def test_startup_succeeds_when_both_families_are_present(service):
    adapter = _adapter_ready_for(V4, V6)
    adapter.get_primary_interface.return_value = ("Wi-Fi", "192.168.1.10", "192.168.1.0/24", "192.168.1.1")
    adapter.get_system_dns_servers.return_value = ["1.1.1.1"]
    service._config_builder = MagicMock()
    service._config_builder.build.return_value = _tun_config(TUN_GATEWAY_IPV4, TUN_GATEWAY_IPV6)

    with (
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.utils.platform_utils.PlatformUtils.get_tun_interface_name", return_value="SINGTUN"),
        patch("src.platform.windows.settings._suppress_smhr"),
        patch.object(service, "_pre_launch_cleanup"),
        patch.object(service, "_wait_for_xray_ready", return_value=True),
        patch.object(service, "_write_config_and_start", return_value=True),
        patch.object(service._route_manager, "setup_routes"),
        patch.object(service._route_manager, "cleanup_routes"),
    ):
        assert service.start(xray_socks_port=10805) == 4321
    service._proc.stop.assert_not_called()


def test_each_connect_reallocates_from_current_host_state(service):
    """A connect after a network change must not reuse the previous TUN networks.

    The allocation is recomputed per connect (no module cache), so the plan can
    follow a host that gained or lost IPv6, or whose LAN moved into a candidate.
    """
    from src.core.config_builders.singbox_config_builder import SingboxConfigBuilder
    from src.core.tun_network_plan import TunNetworkPlan

    plans = iter(
        [
            TunNetworkPlan(ipv4="172.18.0.1/30"),
            TunNetworkPlan(ipv4="172.19.0.1/30", ipv6="fc00::172:19:0:1/126"),
        ]
    )
    service._config_builder = SingboxConfigBuilder()
    captured = []

    def _capture(config):
        captured.append([inbound["address"] for inbound in config["inbounds"] if inbound.get("type") == "tun"][0])
        return True

    adapter = MagicMock()
    adapter.is_interface_ready.return_value = True
    adapter.get_primary_interface.return_value = ("Wi-Fi", "192.168.1.10", "192.168.1.0/24", "192.168.1.1")
    adapter.get_system_dns_servers.return_value = ["1.1.1.1"]

    with (
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.services.core_engines.singbox_service.detect_plan_from_host", side_effect=lambda **_: next(plans)),
        patch("src.platform.windows.settings._suppress_smhr"),
        patch.object(service, "_pre_launch_cleanup"),
        patch.object(service, "_wait_for_xray_ready", return_value=True),
        patch.object(service, "_write_config_and_start", side_effect=_capture),
        patch.object(service._route_manager, "setup_routes"),
        patch.object(service._route_manager, "cleanup_routes"),
        patch.object(service._proc, "is_running", return_value=True),
    ):
        service.start(xray_socks_port=10805)
        service.start(xray_socks_port=10805)

    assert captured[0] == ["172.18.0.1/30"]
    assert captured[1] == ["172.19.0.1/30", "fc00::172:19:0:1/126"]
