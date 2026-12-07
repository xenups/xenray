"""Logs and core/app update backend commands."""

from __future__ import annotations

import os
from typing import Any

from src.backend.protocol import ERR_VALIDATION, ProtocolError
from src.backend.runtime import BackendRuntime
from src.core.constants import EARLY_LOG_FILE, XRAY_EXECUTABLE, XRAY_LOG_FILE
from src.services.installer.app_update_service import AppUpdateService
from src.services.installer.singbox_installer import SingboxInstallerService
from src.services.installer.singbox_version_checker import SingboxVersionChecker
from src.services.installer.xray_installer import XrayInstallerService
from src.services.installer.xray_version_checker import XrayVersionChecker


def _tail_lines(path: str, max_lines: int) -> list[str]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        return lines[-max_lines:]
    except OSError:
        return []


def handle_logs_read(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    source = payload.get("source", "all")
    limit = max(10, min(int(payload.get("limit", 300)), 2000))
    app_lines = _tail_lines(EARLY_LOG_FILE, limit) if source in ("all", "app") else []
    core_lines = _tail_lines(XRAY_LOG_FILE, limit) if source in ("all", "core", "xray") else []
    return {
        "app_logs": app_lines,
        "core_logs": core_lines,
    }


def handle_logs_clear(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    for path in (EARLY_LOG_FILE, XRAY_LOG_FILE):
        if os.path.exists(path):
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("")
            except OSError:
                pass
    return {"cleared": True}


def handle_updates_check(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    target = payload.get("target", "all")
    result: dict[str, Any] = {}

    if target in ("all", "app"):
        has_update, current_ver, latest, url = AppUpdateService.check_for_updates()
        result["app"] = {
            "has_update": has_update,
            "current_version": current_ver,
            "latest_version": latest,
            "download_url": url,
        }

    if target in ("all", "xray"):
        checker = XrayVersionChecker(executable_path=XRAY_EXECUTABLE)
        local_ver = checker.get_local_version()
        has_update, current_ver, latest = checker.check_for_updates()
        result["xray"] = {
            "local_version": local_ver or current_ver,
            "latest_version": latest,
            "has_update": has_update,
        }

    if target in ("all", "singbox"):
        checker = SingboxVersionChecker()
        local_ver = checker.get_local_version()
        has_update, current_ver, latest = checker.check_for_updates()
        result["singbox"] = {
            "local_version": local_ver or current_ver,
            "latest_version": latest,
            "has_update": has_update,
        }

    return result


def handle_updates_install(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    target = payload.get("target")
    stop_cb = runtime.connection_manager.disconnect
    if target == "app":
        download_url = payload.get("download_url")
        if not download_url:
            has_update, _, _, download_url = AppUpdateService.check_for_updates()
            if not has_update or not download_url:
                raise ProtocolError(ERR_VALIDATION, "No application update download URL available")
        zip_path = AppUpdateService.download_update(str(download_url))
        if not zip_path:
            raise ProtocolError(ERR_VALIDATION, "Failed to download application update")
        ok = AppUpdateService.apply_update(zip_path, disconnect_callback=stop_cb)
        if not ok:
            raise ProtocolError(ERR_VALIDATION, "Failed to apply application update")
        return {"target": "app", "installed": True}
    if target == "xray":
        ok = XrayInstallerService.install(stop_service_callback=stop_cb)
        if not ok:
            raise ProtocolError(ERR_VALIDATION, "Failed to install Xray update (Administrator privileges may be required)")
        return {"target": "xray", "installed": True}
    if target == "singbox":
        ok = SingboxInstallerService.install(stop_service_callback=stop_cb)
        if not ok:
            raise ProtocolError(ERR_VALIDATION, "Failed to install sing-box update (Administrator privileges may be required)")
        return {"target": "singbox", "installed": True}
    raise ProtocolError(ERR_VALIDATION, f"Unsupported update install target: {target}")


COMMANDS = {
    "logs.read": handle_logs_read,
    "logs.clear": handle_logs_clear,
    "updates.check": handle_updates_check,
    "updates.install": handle_updates_install,
}
