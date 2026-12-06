"""Build the XenRay Python backend sidecar executable for Tauri externalBin bundling."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BINARIES_DIR = PROJECT_ROOT / "src-tauri" / "binaries"


def get_target_triple() -> str:
    machine = platform.machine().lower()
    arch = "aarch64" if machine in ("arm64", "aarch64") else "x86_64"
    system = platform.system()
    if system == "Windows":
        return f"{arch}-pc-windows-msvc"
    if system == "Darwin":
        return f"{arch}-apple-darwin"
    return f"{arch}-unknown-linux-gnu"


def main() -> int:
    triple = get_target_triple()
    ext = ".exe" if platform.system() == "Windows" else ""
    target_name = f"xenray-backend-{triple}{ext}"
    BINARIES_DIR.mkdir(parents=True, exist_ok=True)

    dist_dir = PROJECT_ROOT / "dist" / "sidecar"
    build_dir = PROJECT_ROOT / "build" / "sidecar"
    dist_dir.mkdir(parents=True, exist_ok=True)
    build_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        f"xenray-backend-{triple}",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(build_dir),
        "--specpath",
        str(build_dir),
        "--hidden-import",
        "src.backend.main",
        "--hidden-import",
        "src.platform.windows",
        "--hidden-import",
        "src.platform.linux",
        "--hidden-import",
        "src.platform.macos",
        "--add-data",
        f"{PROJECT_ROOT / 'assets'}{os.pathsep}assets",
        str(PROJECT_ROOT / "src" / "backend" / "main.py"),
    ]

    print(f"[build_backend_sidecar] Building {target_name}...")
    subprocess.run(cmd, cwd=str(PROJECT_ROOT), check=True)

    built_bin = dist_dir / target_name
    dest_bin = BINARIES_DIR / target_name
    shutil.copy2(built_bin, dest_bin)
    print(f"[build_backend_sidecar] Sidecar written to {dest_bin}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
