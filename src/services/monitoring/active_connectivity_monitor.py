"""
Active Connectivity Monitor - Real end-to-end tunnel probing with escalation.

Detects actual connectivity loss by probing the live tunnel:
- LIGHT probe (every sample): a SOCKS5 CONNECT to the local proxy port followed
  by a real plain-HTTP ``generate_204`` request carried through it. A SOCKS5
  CONNECT success alone is NOT health: an XHTTP outbound answers the CONNECT
  once its POST stream opens against the CDN edge, before the uplink carries a
  single byte, so a black-holed tunnel keeps reporting success.
- HEAVY probe (only after N suspicious samples): the same request over HTTPS
  via ``NetworkUtils.check_proxy_connectivity`` as a false-positive guard.

Health is reported as the *layer* that failed (listener, handshake, CONNECT,
data, HTTP status) rather than one opaque boolean, so a live process with a
dead upstream stays diagnosable from the log.

Resource budget (important):
- One probe per SAMPLE_INTERVAL (3s), bounded by a single monotonic deadline of
  PROBE_DEADLINE seconds; partial reads never extend it.
- All probes run on the dedicated daemon monitor thread; nothing touches the UI
  thread.
"""

import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from loguru import logger

# Probe outcomes. Each names the layer that failed, so an outage is diagnosable
# from a single log line.
PROBE_OK = "ok"
PROBE_NO_LISTENER = "socks_listener_unavailable"
PROBE_HANDSHAKE_FAILED = "socks_handshake_failed"
PROBE_CONNECT_REJECTED = "tunnel_connect_rejected"
PROBE_NO_RESPONSE = "tunnel_accepted_no_data"
PROBE_BAD_RESPONSE = "unexpected_http_response"


def _remaining(deadline: float) -> float:
    """Seconds left before ``deadline`` (monotonic); raises TimeoutError if spent."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("probe deadline exceeded")
    return left


def _recv_exact(sock: socket.socket, count: int, deadline: float) -> Optional[bytes]:
    """Read exactly ``count`` bytes or return None (closed socket / deadline)."""
    buf = b""
    while len(buf) < count:
        sock.settimeout(_remaining(deadline))
        chunk = sock.recv(count - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def _socks5_connect_ok(sock: socket.socket, deadline: float) -> bool:
    """Parse a complete SOCKS5 CONNECT reply (any ATYP) and report success."""
    head = _recv_exact(sock, 4, deadline)
    if not head or head[0] != 0x05:
        return False
    atyp = head[3]
    if atyp == 0x01:  # IPv4
        addr_len = 4
    elif atyp == 0x04:  # IPv6
        addr_len = 16
    elif atyp == 0x03:  # domain name, length-prefixed
        length = _recv_exact(sock, 1, deadline)
        if not length:
            return False
        addr_len = length[0]
    else:
        return False
    # Bound address + bound port must be consumed even for error replies.
    return _recv_exact(sock, addr_len + 2, deadline) is not None and head[1] == 0x00


def _read_http_status(sock: socket.socket, deadline: float) -> Optional[int]:
    """Read the HTTP status line incrementally; return its code or None."""
    buf = b""
    while b"\r\n" not in buf:
        sock.settimeout(_remaining(deadline))
        chunk = sock.recv(256)
        if not chunk:
            return None
        buf += chunk
        if len(buf) > 512:  # a status line is never this long
            return None
    parts = buf.split(b"\r\n", 1)[0].split(b" ")
    if len(parts) < 2 or not parts[0].startswith(b"HTTP/"):
        return None
    try:
        return int(parts[1])
    except ValueError:
        return None


class ActiveConnectivityMonitor:
    """
    Monitors connectivity using a real end-to-end probe through the tunnel.

    Detection Logic:
    1. Light probe: SOCKS5 CONNECT to the local proxy port, then a plain-HTTP
       ``generate_204`` request carried through it.
       - 204 back -> the tunnel carries data (reset stall counter, emit
         RESTORED if we were in a lost/degraded state)
       - anything else -> increment the stall counter and keep the outcome
         (``PROBE_*``) for diagnostics; escalate to the heavy probe
    2. Heavy probe (HTTPS generate_204 THROUGH the proxy): only after
       REQUIRED_SAMPLES consecutive light-probe failures, or at
       WARNING_SAMPLES / MAX_STALL_SAMPLES.
       - Yes  -> tunnel works (idle system) — reset
       - No   -> real connectivity loss — emit LOST (after confirmation)
    3. Warmup grace for slow-handshake transports (xhttp/splithttp).

    TUN interface RX/TX counters are deliberately NOT used as a health signal:
    they also count direct-rule (bypass) and unrelated traffic, so a dead proxy
    uplink can look busy. They stay in NetworkStats as telemetry only.
    """

    SAMPLE_INTERVAL = 3.0  # seconds between samples
    REQUIRED_SAMPLES = 2  # consecutive failures for fast detection (~6s)
    WARNING_SAMPLES = 4  # show warning in UI after this many (~12s)
    MAX_STALL_SAMPLES = 8  # failsafe: trigger after this many (~24s)
    # FP guard: the heavy (HTTP) probe must fail on this many CONSECUTIVE
    # samples before LOST fires. A single curl hiccup (DNS blip, endpoint
    # rate-limit, momentary CPU spike) is then absorbed instead of tearing
    # down a healthy session. With SAMPLE_INTERVAL=3s this costs ~3s extra
    # detection latency in the true-outage case — an acceptable trade.
    REQUIRED_LOST_CONFIRMATIONS = 2

    # Timeouts (short — never block the monitor thread for long)
    SOCKET_TIMEOUT = 2.0  # per socket operation (also the first-endpoint budget)
    HTTP_TIMEOUT = 5.0  # heavy probe (end-to-end)
    # Whole light probe, all endpoints included. Never extended by partial
    # reads: every recv re-derives its timeout from this one deadline.
    PROBE_DEADLINE = 2.5

    # Plain-HTTP endpoints that answer generate_204. Two of them so a single
    # endpoint's outage is not mistaken for a tunnel failure; the whole list
    # shares PROBE_DEADLINE, so a dead tunnel costs one budget, not one per
    # endpoint.
    PROBE_ENDPOINTS = [
        (b"cp.cloudflare.com", 80, b"/generate_204"),
        (b"www.gstatic.com", 80, b"/generate_204"),
    ]

    # Transports that need warmup grace period (slower initial handshake)
    SLOW_HANDSHAKE_TRANSPORTS = {"xhttp", "splithttp"}

    # Probe target rotation pool for secondary heavy probing
    PROBE_TARGETS = [
        "https://cp.cloudflare.com/generate_204",
        "https://www.gstatic.com/generate_204",
        "https://connectivitycheck.gstatic.com/generate_204",
        "http://www.gstatic.com/generate_204",
    ]

    def __init__(
        self,
        socks_port_getter: Optional[Callable[[], int]] = None,
        on_connectivity_lost: Optional[Callable[[], None]] = None,
        on_connectivity_restored: Optional[Callable[[], None]] = None,
        on_connectivity_degraded: Optional[Callable[[], None]] = None,
    ):
        """
        Initialize the monitor.

        Args:
            socks_port_getter: Callable returning the current SOCKS proxy port.
            on_connectivity_lost: Callback when connectivity is lost.
            on_connectivity_restored: Callback when connectivity is restored.
            on_connectivity_degraded: Callback when connection shows issues (soft warning).
        """
        self._socks_port_getter = socks_port_getter
        self._on_lost = on_connectivity_lost
        self._on_restored = on_connectivity_restored
        self._on_degraded = on_connectivity_degraded

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        # State
        self._stall_samples = 0
        self._is_connected = True
        self._warning_emitted = False  # Track if warning already shown
        self._lost_confirmations = 0  # consecutive heavy-probe failures toward LOST
        self._needs_warmup = False  # True for transports with slow handshake (xhttp)
        self._handshake_complete = True  # Set to False during warmup phase
        self._session_id = 0  # Current session for event validation

        # Single bounded executor for event callbacks (max 1 worker — no
        # unbounded daemon thread spawning per emitted event).
        self._callback_executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="ActiveConnectivityMonitor-Callback"
        )

    def start(self, transport_type: str = None, session_id: int = 0):
        """
        Start the monitoring thread.

        Args:
            transport_type: Optional transport type (e.g., 'xhttp', 'ws').
                           Used to apply warmup grace for slow-handshake transports.
            session_id: Connection session ID for event validation.
        """
        with self._lock:
            if self._running:
                return

            self._running = True
            self._session_id = session_id
            self._stall_samples = 0
            self._is_connected = True
            self._warning_emitted = False
            self._lost_confirmations = 0
            self._stop_event.clear()
            # Recreate the callback executor if a previous stop() shut it down
            # (supports start → stop → start on the same instance).
            if self._callback_executor._shutdown:
                self._callback_executor = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="ActiveConnectivityMonitor-Callback"
                )

            # Apply warmup grace for slow-handshake transports (xhttp)
            self._needs_warmup = transport_type in self.SLOW_HANDSHAKE_TRANSPORTS if transport_type else False
            self._handshake_complete = not self._needs_warmup

            self._thread = threading.Thread(target=self._monitor_loop, daemon=True, name="ActiveConnectivityMonitor")
            self._thread.start()

            warmup_info = f", warmup={transport_type}" if self._needs_warmup else ""
            logger.info(
                f"[ActiveConnectivityMonitor] Started session {session_id} "
                f"(fast={self.REQUIRED_SAMPLES}, failsafe={self.MAX_STALL_SAMPLES}{warmup_info})"
            )

    def stop(self):
        """Stop the monitoring thread immediately. Prevents any further event emissions."""
        with self._lock:
            if not self._running:
                return

            self._running = False
            self._session_id = 0  # Invalidate session to prevent late events
            self._stop_event.set()

            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=2.0)

            self._thread = None
            self._callback_executor.shutdown(wait=False)
            logger.info("[ActiveConnectivityMonitor] Stopped")

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def _monitor_loop(self):
        """Main monitoring loop."""
        try:
            while not self._stop_event.is_set():
                self._check_connectivity()
                self._stop_event.wait(self.SAMPLE_INTERVAL)
        except Exception as e:
            logger.error(f"[ActiveConnectivityMonitor] Error in monitor loop: {e}")

    def _check_connectivity(self):
        """Sample the tunnel with one real end-to-end probe.

        The probe outcome names the layer that failed (see ``PROBE_*``), so a
        dead upstream behind a live core is visible in the log instead of
        looking healthy.
        """
        port = self._socks_port_getter() if self._socks_port_getter else 10805

        outcome = self._probe_socks_socket(port)
        if outcome == PROBE_OK:
            self._on_healthy()
            return

        # Probe failed -> suspicious / stalled
        self._stall_samples += 1
        logger.debug(
            f"[ActiveConnectivityMonitor] Probe failed: {outcome} " f"({self._stall_samples}/{self.REQUIRED_SAMPLES})"
        )

        # Soft warning: show UI feedback after WARNING_SAMPLES
        if self._stall_samples == self.WARNING_SAMPLES and not self._warning_emitted:
            if self._verify_connectivity(port):
                # Heavy probe succeeded - system is just idle, not offline
                logger.debug("[ActiveConnectivityMonitor] Stall but HTTP probe OK - system is idle")
                self._stall_samples = 0
            else:
                # Heavy probe failed - connection is degraded
                self._warning_emitted = True
                logger.info(f"[ActiveConnectivityMonitor] Connection degraded - probe failed ({outcome})")
                self._emit_degraded()

        # HYBRID ESCALATION with FP confirmation guard:
        if self._stall_samples >= self.REQUIRED_SAMPLES:
            if not self._verify_connectivity(port):
                self._lost_confirmations += 1
                logger.debug(
                    f"[ActiveConnectivityMonitor] Heavy probe failed "
                    f"({self._lost_confirmations}/{self.REQUIRED_LOST_CONFIRMATIONS})"
                )
            else:
                # Heavy probe OK - connection is fine (idle), reset everything
                logger.info("[ActiveConnectivityMonitor] HTTP probe OK - connection is fine, resetting")
                self._stall_samples = 0
                self._warning_emitted = False
                self._lost_confirmations = 0

        confirmed = self._lost_confirmations >= self.REQUIRED_LOST_CONFIRMATIONS or (
            self._stall_samples >= self.MAX_STALL_SAMPLES and not self._verify_connectivity(port)
        )

        if confirmed and self._is_connected:
            self._is_connected = False
            self._lost_confirmations = 0
            reason = (
                f"{outcome}; confirmed by {self.REQUIRED_LOST_CONFIRMATIONS} consecutive "
                f"heavy-probe failures (after {self._stall_samples} stalled samples)"
            )
            logger.warning(f"[ActiveConnectivityMonitor] Connectivity LOST ({reason})")
            self._emit_lost()

    def _on_healthy(self):
        """Reset stall state and emit RESTORED if we were in LOST/degraded."""
        was_warning_shown = self._warning_emitted
        was_lost = not self._is_connected

        if self._stall_samples > 0:
            logger.debug("[ActiveConnectivityMonitor] Tunnel probe OK, resetting stall counter")

        self._stall_samples = 0
        self._warning_emitted = False
        self._lost_confirmations = 0

        if was_lost:
            self._is_connected = True
            logger.info("[ActiveConnectivityMonitor] Connectivity RESTORED (was lost)")
            self._emit_restored()
        elif was_warning_shown:
            # Traffic resumed after degraded warning - clear the warning
            logger.info("[ActiveConnectivityMonitor] Connectivity RESTORED (clearing warning)")
            self._emit_restored()

    # ------------------------------------------------------------------
    # Probes
    # ------------------------------------------------------------------

    def _probe_socks_socket(self, port: int) -> str:
        """Backward-compatibility alias; returns a ``PROBE_*`` outcome."""
        return self._probe_socks_tunnel(port)

    def _probe_socks_tunnel(self, port: int) -> str:
        """Prove the tunnel carries data, not merely that CONNECT was accepted.

        A SOCKS5 CONNECT success is not health for XHTTP: the outbound answers
        once its POST stream opens against the CDN edge, before the uplink
        carries a byte. So a real HTTP request goes through the established
        tunnel, and only a ``generate_204`` status back counts as healthy. All
        endpoints share one monotonic deadline, so a black-holed tunnel costs a
        single bounded wait.
        """
        deadline = time.monotonic() + self.PROBE_DEADLINE
        outcome = PROBE_NO_LISTENER
        for host, host_port, path in self.PROBE_ENDPOINTS:
            result = self._probe_endpoint(port, host, host_port, path, deadline)
            if result == PROBE_OK:
                return PROBE_OK
            if outcome == PROBE_NO_LISTENER:
                outcome = result  # first meaningful reason wins over the rest
            if time.monotonic() >= deadline:
                break
        return outcome

    def _probe_endpoint(self, port: int, host: bytes, host_port: int, path: bytes, deadline: float) -> str:
        """Run one probe against ``host`` through the local SOCKS port."""
        try:
            sock = socket.create_connection(("127.0.0.1", port), timeout=min(self.SOCKET_TIMEOUT, _remaining(deadline)))
        except OSError:
            return PROBE_NO_LISTENER

        try:
            # 1. SOCKS5 greeting: NO_AUTH (0x00)
            sock.sendall(b"\x05\x01\x00")
            greeting = _recv_exact(sock, 2, deadline)
            if not greeting or greeting[0] != 0x05 or greeting[1] != 0x00:
                return PROBE_HANDSHAKE_FAILED

            # 2. CONNECT with ATYP=0x03 (domain) so the remote core resolves it:
            #    the client never leaks a DNS query on the physical NIC.
            sock.sendall(b"\x05\x01\x00\x03" + bytes([len(host)]) + host + host_port.to_bytes(2, "big"))
            if not _socks5_connect_ok(sock, deadline):
                return PROBE_CONNECT_REJECTED

            # 3. Real request through the tunnel: only a status line back proves
            #    the uplink carries data.
            sock.sendall(b"GET " + path + b" HTTP/1.1\r\nHost: " + host + b"\r\nConnection: close\r\n\r\n")
            status = _read_http_status(sock, deadline)
            if status is None:
                return PROBE_NO_RESPONSE
            return PROBE_OK if status == 204 else PROBE_BAD_RESPONSE
        except OSError:
            return PROBE_NO_RESPONSE
        finally:
            sock.close()

    def _verify_connectivity(self, port: int) -> bool:
        """
        Heavy probe: HTTP generate_204 THROUGH SOCKS proxy with target rotation & jitter.

        Proves end-to-end routing (the tunnel actually forwards traffic).
        """
        try:
            import random

            from src.utils.network_utils import NetworkUtils

            target_url = random.choice(self.PROBE_TARGETS)
            jitter_timeout = self.HTTP_TIMEOUT * random.uniform(0.8, 1.2)

            result = NetworkUtils.check_proxy_connectivity(
                port=port,
                target_url=target_url,
                timeout=max(jitter_timeout, 2.0),
                retries=1,
            )

            if result:
                logger.debug(f"[ActiveConnectivityMonitor] HTTP probe OK via {target_url}")
            else:
                logger.debug(f"[ActiveConnectivityMonitor] HTTP probe failed via {target_url}")

            return result

        except Exception as e:
            logger.debug(f"[ActiveConnectivityMonitor] Probe error: {e}")

        return False

    # ------------------------------------------------------------------
    # Emitters (thread-safe, session-guarded)
    # ------------------------------------------------------------------

    def _emit_lost(self):
        """Emit connectivity lost event (only if still running)."""
        with self._lock:
            if not self._running:
                logger.debug("[ActiveConnectivityMonitor] Suppressed lost event (stopped)")
                return
        if self._on_lost:
            try:
                self._callback_executor.submit(self._on_lost)
            except RuntimeError:
                logger.debug("[ActiveConnectivityMonitor] Dropped lost event (callback executor shut down)")

    def _emit_restored(self):
        """Emit connectivity restored event (only if still running)."""
        with self._lock:
            if not self._running:
                logger.debug("[ActiveConnectivityMonitor] Suppressed restored event (stopped)")
                return
        if self._on_restored:
            try:
                self._callback_executor.submit(self._on_restored)
            except RuntimeError:
                logger.debug("[ActiveConnectivityMonitor] Dropped restored event (callback executor shut down)")

    def _emit_degraded(self):
        """Emit connectivity degraded (soft warning) event (only if still running)."""
        with self._lock:
            if not self._running:
                logger.debug("[ActiveConnectivityMonitor] Suppressed degraded event (stopped)")
                return
        if self._on_degraded:
            try:
                self._callback_executor.submit(self._on_degraded)
            except RuntimeError:
                logger.debug("[ActiveConnectivityMonitor] Dropped degraded event (callback executor shut down)")
