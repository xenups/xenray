"""Connection lifecycle backend commands."""

from __future__ import annotations

import threading
from typing import Any

from src.backend.protocol import ERR_NOT_FOUND, ERR_VALIDATION, ProtocolError
from src.backend.runtime import BackendRuntime
from src.platform.factory import get_process_adapter
from src.utils.network_utils import NetworkUtils


def _resolve_profile_and_mode(runtime: BackendRuntime, payload: dict[str, Any]) -> tuple[dict[str, Any], str]:
    profile_id = payload.get("profile_id") or runtime.app_context.settings.get_last_selected_profile_id()
    if not profile_id:
        profiles = runtime.app_context.profiles.load_all()
        if profiles:
            profile_id = profiles[0].get("id")
    if not profile_id:
        raise ProtocolError(ERR_NOT_FOUND, "No profile selected or available")

    profile = runtime.app_context.get_profile_by_id(profile_id)
    if not profile:
        raise ProtocolError(ERR_NOT_FOUND, f"Profile '{profile_id}' not found")

    runtime.app_context.settings.set_last_selected_profile_id(profile_id)
    mode = payload.get("mode") or runtime.app_context.settings.get_connection_mode() or "proxy"
    if mode not in ("vpn", "proxy"):
        raise ProtocolError(ERR_VALIDATION, f"Invalid connection mode: {mode}")
    if mode == "vpn" and not get_process_adapter().is_elevated():
        raise ProtocolError(
            "ERR_ADMIN_REQUIRED",
            "VPN mode requires Administrator privileges. Please restart XenRay as Administrator.",
        )
    return profile, mode


def handle_connect(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    if not payload.get("skip_internet_check") and not NetworkUtils.check_internet_connection():
        raise ProtocolError(ERR_VALIDATION, "No internet connection detected")

    profile, mode = _resolve_profile_and_mode(runtime, payload)
    config_path = runtime.write_temp_config_for_profile(profile)

    def _run_connect() -> None:
        runtime.connection_manager.connect(
            config_path,
            mode,
            step_callback=runtime.emit_progress,
        )

    threading.Thread(target=_run_connect, daemon=True, name="BackendConnectWorker").start()
    return {
        "initiated": True,
        "profile_id": profile.get("id"),
        "mode": mode,
    }


def handle_disconnect(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    def _run_disconnect() -> None:
        runtime.connection_manager.disconnect()

    threading.Thread(target=_run_disconnect, daemon=True, name="BackendDisconnectWorker").start()
    return {"initiated": True}


def handle_reconnect(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    profile, mode = _resolve_profile_and_mode(runtime, payload)
    config_path = runtime.write_temp_config_for_profile(profile)

    def _run_reconnect() -> None:
        runtime.connection_manager.disconnect()
        runtime.connection_manager.connect(
            config_path,
            mode,
            step_callback=runtime.emit_progress,
        )

    threading.Thread(target=_run_reconnect, daemon=True, name="BackendReconnectWorker").start()
    return {
        "initiated": True,
        "profile_id": profile.get("id"),
        "mode": mode,
    }


def handle_get_status(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    return runtime.get_connection_snapshot()


COMMANDS = {
    "connection.connect": handle_connect,
    "connection.disconnect": handle_disconnect,
    "connection.reconnect": handle_reconnect,
    "connection.get_status": handle_get_status,
}
