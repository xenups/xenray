"""Real curl through a deterministic fake SOCKS5 server.

No mocks: each case stands up a TCP server that speaks RFC 1928 and replies with
the exact behaviour under test, then the probe runs curl against it. This is how
"SOCKS CONNECT succeeded but nothing came back" (the 2026-11-29 failure) is kept
from regressing into a healthy verdict.
"""

from __future__ import annotations

import shutil
import socket
import socketserver
import threading
import time

import pytest

from src.utils import proxy_probe
from src.utils.proxy_probe import check_proxy, socks_connect

ALPHA = "http://alpha.test/generate_204"
BETA = "http://beta.test/generate_204"

OK_204 = b"HTTP/1.1 204 No Content\r\n\r\n"


def _http(status: int, reason: str = "X") -> bytes:
    return f"HTTP/1.1 {status} {reason}\r\nContent-Length: 0\r\n\r\n".encode()


class FakeSocks(socketserver.ThreadingTCPServer):
    """Speaks just enough SOCKS5 to reach a chosen behaviour, then acts it out."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, behaviour: str, responses: dict[str, bytes] | None = None, split: bool = False):
        self.behaviour = behaviour
        self.responses = responses or {}
        self.split = split
        super().__init__(("127.0.0.1", 0), _Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]


class _Handler(socketserver.BaseRequestHandler):
    def _recv(self, n: int) -> bytes:
        data = b""
        while len(data) < n:
            chunk = self.request.recv(n - len(data))
            if not chunk:
                raise ConnectionError("peer closed")
            data += chunk
        return data

    def handle(self) -> None:
        server: FakeSocks = self.server  # type: ignore[assignment]
        sock = self.request
        sock.settimeout(10)
        try:
            version, count = self._recv(2)
            self._recv(count)
            if server.behaviour == "auth-required":
                sock.sendall(b"\x05\x02")  # only username/password
                time.sleep(0.3)
                return
            sock.sendall(b"\x05\x00")

            _, cmd, _, atyp = self._recv(4)
            if atyp == 0x01:
                host = socket.inet_ntoa(self._recv(4))
            elif atyp == 0x03:
                host = self._recv(self._recv(1)[0]).decode()
            else:
                host = "::1"
                self._recv(16)
            self._recv(2)  # port

            if server.behaviour == "refuse":
                sock.sendall(b"\x05\x05\x00\x01" + b"\x00" * 4 + b"\x00\x00")
                return
            if server.behaviour == "dns-fail":
                sock.sendall(b"\x05\x04\x00\x01" + b"\x00" * 4 + b"\x00\x00")
                return

            if server.behaviour == "hang-connect":
                time.sleep(5.0)  # never answers CONNECT — a proxy that cannot reach it
                return

            sock.sendall(b"\x05\x00\x00\x01" + b"\x00" * 4 + b"\x00\x00")

            if server.behaviour == "silent":
                time.sleep(3.0)  # accepted, then nothing — the black-holed upstream
                return
            if server.behaviour == "close":
                return

            payload = server.responses.get(host, OK_204)
            if server.split:
                head, _, tail = payload.partition(b"\r\n\r\n")
                sock.sendall(head + b"\r\n\r\n")
                time.sleep(0.2)
                sock.sendall(tail)
            else:
                sock.sendall(payload)
            time.sleep(0.2)
        except (ConnectionError, OSError):
            return


@pytest.fixture
def socks_server():
    servers: list[FakeSocks] = []

    def start(behaviour: str = "serve", **kwargs) -> FakeSocks:
        server = FakeSocks(behaviour, **kwargs)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_a_204_through_the_proxy_is_healthy(socks_server):
    server = socks_server()
    result = check_proxy(server.port, targets=[ALPHA], timeout=5.0)
    assert result.ok
    assert (result.stage, result.http_status) == ("status", 204)


def test_a_server_error_is_not_health(socks_server):
    server = socks_server(responses={"alpha.test": _http(503, "Service Unavailable")})
    result = check_proxy(server.port, targets=[ALPHA], timeout=5.0)
    assert not result.ok
    assert result.http_status == 503
    assert result.stage == "status-rejected"


@pytest.mark.parametrize("status", [403, 404, 302, 500])
def test_only_a_2xx_counts(socks_server, status):
    server = socks_server(responses={"alpha.test": _http(status)})
    assert check_proxy(server.port, targets=[ALPHA], timeout=5.0).ok is False


def test_a_response_split_across_reads_still_counts(socks_server):
    server = socks_server(split=True)
    result = check_proxy(server.port, targets=[ALPHA], timeout=5.0)
    assert result.ok and result.http_status == 204


def test_connect_accepted_then_silence_is_not_health(socks_server):
    """The documented outage: CONNECT fine, no application data."""
    server = socks_server(behaviour="silent")
    assert socks_connect(server.port).ok is True  # the misleading half
    result = check_proxy(server.port, targets=[ALPHA], timeout=2.0)
    assert not result.ok
    assert result.stage == "timeout"
    assert result.curl_exit == 28


def test_connect_then_close_is_not_health(socks_server):
    server = socks_server(behaviour="close")
    result = check_proxy(server.port, targets=[ALPHA], timeout=3.0)
    assert not result.ok
    assert result.stage in {"empty-reply", "recv"}


def test_the_proxy_refusing_the_destination_is_reported(socks_server):
    server = socks_server(behaviour="refuse")
    result = check_proxy(server.port, targets=[ALPHA], timeout=3.0)
    assert not result.ok
    assert result.stage == "socks"
    assert "connection refused" in result.detail


def test_a_proxy_side_dns_failure_names_dns(socks_server):
    server = socks_server(behaviour="dns-fail")
    result = check_proxy(server.port, targets=[ALPHA], timeout=3.0)
    assert not result.ok
    assert "host unreachable" in result.detail


def test_auth_negotiation_failure_is_reported(socks_server):
    server = socks_server(behaviour="auth-required")
    result = check_proxy(server.port, targets=[ALPHA], timeout=3.0)
    assert not result.ok
    assert result.stage == "socks"
    assert "auth method" in result.detail


def test_no_listener_is_named_as_such():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        dead_port = probe.getsockname()[1]
    result = check_proxy(dead_port, targets=[ALPHA], timeout=1.0)
    assert not result.ok
    assert result.stage == "listener"


def test_one_broken_endpoint_does_not_convict_the_tunnel(socks_server):
    server = socks_server(
        responses={"alpha.test": _http(500), "beta.test": OK_204},
    )
    result = check_proxy(server.port, targets=[ALPHA, BETA], timeout=5.0)
    assert result.ok
    assert result.url == BETA


def test_every_endpoint_failing_is_a_failure(socks_server):
    server = socks_server(responses={"alpha.test": _http(500), "beta.test": _http(500)})
    result = check_proxy(server.port, targets=[ALPHA, BETA], timeout=5.0)
    assert not result.ok
    assert result.http_status == 500


def test_the_whole_check_stays_within_its_deadline(socks_server):
    server = socks_server(behaviour="silent")
    started = time.monotonic()
    result = check_proxy(server.port, targets=[ALPHA, BETA], timeout=5.0, deadline=3.0)
    elapsed = time.monotonic() - started
    assert not result.ok
    assert elapsed < 3.0 + 2.0  # one straight via -x, one SOCKS stage probe


def test_a_missing_curl_is_a_failure_not_a_pass(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    result = check_proxy(10805, targets=[ALPHA], timeout=1.0)
    assert not result.ok
    assert result.stage == "curl"


def test_a_reported_line_carries_no_credentials(socks_server):
    """Every logged line is built from ``ProbeResult.line()``; it must stay clean."""
    server = socks_server()
    result = proxy_probe.check_proxy(server.port, targets=[ALPHA], timeout=5.0)
    assert result.ok
    assert "@" not in result.line()
    assert "//" not in result.line().split("stage=")[0] or result.line().startswith("http://")


def test_a_hostname_goes_to_the_proxy_as_a_name(socks_server):
    """socks5h semantics: the proxy resolves it, so the probe must send atyp 3."""
    server = socks_server()
    result = socks_connect(server.port, "cp.cloudflare.com", 443, timeout=3.0)
    assert result.ok
    assert result.url == "socks://cp.cloudflare.com:443"


def test_a_proxy_that_never_answers_connect_is_reported_as_such(socks_server):
    server = socks_server(behaviour="hang-connect")
    result = check_proxy(server.port, targets=[ALPHA], timeout=1.0)
    assert not result.ok
    assert "proxy CONNECT alpha.test:443" in result.detail
    assert "timed out" in result.detail


def test_the_failure_line_separates_endpoint_from_proxy_reachability(socks_server):
    """Endpoint probe timed out; the proxy still answered CONNECT for the name."""
    server = socks_server(behaviour="silent")
    result = check_proxy(server.port, targets=[ALPHA], timeout=1.0)
    assert result.stage == "timeout"
    assert "[proxy CONNECT alpha.test:443: succeeded]" in result.detail
