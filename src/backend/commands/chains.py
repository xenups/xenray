"""Proxy chain builder backend commands."""

from __future__ import annotations

from typing import Any

from src.backend.protocol import ERR_NOT_FOUND, ERR_VALIDATION, ProtocolError
from src.backend.runtime import BackendRuntime


def handle_list(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    chains = runtime.app_context.load_chains()
    return {"chains": chains}


def handle_create(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    name = (payload.get("name") or "").strip()
    profile_ids = payload.get("profile_ids")
    if not name:
        raise ProtocolError(ERR_VALIDATION, "Chain name is required")
    if not isinstance(profile_ids, list) or len(profile_ids) < 2:
        raise ProtocolError(ERR_VALIDATION, "At least 2 profile_ids are required to create a chain")

    valid, msg = runtime.app_context.validate_chain(profile_ids)
    if not valid:
        raise ProtocolError(ERR_VALIDATION, msg)

    chain_id = runtime.app_context.save_chain(name, profile_ids)
    if not chain_id:
        raise ProtocolError(ERR_VALIDATION, "Failed to save chain")
    chain = runtime.app_context.get_chain_by_id(chain_id)
    return {"chain": chain}


def handle_update(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    chain_id = payload.get("chain_id")
    if not chain_id:
        raise ProtocolError(ERR_VALIDATION, "chain_id is required")
    updates: dict[str, Any] = {}
    if "name" in payload:
        updates["name"] = payload["name"]
    if "profile_ids" in payload:
        updates["profile_ids"] = payload["profile_ids"]
    ok = runtime.app_context.update_chain(chain_id, updates)
    if not ok:
        raise ProtocolError(ERR_VALIDATION, "Failed to update chain (invalid nodes or not found)")
    return {"chain": runtime.app_context.get_chain_by_id(chain_id)}


def handle_remove(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    chain_id = payload.get("chain_id")
    if not chain_id:
        raise ProtocolError(ERR_VALIDATION, "chain_id is required")
    existing = runtime.app_context.chains.get_by_id(chain_id)
    if not existing:
        raise ProtocolError(ERR_NOT_FOUND, f"Chain '{chain_id}' not found")
    runtime.app_context.chains.delete(chain_id)
    return {"removed": True, "chain_id": chain_id}


COMMANDS = {
    "chains.list": handle_list,
    "chains.create": handle_create,
    "chains.update": handle_update,
    "chains.remove": handle_remove,
}
