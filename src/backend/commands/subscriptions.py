"""Subscription management backend commands."""

from __future__ import annotations

from typing import Any

from src.backend.protocol import ERR_NOT_FOUND, ERR_VALIDATION, ProtocolError
from src.backend.runtime import BackendRuntime


def handle_list(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    subs = runtime.app_context.subscriptions.load_all()
    items = [
        {
            "id": s.get("id"),
            "name": s.get("name", "Subscription"),
            "url": s.get("url", ""),
            "updated_at": s.get("updated_at"),
            "profile_count": len(s.get("profiles", [])),
        }
        for s in subs
    ]
    return {"subscriptions": items}


def handle_import(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    url = (payload.get("url") or "").strip()
    name = (payload.get("name") or "").strip() or "Subscription"
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        raise ProtocolError(ERR_VALIDATION, "Valid http:// or https:// subscription URL is required")

    profiles = runtime.subscription_manager.fetch_subscription(url)
    sub_id = runtime.app_context.subscriptions.save(name, url)
    if not sub_id:
        raise ProtocolError(ERR_VALIDATION, "Failed to save subscription")
    sub = runtime.app_context.subscriptions.get_by_id(sub_id) or {"id": sub_id, "name": name, "url": url}
    sub["profiles"] = profiles
    runtime.app_context.subscriptions.update(sub)
    return {
        "subscription": {
            "id": sub_id,
            "name": name,
            "url": url,
            "profile_count": len(profiles),
        }
    }


def handle_update(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    sub_id = payload.get("subscription_id")
    if not sub_id:
        subs = runtime.app_context.subscriptions.load_all()
        updated = []
        for s in subs:
            profiles = runtime.subscription_manager.fetch_subscription(s.get("url", ""))
            s["profiles"] = profiles
            runtime.app_context.subscriptions.update(s)
            updated.append({"id": s.get("id"), "profile_count": len(profiles)})
        return {"updated": updated}

    sub = runtime.app_context.subscriptions.get_by_id(sub_id)
    if not sub:
        raise ProtocolError(ERR_NOT_FOUND, f"Subscription '{sub_id}' not found")
    profiles = runtime.subscription_manager.fetch_subscription(sub.get("url", ""))
    sub["profiles"] = profiles
    runtime.app_context.subscriptions.update(sub)
    return {"updated": [{"id": sub_id, "profile_count": len(profiles)}]}


def handle_remove(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    sub_id = payload.get("subscription_id")
    if not sub_id:
        raise ProtocolError(ERR_VALIDATION, "subscription_id is required")
    runtime.app_context.subscriptions.delete(sub_id)
    return {"removed": True, "subscription_id": sub_id}


COMMANDS = {
    "subscriptions.list": handle_list,
    "subscriptions.import": handle_import,
    "subscriptions.update": handle_update,
    "subscriptions.remove": handle_remove,
}
