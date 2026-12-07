"""Network statistics service using threading for efficient I/O-bound monitoring."""

import queue
import threading
import time
from typing import Optional

from loguru import logger


def _stats_worker(stats_queue: queue.Queue, stop_event: threading.Event):
    """Worker function that runs in a separate thread."""
    import psutil

    last_bytes_sent = 0
    last_bytes_recv = 0
    session_download_bytes = 0
    session_upload_bytes = 0
    last_time = time.time()

    # Initialize counters
    try:
        counters = psutil.net_io_counters()
        last_bytes_sent = counters.bytes_sent
        last_bytes_recv = counters.bytes_recv
    except Exception:
        pass

    first_sample = True
    while not stop_event.is_set():
        try:
            if first_sample:
                time.sleep(0.3)  # Fast initial sample for responsive first stats
                first_sample = False
            else:
                time.sleep(1.0)  # Regular collection interval

            if stop_event.is_set():
                break

            counters = psutil.net_io_counters()
            current_time = time.time()
            elapsed = current_time - last_time

            if elapsed > 0:
                delta_recv = max(0, counters.bytes_recv - last_bytes_recv)
                delta_sent = max(0, counters.bytes_sent - last_bytes_sent)
                session_download_bytes += delta_recv
                session_upload_bytes += delta_sent

                download_bps = delta_recv / elapsed
                upload_bps = delta_sent / elapsed
                total_bps = download_bps + upload_bps

                download_fmt = _format_speed(download_bps)
                upload_fmt = _format_speed(upload_bps)

                # Send stats to main thread (non-blocking)
                try:
                    # Clear old data if queue is full
                    while not stats_queue.empty():
                        try:
                            stats_queue.get_nowait()
                        except queue.Empty:
                            break

                    stats_queue.put_nowait(
                        {
                            "download_speed": download_fmt,
                            "upload_speed": upload_fmt,
                            "download_bps": download_bps,
                            "upload_bps": upload_bps,
                            "total_bps": total_bps,
                            "total_download": _format_bytes(session_download_bytes),
                            "total_upload": _format_bytes(session_upload_bytes),
                            "total_traffic": _format_bytes(session_download_bytes + session_upload_bytes),
                        }
                    )
                except queue.Full:
                    pass  # Queue full, skip this update

            last_bytes_sent = counters.bytes_sent
            last_bytes_recv = counters.bytes_recv
            last_time = current_time

        except Exception:
            time.sleep(1)


def _format_speed(bytes_per_sec: float) -> str:
    """Format bytes per second to human readable string (shared utility)."""
    from src.utils.formatting import format_speed

    return format_speed(bytes_per_sec)


def _format_bytes(num_bytes: float) -> str:
    """Format cumulative byte count to human readable string."""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            return f"{size:.0f} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return "0 B"


class NetworkStatsService:
    """Service to monitor network upload and download speeds using threading."""

    def __init__(self):
        self._thread: Optional[threading.Thread] = None
        self._queue: Optional[queue.Queue] = None
        self._stop_event: Optional[threading.Event] = None
        self._running = False
        self._lock = threading.Lock()  # Thread safety for start/stop

        # Cached stats (read from queue)
        self._cached_stats = {
            "download_speed": "0 B/s",
            "upload_speed": "0 B/s",
            "download_bps": 0.0,
            "upload_bps": 0.0,
            "total_bps": 0.0,
            "total_download": "0 B",
            "total_upload": "0 B",
            "total_traffic": "0 B",
        }

    def start(self):
        """Start monitoring network stats in a separate thread."""
        with self._lock:
            if self._running:
                return

            self._running = True
            self._queue = queue.Queue(maxsize=5)
            self._stop_event = threading.Event()

            self._thread = threading.Thread(
                target=_stats_worker,
                args=(self._queue, self._stop_event),
                daemon=True,
                name="NetworkStatsWorker",
            )
            self._thread.start()
            logger.debug("[NetworkStats] Started monitoring (Threading)")

    def stop(self):
        """Stop monitoring network stats and flush any pending metric buffers."""
        with self._lock:
            if not self._running:
                return

            self._running = False

            if self._stop_event:
                self._stop_event.set()

            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=2)
                if self._thread.is_alive():
                    logger.warning("[NetworkStats] Thread did not stop cleanly")

            self._thread = None
            self._queue = None
            self._stop_event = None

            # Flush the cached buffer so get_stats() returns zeros after a
            # disconnect instead of stale last-recorded speeds.
            self._cached_stats = {
                "download_speed": "0 B/s",
                "upload_speed": "0 B/s",
                "download_bps": 0.0,
                "upload_bps": 0.0,
                "total_bps": 0.0,
                "total_download": "0 B",
                "total_upload": "0 B",
                "total_traffic": "0 B",
            }
            logger.debug("[NetworkStats] Stopped monitoring")

    def get_stats(self) -> dict:
        """Get latest stats (non-blocking read from queue)."""
        if self._queue:
            try:
                # Read all available updates, keep the latest
                while not self._queue.empty():
                    self._cached_stats = self._queue.get_nowait()
            except queue.Empty:
                pass

        return self._cached_stats.copy()
