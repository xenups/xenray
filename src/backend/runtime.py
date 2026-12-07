"""Headless backend runtime managing XenRay core services and event forwarding."""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Optional

from src.backend.protocol import ProtocolWriter
from src.core.app_context import AppContext
from src.core.connection_manager import ConnectionManager
from src.core.constants import OUTPUT_CONFIG_PATH, TMPDIR
from src.core.logger import logger
from src.core.subscription_manager import SubscriptionManager
from src.services.monitoring.network_stats import NetworkStatsService
from src.services.sni_spoof.sni_spoof_service import SniSpoofService


class BackendRuntime:
    """Owns the headless XenRay services and bridges events to ProtocolWriter."""

    def __init__(
        self,
        writer: ProtocolWriter,
        app_context: Optional[AppContext] = None,
        connection_manager: Optional[ConnectionManager] = None,
        network_stats: Optional[NetworkStatsService] = None,
    ) -> None:
        self.writer = writer
        self.app_context = app_context or AppContext.create()
        self.connection_manager = connection_manager or ConnectionManager(app_context=self.app_context)
        self.network_stats = network_stats or NetworkStatsService()
        self.subscription_manager = SubscriptionManager(self.app_context)
        self.sni_service = SniSpoofService(settings_repo=self.app_context.settings)

        self.shutdown_event = threading.Event()
        self._state_lock = threading.Lock()
        self._connection_state = "disconnected"
        self._connection_step = ""
        self._connected_at: Optional[float] = None
        self._stats_subscribed = False
        self._stats_thread: Optional[threading.Thread] = None

        self.connection_manager.set_reconnect_event_listener(self._on_connection_event)

        # Sync initial state in case an existing CLI/orphan connection was adopted
        if self._is_connected():
            self._connection_state = "connected"
            conn_info = self._get_current_connection() or {}
            self._connected_at = conn_info.get("connected_at") or time.time()
            self.network_stats.start()

    def _is_connected(self) -> bool:
        attr = getattr(self.connection_manager, "is_connected", None)
        if callable(attr):
            return bool(attr())
        return bool(getattr(self.connection_manager, "_current_connection", None))

    def _get_current_connection(self) -> Optional[dict[str, Any]]:
        getter = getattr(self.connection_manager, "get_current_connection", None)
        if callable(getter):
            res = getter()
            return res if isinstance(res, dict) else None
        conn = getattr(self.connection_manager, "_current_connection", None)
        return conn if isinstance(conn, dict) else None

    def start_background_loops(self) -> None:
        """Start the throttled telemetry emitter thread."""
        if self._stats_thread and self._stats_thread.is_alive():
            return
        self._stats_thread = threading.Thread(
            target=self._stats_loop,
            daemon=True,
            name="BackendStatsEmitter",
        )
        self._stats_thread.start()

    def set_stats_subscribed(self, subscribed: bool) -> None:
        with self._state_lock:
            self._stats_subscribed = subscribed

    def get_connection_snapshot(self) -> dict[str, Any]:
        """Return current connection state, mode, profile, uptime, and step."""
        conn = self._get_current_connection()
        is_conn = self._is_connected()
        selected_id = self.app_context.settings.get_last_selected_profile_id()
        profile = self.app_context.get_profile_by_id(selected_id) if selected_id else None

        with self._state_lock:
            state = self._connection_state
            if is_conn and state == "disconnected":
                state = "connected"
            step = self._connection_step
            connected_at = self._connected_at

        uptime = max(0, int(time.time() - connected_at)) if (is_conn and connected_at) else 0
        return {
            "state": state,
            "is_connected": is_conn,
            "mode": (conn or {}).get("mode") or self.app_context.settings.get_connection_mode(),
            "core_engine": self.app_context.settings.get_core_engine(),
            "tun_engine": self.app_context.settings.get_tun_engine(),
            "selected_profile_id": selected_id,
            "selected_profile": self._serialize_profile(profile) if profile else None,
            "connected_at": connected_at,
            "uptime_seconds": uptime,
            "step": step,
        }

    @staticmethod
    def _serialize_profile(profile: dict[str, Any]) -> dict[str, Any]:
        """Return profile summary safe for frontend display (secrets redacted/omitted)."""
        from src.core.country_translator import translate_city, translate_country

        raw_code = str(profile.get("country_code") or "").strip()
        raw_country = str(profile.get("country") or "").strip()
        if raw_code:
            full_country = translate_country(raw_code, fallback=raw_country or raw_code.upper())
        elif len(raw_country) == 2 and raw_country.isalpha():
            full_country = translate_country(raw_country, fallback=raw_country.upper())
        else:
            full_country = raw_country

        raw_city = str(profile.get("city") or "").strip()
        full_city = translate_city(raw_city) if raw_city else ""

        return {
            "id": profile.get("id"),
            "name": profile.get("name", "Unnamed"),
            "protocol": profile.get("protocol", ""),
            "server": profile.get("server", ""),
            "port": profile.get("port"),
            "country": full_country,
            "country_code": raw_code,
            "city": full_city,
            "subscription_id": profile.get("subscription_id"),
            "is_chain": bool(profile.get("is_chain", False)),
            "latency": profile.get("latency"),
        }

    def write_temp_config_for_profile(self, profile: dict[str, Any]) -> str:
        """Write resolved profile config to OUTPUT_CONFIG_PATH and return the path."""
        os.makedirs(TMPDIR, exist_ok=True)
        config = profile.get("config")
        if config is None:
            raise ValueError("Selected profile does not contain a valid configuration")
        with open(OUTPUT_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        return OUTPUT_CONFIG_PATH

    def emit_progress(self, step: str) -> None:
        with self._state_lock:
            self._connection_step = step
        self.writer.send_event("connection.progress", {"step": step})

    def _on_connection_event(self, event_type: str, data: dict[str, Any]) -> None:
        """Map ConnectionManager events to versioned IPC events."""
        state_map = {
            "connecting": "connecting",
            "connected": "connected",
            "reconnected": "connected",
            "connectivity_restored": "connected",
            "connect_failed": "disconnected",
            "reconnect_failed": "disconnected",
            "disconnecting": "disconnecting",
            "disconnected": "disconnected",
            "reconnecting": "reconnecting",
            "failure_detected": "reconnecting",
            "connectivity_lost": "reconnecting",
            "connectivity_degraded": "degraded",
        }
        new_state = state_map.get(event_type)
        with self._state_lock:
            if new_state:
                self._connection_state = new_state
            if event_type in ("connected", "reconnected"):
                self._connected_at = (data or {}).get("connected_at") or time.time()
                self._connection_step = ""
            elif event_type in ("disconnected", "connect_failed", "reconnect_failed"):
                self._connected_at = None
                self._connection_step = ""

        if event_type in ("connected", "reconnected"):
            try:
                self.network_stats.start()
            except Exception as exc:
                logger.debug(f"[Backend] Failed to start network stats: {exc}")
        elif event_type in ("disconnected", "connect_failed", "reconnect_failed"):
            try:
                self.network_stats.stop()
            except Exception as exc:
                logger.debug(f"[Backend] Failed to stop network stats: {exc}")

        snapshot = self.get_connection_snapshot()
        snapshot["event"] = event_type
        if data:
            snapshot["detail"] = {k: v for k, v in data.items() if k not in ("config", "password", "token")}
        self.writer.send_event("connection.state_changed", snapshot)

    def _stats_loop(self) -> None:
        """Emit throttled network stats every 1.5s while connected or subscribed."""
        while not self.shutdown_event.wait(1.5):
            try:
                with self._state_lock:
                    should_emit = self._stats_subscribed or self._connection_state in (
                        "connected",
                        "degraded",
                        "reconnecting",
                    )
                if not should_emit:
                    continue
                stats = self.network_stats.get_stats()
                with self._state_lock:
                    connected_at = self._connected_at
                uptime = max(0, int(time.time() - connected_at)) if connected_at else 0
                self.writer.send_event(
                    "statistics.updated",
                    {
                        **stats,
                        "uptime_seconds": uptime,
                    },
                )
            except Exception as exc:
                logger.debug(f"[Backend] Stats loop error: {exc}")

    def shutdown(self) -> None:
        """Gracefully stop background monitors, SNI service, and active connections."""
        if self.shutdown_event.is_set():
            return
        self.shutdown_event.set()
        try:
            self.network_stats.stop()
        except Exception:
            pass
        try:
            if self.sni_service.running:
                self.sni_service.stop()
        except Exception:
            pass
        try:
            self.connection_manager.cleanup()
        except Exception as exc:
            logger.debug(f"[Backend] ConnectionManager cleanup error: {exc}")
