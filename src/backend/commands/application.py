"""Application-level backend commands."""

from __future__ import annotations

import json
import os
from typing import Any

from src.__version__ import APP_VERSION
from src.backend.protocol import PROTOCOL_VERSION
from src.backend.runtime import BackendRuntime
from src.core.i18n import I18n, set_language
from src.platform.factory import get_process_adapter


def handle_get_status(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": APP_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "is_admin": get_process_adapter().is_elevated(),
        "language": runtime.app_context.settings.get_language(),
        "connection": runtime.get_connection_snapshot(),
    }


def handle_shutdown(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    runtime.shutdown()
    return {"shutting_down": True}


def handle_get_translations(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    lang = payload.get("language") or runtime.app_context.settings.get_language() or "en"
    i18n = I18n()
    if lang not in i18n._available_languages:
        lang = "en"
    set_language(lang)
    locales_dir = i18n._get_locales_dir()
    path = os.path.join(locales_dir, f"{lang}.json")
    translations: dict[str, Any] = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            translations = json.load(f)
    return {
        "language": lang,
        "available_languages": i18n._available_languages,
        "translations": translations,
    }


COMMANDS = {
    "application.get_status": handle_get_status,
    "application.shutdown": handle_shutdown,
    "application.get_translations": handle_get_translations,
}
