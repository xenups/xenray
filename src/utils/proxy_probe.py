"""End-to-end verification through the local SOCKS proxy, with the stage named.

A SOCKS CONNECT reply of 0x00 proves the proxy accepted the request and opened
the destination — nothing about DNS at the proxy, TLS, or HTTP. The 2026-11-29
outage showed a healthy-looking CONNECT on a black-holed upstream, and the
health check that followed logged ``Proxy check to <url> failed: `` with an
empty message because curl ran with ``-s`` and no ``-S``. This module exists so
a failure names the stage that broke instead of printing nothing.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, replace
from typing import Sequence
from urllib.parse import urlsplit

from src.core.logger import logger
from src.platform.factory import get_process_adapter

# RFC 1928 reply codes — what the proxy said when it refused.
SOCKS5_REPLIES = {
    0x00: "succeeded",
    0x01: "general SOCKS server failure",
    0x02: "connection not allowed by ruleset",
    0x03: "network unreachable",
    0x04: "host unreachable (proxy-side DNS failure)",
    0x05: "connection refused",
    0x06: "TTL expired",
    0x07: "command not supported",
    0x08: "address type not supported",
}

# curl exit codes worth naming: they are the difference between "no listener",
# "SOCKS said no", "TLS broke" and "timed out".
CURL_EXIT_STAGES = {
    5: "socks",
    6: "resolve",
    7: "connect",
    28: "timeout",
    35: "tls",
    52: "empty-reply",
    55: "send",
    56: "recv",
    60: "tls",
    83: "tls",
    90: "tls",
    97: "socks",
}

DEFAULT_TARGETS = (
    "https://cp.cloudflare.com/generate_204",
    "https://www.gstatic.com/generate_204",
)
ACCEPTED_STATUS = range(200, 300)


@dataclass(frozen=True)
class ProbeResult:
    """One endpoint, one attempt: where it stopped and why."""

    ok: bool
    url: str
    stage: str
    detail: str
    http_status: int = 0
    curl_exit: int = 0
    elapsed: float = 0.0

    def line(self) -> str:
        return (
            f"{self.url} stage={self.stage} http={self.http_status or '-'} "
            f"curl_exit={self.curl_exit or '-'} elapsed={self.elapsed:.2f}s — {self.detail}"
        )


def _is_proxy_alive(port: int, timeout: float) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def socks_connect(port: int, host: str = "1.1.1.1", host_port: int = 853, timeout: float = 2.0) -> ProbeResult:
    """SOCKS5 greeting + CONNECT, reported as the last stage that worked.

    ``ok`` here means "the proxy accepted CONNECT" — deliberately weaker than the
    endpoint probes, and only used to tell a dead listener from a broken tunnel.
    *host* may be a name: the proxy then resolves it (atyp 3), which is the
    difference between a proxy that cannot reach a destination and a data plane
    that accepts connections and then says nothing.
    """
    started = time.monotonic()
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    except OSError as e:
        return ProbeResult(
            False,
            f"socks://{host}:{host_port}",
            "listener",
            f"{type(e).__name__}: {e}",
            elapsed=time.monotonic() - started,
        )
    try:
        with sock:
            sock.settimeout(timeout)
            sock.sendall(b"\x05\x01\x00")
            greeting = sock.recv(2)
            if len(greeting) < 2 or greeting[0] != 0x05:
                return ProbeResult(False, f"socks://{host}:{host_port}", "socks", "malformed greeting")
            if greeting[1] != 0x00:
                return ProbeResult(
                    False, f"socks://{host}:{host_port}", "socks", f"auth method 0x{greeting[1]:02x} required"
                )
            try:
                addr = b"\x01" + socket.inet_aton(host)
            except OSError:
                name = host.encode("idna")
                addr = b"\x03" + bytes([len(name)]) + name
            sock.sendall(b"\x05\x01\x00" + addr + host_port.to_bytes(2, "big"))
            reply = sock.recv(10)
            code = reply[1] if len(reply) >= 2 else None
            detail = SOCKS5_REPLIES.get(code, f"unexpected reply 0x{code:02x}" if code is not None else "no reply")
            return ProbeResult(
                code == 0x00,
                f"socks://{host}:{host_port}",
                "socks",
                detail,
                elapsed=time.monotonic() - started,
            )
    except TimeoutError:
        # The listener accepted but the proxy never answered CONNECT: that is the
        # proxy failing to reach the destination, not a dead listener.
        return ProbeResult(
            False,
            f"socks://{host}:{host_port}",
            "socks",
            f"CONNECT not answered within {timeout:.1f}s",
            elapsed=time.monotonic() - started,
        )
    except OSError as e:
        return ProbeResult(
            False,
            f"socks://{host}:{host_port}",
            "socks",
            f"{type(e).__name__}: {e}",
            elapsed=time.monotonic() - started,
        )


def _curl(port: int, url: str, timeout: float) -> ProbeResult:
    started = time.monotonic()
    curl_path = shutil.which("curl")
    if not curl_path:
        return ProbeResult(False, url, "curl", "curl not found — cannot verify the tunnel end to end")

    write_out = "%{http_code}|%{time_connect}|%{time_appconnect}|%{errormsg}"
    cmd = [
        curl_path,
        "-x",
        f"socks5h://127.0.0.1:{port}",
        url,
        "--connect-timeout",
        f"{timeout:.1f}",
        "--max-time",
        f"{timeout:.1f}",
        "-sS",  # -S: the error text is the whole point
        "-o",
        os.devnull,
        "--write-out",
        write_out,
    ]
    try:
        run = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout + 5,
            creationflags=get_process_adapter().get_subprocess_flags(),
            startupinfo=get_process_adapter().get_startupinfo(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return ProbeResult(False, url, "curl", f"{type(e).__name__}: {e}", elapsed=time.monotonic() - started)

    elapsed = time.monotonic() - started
    fields = (run.stdout or "").strip().split("|")
    code = int(fields[0]) if fields and fields[0].isdigit() else 0
    errormsg = fields[3].strip() if len(fields) > 3 else ""
    stderr = (run.stderr or "").strip()

    if run.returncode == 0 and code:
        ok = code in ACCEPTED_STATUS
        return ProbeResult(
            ok,
            url,
            "status" if ok else "status-rejected",
            f"HTTP {code}" if ok else f"HTTP {code} is not a healthy 2xx from a 204 endpoint",
            code,
            0,
            elapsed,
        )

    stage = CURL_EXIT_STAGES.get(run.returncode, "transport")
    detail = errormsg or stderr or f"curl exited {run.returncode} with no message"
    return ProbeResult(False, url, stage, detail, code, run.returncode, elapsed)


def check_proxy(
    port: int,
    targets: Sequence[str] = DEFAULT_TARGETS,
    timeout: float = 5.0,
    deadline: float = 12.0,
) -> ProbeResult:
    """Verify the tunnel end to end, bounded by *deadline* across all endpoints.

    Endpoints are independent: one may fail while another succeeds, and success
    is a 2xx from any of them. A dead listener stops immediately — no endpoint
    can work behind it. Everything that fails is logged with its stage, status,
    curl exit code, elapsed time and message.
    """
    if port <= 0:
        return ProbeResult(False, targets[0] if targets else "", "config", "no SOCKS port")
    if not shutil.which("curl"):
        # Fail closed: without curl nothing here can be verified end to end.
        return ProbeResult(False, targets[0] if targets else "", "curl", "curl not found — cannot verify the tunnel")

    started = time.monotonic()
    socks = socks_connect(port, timeout=min(2.0, deadline))
    logger.debug(f"[ProxyProbe] SOCKS stage: {socks.line()}")
    if socks.stage == "listener":
        logger.warning(f"[ProxyProbe] SOCKS listener 127.0.0.1:{port} is not accepting: {socks.detail}")
        return socks

    failures: list[ProbeResult] = []
    for url in targets:
        remaining = deadline - (time.monotonic() - started)
        if remaining <= 0:
            break
        result = _curl(port, url, timeout=min(timeout, remaining))
        if result.ok:
            logger.info(f"[ProxyProbe] healthy through 127.0.0.1:{port}: {result.line()}")
            return result
        if result.stage == "socks":
            # curl's own wording is terse ("cannot complete SOCKS5 connection"); the
            # reply code we already decoded says what the proxy actually meant.
            result = replace(result, detail=f"{result.detail} [proxy said: {socks.detail}]")
        failures.append(result)
        logger.warning(f"[ProxyProbe] endpoint failed (socks={socks.detail}): {result.line()}")

    if not failures:
        return ProbeResult(False, targets[0] if targets else "", "timeout", "deadline exhausted before any probe")

    last = failures[-1]
    if last.stage in {"timeout", "empty-reply", "recv"}:
        # The endpoint probe already proved the proxy accepts CONNECT to an IP.
        # Asking it for the endpoint's own name separates "the proxy cannot reach
        # or resolve this destination" from "the tunnel carries CONNECT but no data".
        host = urlsplit(last.url).hostname or ""
        if host:
            named = socks_connect(port, host, 443, timeout=min(3.0, max(1.0, deadline)))
            last = replace(last, detail=f"{last.detail} [proxy CONNECT {host}:443: {named.detail}]")
    return last
