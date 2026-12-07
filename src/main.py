"""Main application entry point (CLI and Python backend sidecar)."""

from __future__ import annotations

import os
import sys

from src.core.app_initializer import AppInitializer
from src.core.logger import logger

AppInitializer.setup_windows_process_grouping()
AppInitializer.configure_ssl_certificates()


def get_absolute_icon_path() -> str:
    """Returns absolute path to assets/icon.ico regardless of dev or PyInstaller execution."""
    return AppInitializer.get_absolute_icon_path()


def resolve_asset_path(relative_path: str) -> str:
    """Resolves absolute path to asset files for dev and compiled PyInstaller executable."""
    return (
        get_absolute_icon_path()
        if relative_path.endswith("icon.ico")
        else (os.path.join(sys._MEIPASS, relative_path) if hasattr(sys, "_MEIPASS") else os.path.abspath(relative_path))
    )


def run() -> None:
    """Entry point for poetry script - routes to CLI or headless backend sidecar."""
    logger.info(f"[Startup] XenRay starting, argv={sys.argv}, cwd={os.getcwd()}")

    if len(sys.argv) > 1:
        os.environ["XENRAY_SKIP_I18N"] = "1"
        from src.cli import main as cli_main

        cli_main()
        return

    from src.backend.main import main as backend_main

    raise SystemExit(backend_main())


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    run()
