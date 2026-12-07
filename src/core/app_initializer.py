"""Application environment, SSL, icon, and logging initialization."""

from __future__ import annotations

import os
import sys

from src.core.constants import EARLY_LOG_FILE
from src.core.settings import Settings
from src.platform.factory import get_process_adapter


class AppInitializer:
    """Handles OS-level process grouping, asset resolution, and logging startup."""

    @staticmethod
    def setup_windows_process_grouping() -> None:
        """Register AppUserModelID and process flags for OS process grouping."""
        get_process_adapter().initialize_environment()

    @staticmethod
    def configure_ssl_certificates() -> None:
        """Ensure SSL_CERT_FILE and REQUESTS_CA_BUNDLE point to certifi's CA bundle if unset."""
        try:
            import certifi

            ca_bundle = certifi.where()
            if ca_bundle and os.path.exists(ca_bundle):
                os.environ.setdefault("SSL_CERT_FILE", ca_bundle)
                os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_bundle)
        except Exception:
            pass

    @staticmethod
    def get_absolute_icon_path() -> str:
        """Returns absolute path to assets/icon.ico for dev and PyInstaller execution."""
        if hasattr(sys, "_MEIPASS"):
            base_path = sys._MEIPASS
        else:
            base_path = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

        icon_path = os.path.join(base_path, "assets", "icon.ico")
        return os.path.abspath(icon_path)

    @staticmethod
    def initialize_filesystem_and_logging() -> None:
        """Create temporary directories, log files, and early logger setup."""
        Settings.create_temp_directories()
        Settings.create_log_files()
        Settings.setup_logging(EARLY_LOG_FILE)
