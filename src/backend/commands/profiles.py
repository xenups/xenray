"""Profile management and latency testing backend commands."""

from __future__ import annotations

import json
import threading
from typing import Any

from src.backend.protocol import ERR_NOT_FOUND, ERR_VALIDATION, ProtocolError
from src.backend.runtime import BackendRuntime
from src.services.connection.connection_tester import ConnectionTester
from src.services.connection.latency_tester import LatencyTester
from src.services.connection.server_inspector import ServerInspector
from src.utils.link_parser import LinkParser


def _load_all_profiles(runtime: BackendRuntime) -> list[dict[str, Any]]:
    profiles = list(runtime.app_context.profiles.load_all())
    for sub in runtime.app_context.subscriptions.load_all():
        sub_id = sub.get("id")
        sub_name = sub.get("name", "")
        for p in sub.get("profiles", []):
            item = dict(p)
            item.setdefault("subscription_id", sub_id)
            item.setdefault("subscription_name", sub_name)
            profiles.append(item)
    return profiles


def handle_list(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    all_profiles = _load_all_profiles(runtime)
    selected_id = runtime.app_context.settings.get_last_selected_profile_id()
    return {
        "profiles": [runtime._serialize_profile(p) for p in all_profiles],
        "selected_profile_id": selected_id,
    }


def handle_get(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    profile_id = payload.get("profile_id")
    if not profile_id:
        raise ProtocolError(ERR_VALIDATION, "profile_id is required")
    profile = runtime.app_context.get_profile_by_id(profile_id)
    if not profile:
        raise ProtocolError(ERR_NOT_FOUND, f"Profile '{profile_id}' not found")
    return {"profile": runtime._serialize_profile(profile)}


def handle_add(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    link = (payload.get("link") or "").strip()
    config = payload.get("config")
    name = (payload.get("name") or "").strip()

    if link:
        if link.startswith(("http://", "https://")):
            from src.backend.commands.subscriptions import handle_import as _sub_import

            return _sub_import(runtime, {"url": link, "name": name or "Subscription"})
        try:
            parsed = LinkParser.parse_link(link)
        except Exception as exc:
            raise ProtocolError(ERR_VALIDATION, str(exc) or "Could not parse proxy share link") from exc
        if not parsed:
            raise ProtocolError(ERR_VALIDATION, "Could not parse proxy share link")
        cfg = parsed.get("config") or parsed
        prof_name = name or parsed.get("name") or "Imported Server"
        profile_id = runtime.app_context.profiles.save(prof_name, cfg)
    elif isinstance(config, dict):
        prof_name = name or "Manual Config"
        profile_id = runtime.app_context.profiles.save(prof_name, config)
    else:
        raise ProtocolError(ERR_VALIDATION, "Either 'link' or 'config' object is required")

    if not profile_id:
        raise ProtocolError(ERR_VALIDATION, "Failed to save profile")

    saved = runtime.app_context.get_profile_by_id(profile_id)
    return {"profile": runtime._serialize_profile(saved or {"id": profile_id, "name": prof_name})}


def handle_import_file(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    file_path = payload.get("file_path")
    if not file_path:
        raise ProtocolError(ERR_VALIDATION, "file_path is required")
    config, ok = runtime.app_context.load_config(file_path)
    if not ok or not config:
        raise ProtocolError(ERR_VALIDATION, "Invalid or unreadable Xray configuration file")
    name = (payload.get("name") or "").strip() or file_path.replace("\\", "/").split("/")[-1]
    profile_id = runtime.app_context.profiles.save(name, config)
    if not profile_id:
        raise ProtocolError(ERR_VALIDATION, "Failed to save imported profile")
    saved = runtime.app_context.get_profile_by_id(profile_id)
    return {"profile": runtime._serialize_profile(saved or {"id": profile_id, "name": name})}


def handle_remove(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    profile_id = payload.get("profile_id")
    if not profile_id:
        raise ProtocolError(ERR_VALIDATION, "profile_id is required")
    runtime.app_context.profiles.delete(profile_id)
    return {"removed": True, "profile_id": profile_id}


def handle_select(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    profile_id = payload.get("profile_id")
    if not profile_id:
        raise ProtocolError(ERR_VALIDATION, "profile_id is required")
    profile = runtime.app_context.get_profile_by_id(profile_id)
    if not profile:
        raise ProtocolError(ERR_NOT_FOUND, f"Profile '{profile_id}' not found")
    runtime.app_context.settings.set_last_selected_profile_id(profile_id)
    return {"selected_profile_id": profile_id, "profile": runtime._serialize_profile(profile)}


def _persist_profile_ping(
    runtime: BackendRuntime,
    profile_id: str,
    latency_ms: int | None,
    country_data: Any,
) -> None:
    """Persist last measured latency and country metadata onto the stored profile."""
    if not profile_id:
        return
    updates: dict[str, Any] = {}
    if latency_ms is not None:
        updates["latency"] = latency_ms
        updates["last_latency_val"] = latency_ms
    if isinstance(country_data, dict):
        if country_data.get("country_code"):
            updates["country_code"] = str(country_data["country_code"]).lower()
        if country_data.get("country"):
            updates["country"] = str(country_data["country"])
        if country_data.get("city"):
            updates["city"] = str(country_data["city"])
    if not updates:
        return

    try:
        prof = runtime.app_context.profiles.get_by_id(profile_id)
        if prof:
            prof.update(updates)
            runtime.app_context.profiles.update(prof)
            return
    except Exception:
        pass

    try:
        for sub in runtime.app_context.subscriptions.load_all():
            changed = False
            for item in sub.get("profiles", []):
                if item.get("id") == profile_id:
                    item.update(updates)
                    changed = True
                    break
            if changed:
                runtime.app_context.subscriptions.update(sub)
                return
    except Exception:
        pass


def handle_ping(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    profile_id = payload.get("profile_id") or runtime.app_context.settings.get_last_selected_profile_id()
    if not profile_id:
        raise ProtocolError(ERR_VALIDATION, "profile_id is required")
    profile = runtime.app_context.get_profile_by_id(profile_id)
    if not profile:
        raise ProtocolError(ERR_NOT_FOUND, f"Profile '{profile_id}' not found")

    tester = ConnectionTester(app_context=runtime.app_context)
    success, result_str, country_data = tester.test_profile_connection(profile)
    latency_ms = None
    if success and result_str:
        digits = "".join(ch for ch in result_str if ch.isdigit())
        if digits:
            latency_ms = int(digits)
    _persist_profile_ping(runtime, profile_id, latency_ms if success else None, country_data)
    return {
        "profile_id": profile_id,
        "success": success,
        "result": result_str,
        "latency_ms": latency_ms,
        "country": country_data,
    }


def handle_ping_all(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    profiles = _load_all_profiles(runtime)

    def _on_start(profile: dict[str, Any]) -> None:
        pid = profile.get("id")
        if pid:
            runtime.writer.send_event("profiles.ping_start", {"profile_id": pid})

    def _on_complete(profile: dict[str, Any], success: bool, result: str, country_data: Any) -> None:
        latency_ms = None
        if success and result:
            digits = "".join(ch for ch in result if ch.isdigit())
            if digits:
                latency_ms = int(digits)
        pid = profile.get("id")
        if pid:
            _persist_profile_ping(runtime, str(pid), latency_ms if success else None, country_data)
        runtime.writer.send_event(
            "profiles.ping_result",
            {
                "profile_id": pid,
                "success": success,
                "result": result,
                "latency_ms": latency_ms,
                "country": country_data,
            },
        )

    def _on_all_complete() -> None:
        runtime.writer.send_event("profiles.ping_all_complete", {})

    tester = LatencyTester(
        on_test_start=_on_start,
        on_test_complete=_on_complete,
        on_all_complete=_on_all_complete,
        app_context=runtime.app_context,
    )
    tester.test_profiles(profiles)
    return {"started": True, "count": len(profiles)}


def handle_inspect(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    profile_id = payload.get("profile_id")
    if not profile_id:
        raise ProtocolError(ERR_VALIDATION, "profile_id is required")
    profile = runtime.app_context.get_profile_by_id(profile_id)
    if not profile:
        raise ProtocolError(ERR_NOT_FOUND, f"Profile '{profile_id}' not found")
    inspector = ServerInspector()
    details = inspector.inspect(profile) if hasattr(inspector, "inspect") else {"profile": runtime._serialize_profile(profile)}
    return {"profile_id": profile_id, "details": details}


def handle_share(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    profile_id = payload.get("profile_id")
    if not profile_id:
        raise ProtocolError(ERR_VALIDATION, "profile_id is required")
    profile = runtime.app_context.get_profile_by_id(profile_id)
    if not profile:
        raise ProtocolError(ERR_NOT_FOUND, f"Profile '{profile_id}' not found")
    link = ""
    try:
        link = LinkParser.generate_link(profile.get("config", {}), profile.get("name", "server")) or ""
    except Exception:
        link = ""
    if not link:
        link = json.dumps(profile.get("config", {}), indent=2)
    return {"profile_id": profile_id, "link": link}


COMMANDS = {
    "profiles.list": handle_list,
    "profiles.get": handle_get,
    "profiles.add": handle_add,
    "profiles.import_file": handle_import_file,
    "profiles.remove": handle_remove,
    "profiles.select": handle_select,
    "profiles.ping": handle_ping,
    "profiles.ping_all": handle_ping_all,
    "profiles.inspect": handle_inspect,
    "profiles.share": handle_share,
}
