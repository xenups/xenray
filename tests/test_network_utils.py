"""Tests for NetworkUtils — connectivity checks (F8 fail-closed, F9 per-socket timeout)."""

from __future__ import annotations

from unittest.mock import patch

from src.utils.network_utils import NetworkUtils
from src.utils.proxy_probe import DEFAULT_TARGETS, ProbeResult


class TestCheckProxyConnectivity:
    """F8: the boolean is a thin report over the staged probe, and it fails closed."""

    def test_curl_missing_returns_false(self):
        with patch("src.utils.proxy_probe.shutil.which", return_value=None):
            assert NetworkUtils.check_proxy_connectivity(port=10805) is False

    def test_a_healthy_probe_reports_true(self):
        healthy = ProbeResult(True, "https://cp.cloudflare.com/generate_204", "status", "HTTP 204", 204)
        with patch("src.utils.network_utils.check_proxy", return_value=healthy):
            assert NetworkUtils.check_proxy_connectivity(port=10805) is True

    def test_a_failed_probe_reports_false(self):
        failed = ProbeResult(False, "https://cp.cloudflare.com/generate_204", "timeout", "timed out", 0, 28, 2.5)
        with patch("src.utils.network_utils.check_proxy", return_value=failed):
            assert NetworkUtils.check_proxy_connectivity(port=10805) is False

    def test_every_endpoint_is_offered_by_default(self):
        healthy = ProbeResult(True, DEFAULT_TARGETS[0], "status", "HTTP 204", 204)
        with patch("src.utils.network_utils.check_proxy", return_value=healthy) as probe:
            NetworkUtils.check_proxy_connectivity(port=10805)
            assert probe.call_args.args[1] == list(DEFAULT_TARGETS)

    def test_one_endpoint_on_request_means_only_that_endpoint(self):
        healthy = ProbeResult(True, "https://x.test/generate_204", "status", "HTTP 204", 204)
        with patch("src.utils.network_utils.check_proxy", return_value=healthy) as probe:
            NetworkUtils.check_proxy_connectivity(port=10805, target_url="https://x.test/generate_204", retries=1)
            assert probe.call_args.args[1] == ["https://x.test/generate_204"]


class TestCheckInternetConnection:
    """F9: timeout must be set per-socket, never via process-global default."""

    def test_success_uses_per_socket_settimeout(self):
        calls = {"settimeout": None, "connect": None}

        class FakeSocket:
            def __init__(self, *args, **kwargs):
                self._closed = False

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self._closed = True
                return False

            def settimeout(self, timeout):
                calls["settimeout"] = timeout

            def connect(self, addr):
                calls["connect"] = addr

        with patch("src.utils.network_utils.socket.socket", FakeSocket):
            with patch("src.utils.network_utils.socket.setdefaulttimeout") as mock_default:
                assert NetworkUtils.check_internet_connection(host="8.8.8.8", port=53, timeout=3, retries=1) is True
                mock_default.assert_not_called()

        assert calls["settimeout"] == 3
        assert calls["connect"] == ("8.8.8.8", 53)

    def test_failure_returns_false(self):
        with patch("src.utils.network_utils.socket.socket") as mock_socket:
            mock_socket.return_value.__enter__.return_value.connect.side_effect = OSError("timeout")
            assert NetworkUtils.check_internet_connection(retries=1) is False

    def test_never_sets_process_global_default(self):
        """The process-global socket default timeout must NEVER be touched."""
        with patch("src.utils.network_utils.socket.socket") as mock_socket:
            mock_socket.return_value.__enter__.return_value.connect.side_effect = OSError("timeout")
            with patch("src.utils.network_utils.socket.setdefaulttimeout") as mock_default:
                NetworkUtils.check_internet_connection(host="8.8.8.8", port=53, timeout=3, retries=2)
                mock_default.assert_not_called()


class TestDetectOptimalMtu:
    def test_quic_safe_returns_1420(self):
        assert NetworkUtils.detect_optimal_mtu(mtu_mode="quic_safe") == 1420

    def test_auto_mtu_delegates_to_network_adapter(self):
        mock_adapter = patch("src.utils.network_utils.get_network_adapter").start()
        try:
            # Allow MTU <= 1400 (payload <= 1372)
            mock_adapter.return_value.ping_mtu.side_effect = lambda host, payload, timeout: payload <= (1400 - 28)

            mtu = NetworkUtils.detect_optimal_mtu(min_mtu=1280, max_mtu=1480, mtu_mode="auto")
            assert mtu == 1400
            assert mock_adapter.return_value.ping_mtu.call_count > 0
        finally:
            patch.stopall()
