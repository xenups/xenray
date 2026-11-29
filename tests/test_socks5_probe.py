"""End-to-end tests for the tunnel probe against a fake SOCKS5 server.

Regression cover for the outage that started this work: a dead XHTTP uplink
answered SOCKS5 CONNECT with success, the old probe stopped there, and the
client reported a healthy tunnel for the whole outage.
"""

import socket
import time

import pytest

from src.services.monitoring.active_connectivity_monitor import (
    PROBE_BAD_RESPONSE,
    PROBE_CONNECT_REJECTED,
    PROBE_HANDSHAKE_FAILED,
    PROBE_NO_LISTENER,
    PROBE_NO_RESPONSE,
    PROBE_OK,
    ActiveConnectivityMonitor,
)
from tests.fake_socks5 import (
    BAD_ATYP_CONNECT_REPLY,
    MALFORMED_GREETING_REPLY,
    FakeSocks5Server,
)


def _closed_port() -> int:
    """A port nothing listens on."""
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def test_connect_success_then_silence_is_a_failure():
    """The bug: CONNECT accepted, no data back — must NOT be healthy."""
    with FakeSocks5Server(status=None) as server:
        assert ActiveConnectivityMonitor()._probe_socks_tunnel(server.port) == PROBE_NO_RESPONSE


def test_valid_204_is_healthy():
    with FakeSocks5Server() as server:
        assert ActiveConnectivityMonitor()._probe_socks_tunnel(server.port) == PROBE_OK


def test_status_line_split_across_reads_is_healthy():
    with FakeSocks5Server(split_status=True) as server:
        assert ActiveConnectivityMonitor()._probe_socks_tunnel(server.port) == PROBE_OK


def test_wrong_status_is_not_healthy():
    """An intercepted/captive response is not a working tunnel."""
    with FakeSocks5Server(status=b"HTTP/1.1 403 Forbidden\r\n\r\n") as server:
        assert ActiveConnectivityMonitor()._probe_socks_tunnel(server.port) == PROBE_BAD_RESPONSE


def test_malformed_socks_greeting_reply():
    with FakeSocks5Server(greeting_reply=MALFORMED_GREETING_REPLY) as server:
        assert ActiveConnectivityMonitor()._probe_socks_tunnel(server.port) == PROBE_HANDSHAKE_FAILED


def test_unsupported_connect_address_type():
    with FakeSocks5Server(connect_reply=BAD_ATYP_CONNECT_REPLY) as server:
        assert ActiveConnectivityMonitor()._probe_socks_tunnel(server.port) == PROBE_CONNECT_REJECTED


def test_socket_closes_before_response():
    with FakeSocks5Server(close_after_connect=True) as server:
        assert ActiveConnectivityMonitor()._probe_socks_tunnel(server.port) == PROBE_NO_RESPONSE


def test_no_listener():
    assert ActiveConnectivityMonitor()._probe_socks_tunnel(_closed_port()) == PROBE_NO_LISTENER


def test_response_beyond_deadline_is_bounded():
    """Partial reads must never extend the deadline past PROBE_DEADLINE."""
    monitor = ActiveConnectivityMonitor()
    monitor.PROBE_DEADLINE = 0.5
    with FakeSocks5Server(status=b"HTTP/1.1 204 No Content\r\n\r\n", reply_delay=10.0) as server:
        started = time.monotonic()
        outcome = monitor._probe_socks_tunnel(server.port)
        elapsed = time.monotonic() - started
    assert outcome == PROBE_NO_RESPONSE
    assert elapsed < 1.5, f"probe took {elapsed:.2f}s, deadline was 0.5s"


def test_probe_uses_domain_address_type_and_real_request():
    """ATYP=0x03 keeps DNS at the remote core; the HTTP request really is sent."""
    with FakeSocks5Server() as server:
        ActiveConnectivityMonitor()._probe_socks_tunnel(server.port)

    greeting, connect, request = server.requests[0], server.requests[1], server.requests[2]
    assert greeting == b"\x05\x01\x00"
    assert connect.startswith(b"\x05\x01\x00\x03")
    assert b"cp.cloudflare.com" in connect
    assert connect.endswith(b"\x00\x50")  # port 80
    assert request.startswith(b"GET /generate_204 HTTP/1.1")
    assert b"Host: cp.cloudflare.com" in request


def test_outage_latches_active_lost_and_acknowledges_recovery():
    """Full loop: silent tunnel -> ACTIVE_LOST once -> 204 back -> RESTORED."""
    lost, restored = [], []
    monitor = ActiveConnectivityMonitor(
        socks_port_getter=lambda: 10805,
        on_connectivity_lost=lambda: lost.append(1),
        on_connectivity_restored=lambda: restored.append(1),
    )
    monitor.SAMPLE_INTERVAL = 0.01
    monitor.PROBE_DEADLINE = 0.2
    monitor._verify_connectivity = lambda port: False  # heavy confirmation fails too
    with FakeSocks5Server(status=None) as dead:
        monitor._socks_port_getter = lambda: dead.port
        monitor.start(session_id=1)
        try:
            deadline = time.time() + 5.0
            while not lost and time.time() < deadline:
                time.sleep(0.02)
        finally:
            monitor.stop()
    assert len(lost) == 1, "a black-holed tunnel must emit exactly one ACTIVE_LOST"

    with FakeSocks5Server() as healthy:
        monitor._socks_port_getter = lambda: healthy.port
        monitor.start(session_id=2)
        try:
            monitor._is_connected = False  # resume the lost state
            deadline = time.time() + 5.0
            while not restored and time.time() < deadline:
                time.sleep(0.02)
        finally:
            monitor.stop()
    assert len(restored) == 1


@pytest.mark.parametrize(
    "status, expect_heavy",
    [(None, True), (b"HTTP/1.1 204 No Content\r\n\r\n", False)],
)
def test_heavy_probe_only_runs_after_repeated_light_failures(status, expect_heavy):
    """The heavy HTTPS confirmation stays gated behind light-probe failures."""
    calls = []
    monitor = ActiveConnectivityMonitor(socks_port_getter=lambda: 10805)
    monitor.PROBE_DEADLINE = 0.3
    monitor._verify_connectivity = lambda port: calls.append(port) or False
    with FakeSocks5Server(status=status) as server:
        monitor._socks_port_getter = lambda: server.port
        monitor._check_connectivity()
        monitor._check_connectivity()
    assert bool(calls) is expect_heavy
