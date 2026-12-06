"""Versioned newline-delimited JSON IPC protocol for the XenRay Python sidecar."""

from __future__ import annotations

import json
import re
import sys
import threading
from dataclasses import dataclass
from typing import Any, Optional, TextIO

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 4 * 1024 * 1024  # 4 MiB

# Structured error codes
ERR_INVALID_JSON = "INVALID_JSON"
ERR_UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"
ERR_INVALID_REQUEST = "INVALID_REQUEST"
ERR_UNKNOWN_METHOD = "UNKNOWN_METHOD"
ERR_VALIDATION = "VALIDATION_ERROR"
ERR_NOT_FOUND = "NOT_FOUND"
ERR_CONFLICT = "CONFLICT"
ERR_INTERNAL = "INTERNAL_ERROR"

_SECRET_PATTERNS = [
    re.compile(r"(vless|vmess|trojan|ss|ssr|hysteria2|hy2)://[^\s\"']+", re.IGNORECASE),
    re.compile(r'("(?:password|token|secret|privateKey|shortId|uuid|id)"\s*:\s*")[^"]+(")', re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    """Redact proxy credentials, share links, and sensitive keys from error messages."""
    if not text:
        return text
    result = _SECRET_PATTERNS[0].sub(r"\1://[REDACTED]", text)
    result = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]\2", result)
    return result


@dataclass
class ProtocolError(Exception):
    """Structured protocol error returned to the Tauri host."""

    code: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "message": redact_secrets(self.message),
        }


class ProtocolWriter:
    """Thread-safe newline-delimited JSON writer bound to the dedicated protocol stdout."""

    def __init__(self, stream: Optional[TextIO] = None) -> None:
        self._stream = stream or sys.stdout
        self._lock = threading.Lock()

    def write_message(self, message: dict[str, Any]) -> None:
        """Serialize and flush a single JSON message line."""
        encoded = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._stream.write(encoded + "\n")
            self._stream.flush()

    def send_response(
        self,
        request_id: str,
        success: bool,
        payload: Optional[dict[str, Any]] = None,
        error: Optional[dict[str, str]] = None,
    ) -> None:
        msg: dict[str, Any] = {
            "version": PROTOCOL_VERSION,
            "id": request_id,
            "type": "response",
            "success": success,
            "payload": payload if payload is not None else {},
        }
        if error is not None:
            msg["error"] = error
        self.write_message(msg)

    def send_event(self, name: str, payload: Optional[dict[str, Any]] = None) -> None:
        self.write_message(
            {
                "version": PROTOCOL_VERSION,
                "type": "event",
                "name": name,
                "payload": payload if payload is not None else {},
            }
        )
