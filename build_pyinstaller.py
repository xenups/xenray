"""Cross-platform build script for creating executables with PyInstaller."""
import os
import platform
import shutil
import subprocess
import sys

# Ensure we're in the project root
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_ROOT)


def get_platform():
    """Detect the current platform."""
    system = platform.system()
    if system == "Windows":
        return "windows"
    elif system == "Darwin":
        return "macos"
    else:
        return "linux"


def get_icon_path():
    """Get platform-specific icon path."""
    current_platform = get_platform()

    if current_platform == "windows":
        icon_path = os.path.join(PROJECT_ROOT, "assets", "icon.ico")
        if os.path.exists(icon_path):
            # Copy to root for PyInstaller
            shutil.copy(icon_path, "icon.ico")
            return ["--icon=icon.ico"]
        else:
            print(f"WARNING: Windows icon not found at {icon_path}")
            return []

    elif current_platform == "macos":
        icon_path = os.path.join(PROJECT_ROOT, "assets", "icon.icns")
        if os.path.exists(icon_path):
            return [f"--icon={icon_path}"]
        else:
            print(f"WARNING: macOS icon not found at {icon_path}")
            print("You can create icon.icns from icon.ico using online converter or iconutil")
            return []

    return []


def get_executable_name():
    """Get platform-specific executable name."""
    current_platform = get_platform()

    if current_platform == "windows":
        return "XenRay.exe"
    else:
        return "XenRay"


def get_windivert_args():
    """--add-binary flags to bundle WinDivert.dll/.sys (SNI spoofing).

    pydivert ships `WinDivert64.dll` + `WinDivert64.sys` inside its own package
    directory, and at runtime resolves the DLL via ``os.path.dirname(__file__)``
    (pydivert/windivert_dll/__init__.py). PyInstaller does NOT auto-collect
    these package data files, so we bundle them explicitly into the onefile
    extraction dir so pydivert's __file__-relative DLL_PATH resolves.

    Windows-only (WinDivert is a Windows kernel driver). Guarded: if pydivert
    is not installed, return [] so a non-Windows / non-spoof build still works.
    """
    if get_platform() != "windows":
        return []
    try:
        import os as _os

        import pydivert

        pkg_dir = _os.path.dirname(pydivert.__file__)
        dll_dir = _os.path.join(pkg_dir, "windivert_dll")
        dll = _os.path.join(dll_dir, "WinDivert64.dll")
        sysf = _os.path.join(dll_dir, "WinDivert64.sys")
    except ImportError:
        return []
    args = []
    for p in (dll, sysf):
        if _os.path.exists(p):
            # dest = pydivert/windivert_dll/ so __file__-relative resolution works
            args.append(f"--add-binary={p};{_os.path.join('pydivert', 'windivert_dll')}")
    if args:
        print(f"[build] Bundling WinDivert for SNI spoofing: {args}")
    return args


def get_flet_desktop_args():
    """--add-data flag to bundle the Flet desktop client archive inside flet_desktop/app/.

    Without this bundled archive, `flet_desktop.ensure_client_cached()` attempts to
    download the Flet client from GitHub Releases via `urllib.request.urlopen()` on
    first launch, which crashes with SSL/network errors for users behind strict
    internet filtering or without prior `~/.flet/client` cache.
    """
    try:
        import flet_desktop
        import flet_desktop.version
    except ImportError as exc:
        print(f"\nERROR: flet_desktop is required for packaging: {exc}")
        sys.exit(1)

    artifact = flet_desktop.get_artifact_filename()
    ver = flet_desktop.version.version
    dest_dir = os.path.join("flet_desktop", "app")

    bundled = os.path.join(flet_desktop.get_package_bin_dir(), artifact)
    if os.path.isfile(bundled) and os.path.getsize(bundled) > 0:
        print(f"[build] Using pre-bundled Flet desktop client: {bundled}")
        return [f"--add-data={bundled}{os.pathsep}{dest_dir}"]

    cache_dir = os.path.join(PROJECT_ROOT, ".cache", "flet_desktop", ver)
    os.makedirs(cache_dir, exist_ok=True)
    staged_path = os.path.join(cache_dir, artifact)

    if not (os.path.isfile(staged_path) and os.path.getsize(staged_path) > 0):
        url = os.environ.get(
            "FLET_CLIENT_URL",
            f"https://github.com/flet-dev/flet/releases/download/v{ver}/{artifact}",
        )
        print(f"[build] Downloading Flet desktop client v{ver} ({artifact}) for offline bundling...")
        tmp_path = staged_path + ".tmp"
        try:
            import requests

            with requests.get(url, stream=True, timeout=(15, 120)) as resp:
                resp.raise_for_status()
                with open(tmp_path, "wb") as fh:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if chunk:
                            fh.write(chunk)
            if os.path.getsize(tmp_path) == 0:
                raise RuntimeError("Downloaded Flet desktop archive is empty")
            os.replace(tmp_path, staged_path)
            print(f"[build] Staged Flet desktop client at {staged_path} ({os.path.getsize(staged_path):,} bytes)")
        except Exception as download_err:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            # Fallback for offline local builds: archive an already-cached ~/.flet/client dir
            if artifact.endswith(".zip"):
                import zipfile
                from pathlib import Path

                flavor = "light" if get_platform() == "linux" else "full"
                local_client = Path.home() / ".flet" / "client" / f"flet-desktop-{flavor}-{ver}"
                if local_client.is_dir():
                    print(f"[build] Download failed ({download_err}); archiving local cache {local_client}...")
                    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                        for root, _, files in os.walk(local_client):
                            for fname in files:
                                if fname == ".last-used":
                                    continue
                                full_path = os.path.join(root, fname)
                                rel_path = os.path.relpath(full_path, local_client)
                                zf.write(full_path, rel_path)
                    os.replace(tmp_path, staged_path)
                else:
                    print(f"\nERROR: Failed to download Flet desktop client ({download_err}) and no local cache found.")
                    sys.exit(1)
            else:
                print(f"\nERROR: Failed to download Flet desktop client ({download_err}).")
                sys.exit(1)
    else:
        print(f"[build] Using cached Flet desktop client: {staged_path}")

    return [f"--add-data={staged_path}{os.pathsep}{dest_dir}"]


def get_platform_specific_args():
    """Get platform-specific PyInstaller arguments."""
    current_platform = get_platform()
    args = []

    if current_platform == "macos":
        # macOS-specific options
        args.extend(
            [
                "--osx-bundle-identifier=com.xenray.vpn",
                # Uncomment below for code signing (requires Developer ID)
                # "--codesign-identity=Developer ID Application: Your Name (TEAM_ID)",
            ]
        )

    return args


def copy_resources_selective(src, dst, patterns_to_include=None):
    """Copy resources selectively to reduce memory usage during copy."""
    if not os.path.exists(src):
        return False

    if patterns_to_include is None:
        # Copy everything
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        # Selective copy
        os.makedirs(dst, exist_ok=True)
        for root, dirs, files in os.walk(src):
            # Calculate relative path
            rel_path = os.path.relpath(root, src)
            target_dir = os.path.join(dst, rel_path) if rel_path != "." else dst

            # Create target directory
            os.makedirs(target_dir, exist_ok=True)

            # Copy files matching patterns
            for file in files:
                if any(file.endswith(pattern) or pattern == "*" for pattern in patterns_to_include):
                    src_file = os.path.join(root, file)
                    dst_file = os.path.join(target_dir, file)
                    shutil.copy2(src_file, dst_file)

    return True


def ensure_xray_parser_built():
    """Ensure xray-parser CLI binary is compiled in bin/ before packaging."""
    system = platform.system()
    binary_name = "xray-parser.exe" if system == "Windows" else "xray-parser"
    bin_target = os.path.join(PROJECT_ROOT, "bin", binary_name)
    tools_dir = os.path.join(PROJECT_ROOT, "tools", "xray-parser")

    if os.path.exists(bin_target):
        return

    if shutil.which("go") and os.path.exists(tools_dir):
        print(f"\nCompiling {binary_name} from {tools_dir}...")
        os.makedirs(os.path.join(PROJECT_ROOT, "bin"), exist_ok=True)
        res = subprocess.run(
            ["go", "build", "-ldflags=-s -w", "-o", bin_target, "."],
            cwd=tools_dir,
        )
        if res.returncode == 0:
            print(f"Successfully compiled {binary_name}")
        else:
            print(f"ERROR: Failed to compile {binary_name} (exit code: {res.returncode})")
            sys.exit(res.returncode or 1)
    else:
        print(f"NOTICE: Go toolchain not found; skipping automatic compilation of {binary_name}")


def ensure_core_binaries():
    """Ensure required core binaries exist and match pinned versions before packaging.

    Guarantees a clean checkout never silently packages without the core executable
    or packages an obsolete/mismatched version.
    """
    system = platform.system()
    if system != "Windows":
        return

    from src.core.constants import XRAY_VERSION

    xray_exe = os.path.join(PROJECT_ROOT, "bin", "xray.exe")
    if not os.path.exists(xray_exe):
        print("\n[build] bin/xray.exe missing. Attempting to stage via download_binaries...")
        try:
            import scripts.download_binaries as downloader

            ret = downloader.main(["--arch", "64"])
            if ret != 0:
                print("\nERROR: Failed to download and stage core binaries for packaging!")
                sys.exit(1)
        except Exception as e:
            print(f"\nERROR: Could not automatically acquire core binaries: {e}")
            print(f"Please run 'python scripts/download_binaries.py' to stage Xray v{XRAY_VERSION}")
            sys.exit(1)

    # Require bin/xray.exe to exist
    if not os.path.exists(xray_exe):
        print("\nERROR: bin/xray.exe missing after staging attempt!")
        print(f"Please run 'python scripts/download_binaries.py' to stage Xray v{XRAY_VERSION}")
        sys.exit(1)

    # Require essential Xray assets
    for asset in ["geoip.dat", "geosite.dat"]:
        asset_path = os.path.join(PROJECT_ROOT, "bin", asset)
        if not os.path.exists(asset_path):
            print(f"\nERROR: Required Xray asset '{asset}' missing from bin/ directory!")
            sys.exit(1)

    # Verify staged binary version strictly fail-closed
    try:
        out = subprocess.check_output([xray_exe, "version"], text=True, stderr=subprocess.STDOUT)
        if not out or XRAY_VERSION not in out:
            print(
                f"\nERROR: Staged xray binary version mismatch! Expected '{XRAY_VERSION}', got:\n"
                f"{out.strip() if out else '(empty output)'}"
            )
            print("Packaging aborted to prevent bundling stale or incorrect core binary.")
            sys.exit(1)
        print(f"[build] Verified staged Xray version matches pinned constant: v{XRAY_VERSION}")
    except subprocess.CalledProcessError as e:
        print(f"\nERROR: Staged xray.exe failed version verification command (exit code {e.returncode}):\n{e.output}")
        print("Packaging aborted due to unexecutable or corrupted Xray binary.")
        sys.exit(1)
    except Exception as e:
        print(f"\nERROR: Could not execute staged xray.exe for version verification: {e}")
        print("Packaging aborted to prevent bundling unverified core binary.")
        sys.exit(1)


def main():
    current_platform = get_platform()

    print("=" * 60)
    print(f"Building XenRay for {current_platform.upper()} with PyInstaller...")
    print("=" * 60)

    # Ensure auxiliary CLI binaries and core engines are built/staged before packaging
    ensure_core_binaries()
    ensure_xray_parser_built()

    # Get icon
    icon_option = get_icon_path()

    # Clean previous builds (reduces RAM by clearing old caches)
    print("\nCleaning previous builds...")
    shutil.rmtree("build", ignore_errors=True)
    shutil.rmtree("dist", ignore_errors=True)

    # Base command with optimizations
    cmd = [
        sys.executable,  # Use current Python interpreter
        "-m",
        "PyInstaller",  # Run PyInstaller as a module
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--clean",  # Clean PyInstaller cache before build (reduces RAM)
        "--name=XenRay",
        # Exclude large unused modules (reduces memory footprint)
        "--exclude-module=tkinter",
        "--exclude-module=_tkinter",
        "--exclude-module=tcl",
        "--exclude-module=tk",
        "--exclude-module=matplotlib",
        "--exclude-module=numpy",
        "--exclude-module=scipy",
        "--exclude-module=pandas",
        "--exclude-module=IPython",
        "--exclude-module=jupyter",
        "--exclude-module=notebook",
        "--exclude-module=pytest",
        "--exclude-module=unittest",
        "--exclude-module=test",
        # Core dependencies only (minimal set to reduce RAM)
        "--hidden-import=requests",
        "--hidden-import=certifi",
        "--collect-data=certifi",
        "--hidden-import=loguru",
        "--hidden-import=pystray",
        "--hidden-import=PIL",
        "--hidden-import=psutil",
        # Dependency Injector essentials
        "--hidden-import=dependency_injector",
        "--hidden-import=dependency_injector.errors",
        "--hidden-import=dependency_injector.containers",
        "--hidden-import=dependency_injector.providers",
        "--hidden-import=dependency_injector.wiring",
        # Other core deps
        "--hidden-import=msgpack",
        "--hidden-import=zstandard",
        "--hidden-import=dotenv",
        "--hidden-import=cryptography",
        "--hidden-import=pycountry",
        # Main script
        "src/main.py",
        # Custom hooks (handles flet, DI string imports, etc.)
        # This hook will handle dynamic imports from DI container
        f"--additional-hooks-dir={os.path.join(PROJECT_ROOT, 'hooks')}",
        # Use --add-data for assets (more efficient than post-build copy)
        f"--add-data={'assets;assets' if current_platform == 'windows' else 'assets:assets'}",
    ]

    # Bundle WinDivert (.dll/.sys) for SNI spoofing (Windows, pydivert present)
    cmd.extend(get_windivert_args())

    # Bundle Flet desktop client archive so first launch never needs GitHub download
    cmd.extend(get_flet_desktop_args())

    # Add icon
    cmd.extend(icon_option)

    # Add platform-specific args
    cmd.extend(get_platform_specific_args())

    print("\nRunning PyInstaller with optimized settings...")
    print(f"Command: {' '.join(cmd[:5])}...")
    result = subprocess.run(cmd, cwd=PROJECT_ROOT)

    executable_name = get_executable_name()
    if current_platform == "macos":
        expected_output = os.path.join(PROJECT_ROOT, "dist", "XenRay.app")
    else:
        expected_output = os.path.join(PROJECT_ROOT, "dist", executable_name)

    if result.returncode == 0:
        if not os.path.exists(expected_output):
            print(f"\nERROR: PyInstaller returned 0, but expected output was not created at {expected_output}!")
            sys.exit(1)

        if current_platform != "macos":
            output_size = os.path.getsize(expected_output)
            if output_size == 0:
                print(f"\nERROR: Generated binary {expected_output} is empty (0 bytes)!")
                sys.exit(1)
            print(f"\nVerified binary artifact: {expected_output} ({output_size:,} bytes)")

        print("\n" + "=" * 60)
        print("BUILD SUCCESSFUL!")

        if current_platform == "macos":
            print(f"Application Bundle: dist/XenRay.app")  # noqa: F541
            print(f"Executable: dist/XenRay.app/Contents/MacOS/{executable_name}")

            # Copy external resources to macOS app bundle
            print("\nCopying external resources to app bundle...")

            bundle_resources = os.path.join(PROJECT_ROOT, "dist", "XenRay.app", "Contents", "MacOS")

            # Copy bin folder only (binaries)
            bin_src = os.path.join(PROJECT_ROOT, "bin")
            bin_dst = os.path.join(bundle_resources, "bin")
            if os.path.exists(bin_src):
                shutil.copytree(bin_src, bin_dst, dirs_exist_ok=True)
                print("Copied bin to app bundle")

                # Make binaries executable
                for root, dirs, files in os.walk(bin_dst):
                    for file in files:
                        file_path = os.path.join(root, file)
                        os.chmod(file_path, 0o755)
                print("Set executable permissions on binaries")

        else:
            print(f"Executable: dist/{executable_name}")

            # Copy external resources with selective patterns
            print("\nCopying external resources...")

            # Copy bin folder (Xray, Singbox binaries)
            bin_src = os.path.join(PROJECT_ROOT, "bin")
            bin_dst = os.path.join(PROJECT_ROOT, "dist", "bin")
            if os.path.exists(bin_src):
                # Copy only executable files to reduce memory
                copy_resources_selective(bin_src, bin_dst, ["*"])
                print("Copied bin to dist/")

            # Copy scripts folder (for updater) - selective copy
            scripts_src = os.path.join(PROJECT_ROOT, "scripts")
            scripts_dst = os.path.join(PROJECT_ROOT, "dist", "scripts")
            if os.path.exists(scripts_src):
                # Only copy .ps1 and .sh files
                copy_resources_selective(scripts_src, scripts_dst, [".ps1", ".sh", ".bat"])
                print("Copied scripts to dist/")

        print("=" * 60)

        if current_platform == "macos":
            print("\nmacOS Next Steps:")
            print("1. Test the app: open dist/XenRay.app")
            print("2. For distribution, sign the app:")
            print("   codesign --deep --force --sign 'Developer ID Application' dist/XenRay.app")
            print("3. Create DMG: run scripts/create_dmg.sh")

    else:
        print("\nBUILD FAILED!")
        sys.exit(1)


if __name__ == "__main__":
    main()
