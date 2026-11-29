"""Lifecycle: partial startup failures must not look like success or leak state.

Two shapes from the audit:
- a live core whose TUN adapter never came up reported "Connected";
- a connect cancelled mid-flight was never torn down, because disconnect() had
  already seen no connection and skipped teardown.
"""

from unittest.mock import MagicMock, Mock, patch

import pytest

from src.core.connection_manager import ConnectionManager
from src.services.core_engines.singbox_service import SingboxService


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
