"""XrayService - facade/orchestrator for the Xray core.

SRP decomposition:
    * OS process lifecycle        → :class:`XrayProcessManager`
    * Windows TUN DNS / NRPT / SMHR → :class:`TunDnsService`
    * log observation             → :class:`XrayLogWatcher`
    * SNI-spoof helper            → SniSpoofService (shared)

This class stays a thin facade composing them. No PowerShell/netsh/subprocess
network commands live here anymore. Public signatures are stable.
"""

from __future__ import annotations

import atexit
import json
import os
import signal
import socket
import subprocess
import threading
import time
from typing import Optional

from src.core.constants import XRAY_EXECUTABLE, XRAY_LOCATION_ASSET, XRAY_LOG_FILE
from src.core.event_bus import EVENT_CORE_PROCESS_STOPPED, event_bus
from src.core.logger import logger
from src.services.connection.tun_dns_service import TunDnsService
from src.services.core_engines.xray_process_manager import XrayProcessManager
from src.utils.connection_trace import Trace

# Constants
PROCESS_START_DELAY = 0.2  # seconds - delay to ensure previous instance is terminated


class XrayService:
    """Facade orchestrating the Xray core: process + Windows network + SNI helper."""

    def __init__(self):
        """Initialize Xray service."""
        self._process_mgr = XrayProcessManager()
        self._dns_mgr = TunDnsService()
        self._cleanup_lock = threading.Lock()
        self._sni_spoof_service = None  # SniSpoofService, started alongside Xray when enabled
        self._process_mgr.adopt_pid_file()

        # Guarantee teardown even on unclean exit (SIGKILL bypasses this, but
        # SIGTERM, interpreter shutdown, and atexit are all covered).
        atexit.register(self._guaranteed_cleanup)
        try:
            signal.signal(signal.SIGTERM, self._signal_handler)
        except (OSError, ValueError):
            pass

        if hasattr(signal, "SIGBREAK"):
            try:
                signal.signal(signal.SIGBREAK, self._signal_handler)  # type: ignore[attr-defined]
            except (OSError, ValueError, AttributeError):
                pass

    # ------------------------------------------------------------------
    # Signal / atexit handlers
    # ------------------------------------------------------------------

    def _signal_handler(self, signum, frame):
        """Handle OS termination signals by performing a clean stop."""
        logger.info(f"[XrayService] Received signal {signum}, performing cleanup...")
        self._guaranteed_cleanup()

    def _guaranteed_cleanup(self):
        """Idempotent teardown — safe to call multiple times (guarded by lock).

        Single source of truth for process + PID-file + SNI-helper + Windows
        network teardown.
        """
        with self._cleanup_lock:
            try:
                self._stop_sni_spoof_helper()
            except Exception as e:
                logger.warning(f"[XrayService] SNI helper cleanup error in guaranteed teardown: {e}")
            self._process_mgr.kill_and_cleanup()
            try:
                self._dns_mgr.cleanup()
            except Exception as e:
                logger.warning(f"[XrayService] DNS cleanup error in guaranteed teardown: {e}")

    # ------------------------------------------------------------------
    # Delegated Windows-network helpers (backward-compat thin proxies)
    # ------------------------------------------------------------------
    # Kept so existing callers/tests that reach into these names still work;
    # the real logic lives in TunDnsService.

    def _remove_nrpt_rules(self):
        self._dns_mgr._remove_nrpt_rules()

    def _cleanup_tun_dns(self):
        self._dns_mgr._cleanup_tun_dns()

    @staticmethod
    def _read_smhr_state() -> Optional[bool]:
        return TunDnsService.read_smhr_state()

    @staticmethod
    def _set_smhr_state(enabled: bool):
        TunDnsService.set_smhr_state(enabled)

    def _suppress_smhr(self):
        self._dns_mgr._suppress_smhr()

    def _restore_smhr(self):
        self._dns_mgr._restore_smhr()

    def _configure_windows_tun_dns(self, config_file_path: str):
        self._dns_mgr.setup_tun_dns(config_file_path)

    # ------------------------------------------------------------------
    # Instance management
    # ------------------------------------------------------------------

    def _check_and_restore_pid(self):
        self._process_mgr.adopt_pid_file()

    def _cleanup_previous_instance(self):
        """Kill any previous instance and clean Windows network state."""
        self._process_mgr.cleanup_previous_instance()

        # Always remove NRPT rules, clear TUN DNS, and restore SMHR from any
        # previous crashed session before starting a new one.
        try:
            self._dns_mgr.cleanup()
        except Exception as e:
            logger.warning(f"[XrayService] pre-start network cleanup failed: {e}")

    def _start_sni_spoof_helper(self):
        """Start the SNI-spoof helper service when enabled (fail-soft).

        Uses the shared SniSpoofService instance so a UI toggle and a connection
        drive the SAME listener (the lifecycle bridge owns the toggle side).
        """
        try:
            from src.repositories.settings_repository import SettingsRepository
            from src.services.sni_spoof.sni_spoof_service import get_sni_spoof_service

            repo = SettingsRepository()
            if not repo.get_sni_spoof_enabled():
                return
            service = get_sni_spoof_service(settings_repo=repo)
            self._sni_spoof_service = service
            if not service.running:
                service.start()
        except Exception as e:
            logger.warning(f"[XrayService] SNI spoof helper start failed (fail-soft): {e}")

    def _stop_sni_spoof_helper(self):
        """Stop the SNI-spoof helper service (called on Xray teardown)."""
        try:
            from src.services.sni_spoof.sni_spoof_service import get_sni_spoof_service

            service = self._sni_spoof_service or get_sni_spoof_service()
            self._sni_spoof_service = service
            service.stop()
        except Exception as e:
            logger.warning(f"[XrayService] SNI spoof helper stop error: {e}")

    @staticmethod
    def _extract_socks_port(config_file_path: str) -> Optional[int]:
        try:
            with open(config_file_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            for inbound in cfg.get("inbounds", []):
                if isinstance(inbound, dict) and inbound.get("protocol") == "socks":
                    port = inbound.get("port")
                    if isinstance(port, int) and port > 0:
                        return port
        except Exception:
            pass
        return None

    @staticmethod
    def _read_xray_log_tail(max_lines: int = 15) -> str:
        try:
            if not os.path.isfile(XRAY_LOG_FILE):
                return ""
            with open(XRAY_LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
            return "\n".join(lines[-max_lines:])
        except Exception:
            return ""

    @staticmethod
    def _log_xray_binary_identity() -> None:
        abs_path = os.path.abspath(XRAY_EXECUTABLE)
        version_line = "unknown"
        if os.path.isfile(abs_path):
            try:
                res = subprocess.run([abs_path, "-version"], capture_output=True, text=True, timeout=3.0)
                if res.returncode == 0 and res.stdout:
                    version_line = res.stdout.splitlines()[0].strip()
            except Exception:
                pass
        logger.info(f"[XrayService] Using Xray binary: {abs_path} ({version_line})")

    def _wait_for_xray_ready(self, socks_port: Optional[int], timeout: float = 5.0) -> bool:
        """Verify Xray has not exited prematurely and, for real processes, its SOCKS port is accepting."""
        proc = getattr(self._process_mgr, "_process", None)
        deadline = time.monotonic() + timeout
        while True:
            if proc is not None:
                rc = proc.poll()
                if isinstance(rc, int):
                    tail = self._read_xray_log_tail()
                    logger.error(
                        f"[XrayService] Xray exited prematurely (exit_code={rc}). Log tail:\n{tail}"
                    )
                    return False

            if not isinstance(proc, subprocess.Popen) or not socks_port or socks_port <= 0:
                return True

            try:
                with socket.create_connection(("127.0.0.1", socks_port), timeout=0.2):
                    return True
            except OSError:
                if time.monotonic() >= deadline:
                    tail = self._read_xray_log_tail()
                    logger.error(
                        f"[XrayService] Xray SOCKS 127.0.0.1:{socks_port} did not become ready "
                        f"within {timeout}s. Log tail:\n{tail}"
                    )
                    return False
                time.sleep(0.05)

    def start(self, config_file_path: str, trace: Trace = None, socks_port: Optional[int] = None) -> Optional[int]:
        """Start Xray with the given configuration."""
        # Ensure cleanup again just in case
        if trace:
            trace.mark("XRAY_ORPHAN_CLEANUP_START")
        self._cleanup_previous_instance()
        if trace:
            trace.mark("XRAY_ORPHAN_CLEANUP_END")

        logger.debug(f"[XrayService] Starting Xray with config: {config_file_path}")
        self._log_xray_binary_identity()

        if not os.path.isfile(config_file_path):
            logger.error(f"[XrayService] Config not found: {config_file_path}")
            return None

        # Ensure XRAY_LOCATION_ASSET environment variable is set
        os.environ["XRAY_LOCATION_ASSET"] = XRAY_LOCATION_ASSET
        logger.debug(f"[XrayService] XRAY_LOCATION_ASSET set to: {XRAY_LOCATION_ASSET}")

        # Small delay to ensure previous instance is fully terminated
        time.sleep(PROCESS_START_DELAY)

        # Delegate process launch to the process manager.
        if trace:
            trace.mark("XRAY_SPAWN_START")
        pid = self._process_mgr.start(config_file_path, XRAY_LOG_FILE)
        if trace:
            trace.mark("XRAY_SPAWN_END")
        if pid is None:
            return None

        target_socks_port = socks_port if socks_port is not None else self._extract_socks_port(config_file_path)
        if not self._wait_for_xray_ready(target_socks_port):
            self._process_mgr.kill_and_cleanup()
            return None

        from src.services.sni_spoof.dial_mode import get_decoy_diagnostics_log_path, is_decoy_diagnostics_enabled

        if is_decoy_diagnostics_enabled():
            logger.info(
                f"[DecoyDiagnostics] Xray process ready (PID={pid}, socks=127.0.0.1:{target_socks_port}); "
                f"inspect Xray Decoy222 logs at: {get_decoy_diagnostics_log_path()}"
            )

        # SNI Spoof: start the helper alongside Xray when enabled.
        # Fail-soft: non-admin / missing pydivert -> SniSpoofService.start
        # returns False + logs, never raises or blocks Xray startup.
        if trace:
            trace.mark("XRAY_SNI_SPOOF_START")
        self._start_sni_spoof_helper()
        if trace:
            trace.mark("XRAY_SNI_SPOOF_END")

        # Windows virtual adapter DNS override — delegate to the DNS manager,
        # run in a daemon thread so we never block the UI thread.
        if trace:
            trace.mark("XRAY_DNS_SETUP_START")
        dns_thread = threading.Thread(
            target=self._dns_mgr.setup_tun_dns,
            args=(config_file_path,),
            daemon=True,
            name="xenray-tun-dns",
        )
        dns_thread.start()
        if trace:
            trace.mark("XRAY_DNS_SETUP_END")

        return pid

    def stop(self) -> bool:
        """Stop Xray process."""
        with self._cleanup_lock:
            try:
                self._stop_sni_spoof_helper()
            except Exception as e:
                logger.warning(f"[XrayService] SNI helper cleanup error in stop: {e}")

            # Kill the process (memory PID then PID file) and remove the PID file
            pid_to_kill = self._process_mgr.kill_and_cleanup()

            try:
                self._dns_mgr.cleanup()
            except Exception as e:
                logger.warning(f"[XrayService] DNS cleanup error in stop: {e}")

            if pid_to_kill is None:
                logger.debug("[XrayService] No process to stop")
                return True

            try:
                event_bus.publish(EVENT_CORE_PROCESS_STOPPED, {"engine": "xray", "pid": pid_to_kill})
                return True
            except Exception as e:
                logger.error(f"[XrayService] Failed to stop Xray: {e}")
                return False

    @property
    def pid(self) -> Optional[int]:
        """Get process PID if running."""
        return self._process_mgr.pid

    @pid.setter
    def pid(self, value: Optional[int]) -> None:
        self._process_mgr._pid = value

    @property
    def _pid(self) -> Optional[int]:
        """Backward-compatible alias for self._process_mgr._pid."""
        return self._process_mgr._pid

    @_pid.setter
    def _pid(self, value: Optional[int]) -> None:
        self._process_mgr._pid = value

    @property
    def is_running(self) -> bool:
        """Check if Xray is currently running."""
        return self._process_mgr.is_running
