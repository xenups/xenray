"""External .conf file drop handling for the ServerList component."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import flet as ft

from src.core.i18n import t
from src.core.logger import logger
from src.core.parsers.wireguard import WireguardParseError
from src.utils.link_parser import LinkParser

MAX_WIREGUARD_CONF_BYTES = 1024 * 1024  # 1 MiB safety limit


def _extract_file_path(file_item: Any) -> Optional[str]:
    """Extract a local filesystem path from a dropped file event item or path-like."""
    if isinstance(file_item, (str, os.PathLike)):
        return os.fspath(file_item)
    path = getattr(file_item, "path", None)
    if isinstance(path, str) and path.strip():
        return path
    return None


def _has_desktop_drop_plugin(client_dir: Path) -> bool:
    """Verify the actual native desktop_drop plugin artifact exists in a Flet client dir."""
    if not client_dir.is_dir():
        return False
    if sys.platform == "win32":
        return (client_dir / "desktop_drop_plugin.dll").is_file()
    if sys.platform == "darwin":
        return (client_dir / "Contents" / "Frameworks" / "desktop_drop.framework").exists() or (
            client_dir / "desktop_drop.framework"
        ).exists()
    return (client_dir / "lib" / "libdesktop_drop_plugin.so").is_file() or (
        client_dir / "libdesktop_drop_plugin.so"
    ).is_file()


def _is_custom_dropzone_client_available() -> bool:
    """Return True only when the active Flet client actually bundles the native desktop_drop plugin."""
    candidate_dirs: List[Path] = []
    build_windows = Path(os.getcwd()) / "build" / "windows"
    if build_windows.is_dir():
        candidate_dirs.append(build_windows)
    flet_view_path = os.environ.get("FLET_VIEW_PATH", "").strip()
    if flet_view_path:
        candidate_dirs.append(Path(flet_view_path))
    return any(_has_desktop_drop_plugin(d) for d in candidate_dirs)


def wrap_with_dropzone_if_supported(
    content: ft.Control,
    on_dropped,
    on_entered,
    on_exited,
) -> ft.Control:
    """Wrap content in flet_dropzone.Dropzone when the native client supports it."""
    if not _is_custom_dropzone_client_available():
        return content
    try:
        import flet_dropzone as ftd
    except ImportError:
        return content
    return ftd.Dropzone(
        content=content,
        on_dropped=on_dropped,
        on_entered=on_entered,
        on_exited=on_exited,
    )


class ServerListDropMixin:
    """Mixin providing .conf file-drop validation, overlay state, and profile import."""

    def _build_drop_overlay(self) -> ft.Container:
        """Build a non-intrusive drop-target overlay shown only during active file drag-over."""
        return ft.Container(
            visible=False,
            expand=True,
            bgcolor=ft.Colors.with_opacity(0.72, "#0F172A"),
            border=ft.Border.all(2.0, ft.Colors.with_opacity(0.75, "#A855F7")),
            border_radius=16,
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                controls=[
                    ft.Icon(ft.Icons.UPLOAD_FILE_ROUNDED, size=40, color="#A78BFA"),
                    ft.Text(
                        t("server_list.drop_conf_hint", default="Drop .conf file to import WireGuard"),
                        size=14,
                        weight=ft.FontWeight.W_500,
                        color=ft.Colors.WHITE,
                    ),
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=10,
                tight=True,
            ),
        )

    def _set_drop_overlay_visible(self, visible: bool) -> None:
        overlay = getattr(self, "_drop_overlay", None)
        if overlay is None or overlay.visible == visible:
            return
        overlay.visible = visible
        try:
            if getattr(overlay, "page", None):
                overlay.update()
        except Exception:
            pass

    def _on_drop_entered(self, e=None) -> None:
        self._set_drop_overlay_visible(True)

    def _on_drop_exited(self, e=None) -> None:
        self._set_drop_overlay_visible(False)

    def _on_files_dropped(self, e) -> None:
        self._set_drop_overlay_visible(False)
        files = getattr(e, "files", None) or []
        self.handle_dropped_files(files)

    def _notify_toast(self, level: str, message: str) -> None:
        toast = getattr(self, "_toast", None)
        if not toast:
            return
        fn = getattr(toast, level, None)
        if callable(fn):
            fn(message)

    def _read_and_parse_conf_file(self, file_path: str) -> Dict[str, Any]:
        """Validate, read, and parse a single .conf file without logging sensitive contents."""
        path_obj = Path(file_path)
        filename = path_obj.name or str(file_path)

        if path_obj.suffix.lower() != ".conf":
            raise ValueError(
                t("server_list.wg_unsupported_file", default="Unsupported file type: {name}", name=filename)
            )

        try:
            size = path_obj.stat().st_size
        except OSError as exc:
            raise OSError(
                t("server_list.wg_file_read_error", default="Could not read file: {name}", name=filename)
            ) from exc

        if size > MAX_WIREGUARD_CONF_BYTES:
            raise ValueError(
                t("server_list.wg_file_too_large", default="File is too large to import: {name}", name=filename)
            )

        try:
            raw_text = path_obj.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise OSError(
                t("server_list.wg_file_read_error", default="Could not read file: {name}", name=filename)
            ) from exc

        profile_name = path_obj.stem.strip() or "WireGuard"
        return LinkParser.parse_wireguard(raw_text, name=profile_name)

    def handle_dropped_files(self, files: Sequence[Any]) -> List[str]:
        """Import one or more dropped .conf files independently through the standard add path."""
        if not files:
            return []

        imported_names: List[str] = []
        errors: List[str] = []

        for item in files:
            file_path = _extract_file_path(item)
            if not file_path:
                errors.append(
                    t("server_list.wg_file_read_error", default="Could not read file: {name}", name="unknown")
                )
                continue

            filename = Path(file_path).name or file_path
            try:
                parsed = self._read_and_parse_conf_file(file_path)
            except WireguardParseError as exc:
                errors.append(
                    t(
                        "server_list.wg_invalid_config",
                        default="Invalid WireGuard config '{name}': {error}",
                        name=filename,
                        error=str(exc),
                    )
                )
                continue
            except (OSError, ValueError) as exc:
                errors.append(str(exc))
                continue

            self._handle_server_added(parsed["name"], parsed["config"])
            imported_names.append(parsed["name"])

        if len(imported_names) == 1:
            self._notify_toast(
                "success",
                t("server_list.wg_import_success", default="Imported WireGuard '{name}'", name=imported_names[0]),
            )
        elif len(imported_names) > 1:
            self._notify_toast(
                "success",
                t(
                    "server_list.wg_import_multi_success",
                    default="Imported {count} WireGuard profiles",
                    count=len(imported_names),
                ),
            )

        for err in errors:
            logger.warning(f"[ServerList] WireGuard file import rejected: {err}")
            self._notify_toast("error", err)

        return imported_names
