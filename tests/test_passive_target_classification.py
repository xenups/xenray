"""Passive log monitor: dial-target classification.

The old rule skipped every RFC1918/loopback target, which silently swallowed
the two failure shapes of a dead tunnel: sing-box DNS failing against our own
SOCKS port (127.0.0.1:10805) and Xray's ECH lookups failing against a
private-range resolver (10.10.10.10).
"""

import time
from unittest.mock import Mock

from src.services.monitoring.passive_log_monitor import PassiveLogMonitor

SOCKS_PORT = 10805
HTTP_PORT = 10809


def _wait_for(condition, timeout: float = 2.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


def _monitor(ports=(SOCKS_PORT, HTTP_PORT)):
    monitor = PassiveLogMonitor(log_files=[], local_ports_getter=lambda: set(ports))
    callback = Mock()
    monitor._on_failure = callback
    monitor.start()
    return monitor, callback


def test_failure_to_own_socks_port_alerts():
    """sing-box DNS through the proxy dying means the tunnel, not the LAN."""
    monitor, callback = _monitor()
    try:
        monitor._process_line(
            "+0330 2026-11-29 19:42:47 ERROR [1 20.5s] dns: exchange failed for "
            "accounts.google.com. IN A: dial tcp 127.0.0.1:10805: i/o timeout",
            source="singbox",
        )
        assert _wait_for(lambda: callback.call_count >= 1), "engine port failure must alert"
    finally:
        monitor.stop()


def test_failure_to_own_http_port_alerts():
    monitor, callback = _monitor()
    try:
        monitor._process_line(
            "2026/11/29 19:40:00 [Warning] dial tcp 127.0.0.1:10809: connect: connection refused",
            source="xray",
        )
        assert _wait_for(lambda: callback.call_count >= 1)
    finally:
        monitor.stop()


def test_private_range_resolver_failure_is_reported_not_silently_skipped():
    """10.10.10.10 is a resolver, not a LAN device: warn, but do not reconnect
    (a permanently filtered resolver must not cause an endless reconnect loop)."""
    monitor, callback = _monitor()
    try:
        monitor._process_line(
            "2026/11/29 19:34:21 [Error] transport/internet/tls: Failed to query ECH DNS "
            "record for domain: crypto.cloudflare.com at server: udp://10.10.10.10 > "
            "read udp [::]:64804: i/o timeout",
            source="xray",
        )
        time.sleep(0.2)
        callback.assert_not_called()
        assert monitor._last_dns_path_warn > 0.0, "resolver failure must leave a trace"
    finally:
        monitor.stop()


def test_other_lan_service_failure_still_skipped():
    monitor, callback = _monitor()
    try:
        monitor._process_line(
            "2026/05/26 13:05:25 ERROR connection: dial tcp 192.168.70.5:8080: i/o timeout",
            source="singbox",
        )
        time.sleep(0.2)
        callback.assert_not_called()
    finally:
        monitor.stop()


def test_public_upstream_failure_alerts():
    monitor, callback = _monitor()
    try:
        monitor._process_line(
            "2026/11/29 19:38:49 ERROR [1 18.2s] connection: open connection to "
            "149.154.167.220:443 using outbound/proxy[proxy]: dial tcp "
            "149.154.167.220:443: i/o timeout",
            source="singbox",
        )
        assert _wait_for(lambda: callback.call_count >= 1)
    finally:
        monitor.stop()


def test_direct_outbound_failure_never_alerts():
    """A direct-rule failure never entered the tunnel: not our outage."""
    monitor, callback = _monitor()
    try:
        monitor._process_line(
            "2026/11/29 17:04:01 ERROR connection: open connection to 149.154.166.110:443 "
            "using outbound/direct[direct]: dial tcp 149.154.166.110:443: i/o timeout",
            source="singbox",
        )
        time.sleep(0.2)
        callback.assert_not_called()
    finally:
        monitor.stop()


def test_line_without_a_target_is_treated_as_a_real_failure():
    """No target to judge: better one reconnect than a silent dead tunnel."""
    monitor, callback = _monitor()
    try:
        monitor._process_line("2026/11/29 19:40:00 [Warning] read timeout", source="xray")
        assert _wait_for(lambda: callback.call_count >= 1)
    finally:
        monitor.stop()


def test_unwired_monitor_keeps_legacy_loopback_skip():
    """Back-compat: without a port provider, loopback stays internal."""
    monitor = PassiveLogMonitor(log_files=[])
    callback = Mock()
    monitor._on_failure = callback
    monitor.start()
    try:
        monitor._process_line("dial tcp 127.0.0.1:10805: i/o timeout", source="singbox")
        time.sleep(0.2)
        callback.assert_not_called()
    finally:
        monitor.stop()


def test_classification_of_each_shape():
    monitor = PassiveLogMonitor(local_ports_getter=lambda: {SOCKS_PORT})
    assert monitor._classify_target("dial tcp 127.0.0.1:10805: i/o timeout") == PassiveLogMonitor.TARGET_ENGINE
    assert (
        monitor._classify_target("dns: exchange failed for x. IN A: context deadline exceeded")
        == PassiveLogMonitor.TARGET_RESOLVER
    )
    assert (
        monitor._classify_target("dial tcp 10.0.0.5:80: connect: connection refused")
        == PassiveLogMonitor.TARGET_PRIVATE
    )
    assert monitor._classify_target("dial tcp 1.1.1.1:443: i/o timeout") == PassiveLogMonitor.TARGET_PUBLIC
