"""Request dispatcher for the XenRay Python backend sidecar."""

from __future__ import annotations

import json
from typing import Any, Callable

from src.core.logger import logger
from src.backend.protocol import (
    ERR_INTERNAL,
    ERR_INVALID_JSON,
    ERR_INVALID_REQUEST,
    ERR_UNKNOWN_METHOD,
    ERR_UNSUPPORTED_VERSION,
    ERR_VALIDATION,
    MAX_MESSAGE_BYTES,
    PROTOCOL_VERSION,
    ProtocolError,
    ProtocolWriter,
)

CommandHandler = Callable[[Any, dict[str, Any]], dict[str, Any]]


class CommandDispatcher:
    """Routes incoming protocol requests to registered backend command handlers."""

    def __init__(self, runtime: Any, writer: ProtocolWriter) -> None:
        self._runtime = runtime
        self._writer = writer
        self._handlers: dict[str, CommandHandler] = {}

    def register(self, method: str, handler: CommandHandler) -> None:
        self._handlers[method] = handler

    def register_many(self, mapping: dict[str, CommandHandler]) -> None:
        self._handlers.update(mapping)

    def handle_line(self, raw_line: str) -> None:
        """Parse and execute a single JSON-line request, writing the correlated response."""
        if len(raw_line.encode("utf-8", errors="replace")) > MAX_MESSAGE_BYTES:
            self._writer.send_response(
                request_id="",
                success=False,
                error={"code": ERR_INVALID_REQUEST, "message": "Message exceeds maximum size limit"},
            )
            return

        try:
            msg = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            self._writer.send_response(
                request_id="",
                success=False,
                error={"code": ERR_INVALID_JSON, "message": f"Malformed JSON: {exc.msg}"},
            )
            return

        if not isinstance(msg, dict):
            self._writer.send_response(
                request_id="",
                success=False,
                error={"code": ERR_INVALID_REQUEST, "message": "Request must be a JSON object"},
            )
            return

        req_id = str(msg.get("id") or "")
        version = msg.get("version")
        if version != PROTOCOL_VERSION:
            self._writer.send_response(
                request_id=req_id,
                success=False,
                error={
                    "code": ERR_UNSUPPORTED_VERSION,
                    "message": f"Unsupported protocol version: {version}",
                },
            )
            return

        if msg.get("type") != "request" or not isinstance(msg.get("method"), str):
            self._writer.send_response(
                request_id=req_id,
                success=False,
                error={"code": ERR_INVALID_REQUEST, "message": "Invalid request envelope"},
            )
            return

        method = msg["method"]
        payload = msg.get("payload")
        if payload is None:
            payload = {}
        elif not isinstance(payload, dict):
            self._writer.send_response(
                request_id=req_id,
                success=False,
                error={"code": ERR_VALIDATION, "message": "Request payload must be a JSON object"},
            )
            return

        handler = self._handlers.get(method)
        if handler is None:
            self._writer.send_response(
                request_id=req_id,
                success=False,
                error={"code": ERR_UNKNOWN_METHOD, "message": f"Unknown method: {method}"},
            )
            return

        try:
            result = handler(self._runtime, payload)
            self._writer.send_response(request_id=req_id, success=True, payload=result)
        except ProtocolError as exc:
            self._writer.send_response(request_id=req_id, success=False, error=exc.to_dict())
        except (ValueError, KeyError, TypeError) as exc:
            self._writer.send_response(
                request_id=req_id,
                success=False,
                error=ProtocolError(ERR_VALIDATION, str(exc)).to_dict(),
            )
        except Exception as exc:
            logger.exception(f"[Backend] Unhandled error in '{method}'")
            self._writer.send_response(
                request_id=req_id,
                success=False,
                error=ProtocolError(ERR_INTERNAL, f"Internal error executing {method}: {exc}").to_dict(),
            )
