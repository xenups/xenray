"""Settings management backend commands."""

from __future__ import annotations

from typing import Any

from src.backend.protocol import ERR_INTERNAL, ERR_VALIDATION, ProtocolError
from src.backend.runtime import BackendRuntime
from src.core.i18n import set_language
from src.services.system.task_scheduler import is_task_registered, register_task, unregister_task


def _read_all_settings(runtime: BackendRuntime) -> dict[str, Any]:
    s = runtime.app_context.settings
    return {
        "proxy_port": s.get_proxy_port(),
        "http_port": s.get_http_port(),
        "connection_mode": s.get_connection_mode(),
        "theme_mode": s.get_theme_mode(),
        "language": s.get_language(),
        "sort_mode": s.get_sort_mode(),
        "routing_country": s.get_routing_country(),
        "direct_country": s.get_direct_country(),
        "remember_close_choice": s.get_remember_close_choice(),
        "startup_enabled": s.get_startup_enabled(),
        "auto_reconnect_enabled": s.get_auto_reconnect_enabled(),
        "cipher_suites": s.get_cipher_suites(),
        "core_engine": s.get_core_engine(),
        "tun_engine": s.get_tun_engine(),
        "allow_lan": s.get_allow_lan(),
        "last_selected_profile_id": s.get_last_selected_profile_id(),
    }


def handle_get(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    settings = _read_all_settings(runtime)
    try:
        registered = is_task_registered()
        if registered != settings["startup_enabled"]:
            runtime.app_context.settings.set_startup_enabled(registered)
            settings["startup_enabled"] = registered
    except Exception:
        pass
    return {"settings": settings}


def handle_update(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    s = runtime.app_context.settings

    if "proxy_port" in payload:
        port = int(payload["proxy_port"])
        if not (1 <= port <= 65535):
            raise ProtocolError(ERR_VALIDATION, "proxy_port must be between 1 and 65535")
        s.set_proxy_port(port)

    if "http_port" in payload:
        port = int(payload["http_port"])
        if not (1 <= port <= 65535):
            raise ProtocolError(ERR_VALIDATION, "http_port must be between 1 and 65535")
        s.set_http_port(port)

    if "connection_mode" in payload:
        mode = str(payload["connection_mode"])
        if mode not in ("vpn", "proxy"):
            raise ProtocolError(ERR_VALIDATION, "connection_mode must be 'vpn' or 'proxy'")
        s.set_connection_mode(mode)

    if "theme_mode" in payload:
        s.set_theme_mode(str(payload["theme_mode"]))

    if "language" in payload:
        lang = str(payload["language"])
        s.set_language(lang)
        set_language(lang)

    if "sort_mode" in payload:
        s.set_sort_mode(str(payload["sort_mode"]))

    if "routing_country" in payload:
        s.set_routing_country(payload["routing_country"])

    if "direct_country" in payload:
        s.set_direct_country(payload["direct_country"])

    if "remember_close_choice" in payload:
        s.set_remember_close_choice(bool(payload["remember_close_choice"]))

    if "startup_enabled" in payload:
        enabled = bool(payload["startup_enabled"])
        ok, msg = register_task() if enabled else unregister_task()
        if not ok:
            raise ProtocolError(ERR_INTERNAL, msg or "Failed to update startup setting")
        s.set_startup_enabled(enabled)

    if "auto_reconnect_enabled" in payload:
        s.set_auto_reconnect_enabled(bool(payload["auto_reconnect_enabled"]))

    if "cipher_suites" in payload:
        s.set_cipher_suites(str(payload["cipher_suites"]))

    if "core_engine" in payload:
        s.set_core_engine(str(payload["core_engine"]))

    if "tun_engine" in payload:
        s.set_tun_engine(str(payload["tun_engine"]))

    if "allow_lan" in payload:
        s.set_allow_lan(bool(payload["allow_lan"]))

    return {"settings": _read_all_settings(runtime)}


COMMANDS = {
    "settings.get": handle_get,
    "settings.update": handle_update,
}
