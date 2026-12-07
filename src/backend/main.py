"""Main entry point for the XenRay Python backend sidecar (stdin/stdout JSON IPC)."""

from __future__ import annotations

import os
import queue
import sys

# Duplicate OS fd 1 for exclusive IPC protocol output and redirect fd 1 -> stderr (fd 2)
# so no print(), sys.__stdout__, C extension, or child process can corrupt JSON lines.
_PROTO_FD = os.dup(1)
os.dup2(2, 1)
_PROTOCOL_STDOUT = os.fdopen(_PROTO_FD, "w", encoding="utf-8", buffering=1)
sys.stdout = sys.stderr

from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import threading  # noqa: E402

from src.__version__ import APP_VERSION  # noqa: E402
from src.backend.commands import register_all_commands  # noqa: E402
from src.backend.dispatcher import CommandDispatcher  # noqa: E402
from src.backend.protocol import ProtocolWriter  # noqa: E402
from src.backend.runtime import BackendRuntime  # noqa: E402
from src.core.constants import EARLY_LOG_FILE  # noqa: E402
from src.core.logger import logger  # noqa: E402
from src.core.settings import Settings  # noqa: E402
from src.platform.factory import get_process_adapter  # noqa: E402

_EOF = object()


def main() -> int:
    writer = ProtocolWriter(stream=_PROTOCOL_STDOUT)

    try:
        import certifi

        ca_bundle = certifi.where()
        if ca_bundle and os.path.exists(ca_bundle):
            os.environ.setdefault("SSL_CERT_FILE", ca_bundle)
            os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_bundle)
    except Exception:
        pass

    get_process_adapter().initialize_environment()
    Settings.create_temp_directories()
    Settings.create_log_files()
    Settings.setup_logging(EARLY_LOG_FILE)

    runtime = BackendRuntime(writer=writer)
    runtime.start_background_loops()

    dispatcher = CommandDispatcher(runtime=runtime, writer=writer)
    register_all_commands(dispatcher)

    writer.send_event(
        "backend.ready",
        {
            "pid": os.getpid(),
            "version": APP_VERSION,
        },
    )

    line_queue: queue.Queue[object] = queue.Queue()

    def _stdin_reader() -> None:
        try:
            for line in sys.stdin:
                stripped = line.strip()
                if stripped:
                    line_queue.put(stripped)
        except Exception as exc:
            logger.debug(f"[Backend] Stdin reader stopped: {exc}")
        finally:
            line_queue.put(_EOF)

    threading.Thread(target=_stdin_reader, daemon=True, name="XenRayStdinReader").start()

    executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="XenRayIPC")
    try:
        while not runtime.shutdown_event.is_set():
            try:
                item = line_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is _EOF:
                break
            if isinstance(item, str):
                executor.submit(dispatcher.handle_line, item)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        logger.error(f"[Backend] Fatal main loop error: {exc}")
    finally:
        runtime.shutdown()
        executor.shutdown(wait=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
