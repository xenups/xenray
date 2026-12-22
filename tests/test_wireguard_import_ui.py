"""UI, clipboard, custom-client fallback, and file-drop import tests."""

from __future__ import annotations

import base64
from types import SimpleNamespace
from unittest.mock import MagicMock

import flet as ft
import pytest

from src.ui.components.servers.add_server_dialog import AddServerDialog, AddServerModalContainer
from src.ui.components.servers.server_list import ServerList
from src.ui.components.servers.server_list_drop import (
    MAX_WIREGUARD_CONF_BYTES,
    _is_custom_dropzone_client_available,
    wrap_with_dropzone_if_supported,
)

KEY_PRIV = base64.b64encode(b"\x11" * 32).decode("ascii")
KEY_PUB = base64.b64encode(b"\x22" * 32).decode("ascii")

VALID_WG_CONF = f"""[Interface]
PrivateKey = {KEY_PRIV}
Address = 10.10.0.2/32
DNS = 1.1.1.1

[Peer]
PublicKey = {KEY_PUB}
Endpoint = wg.example.com:51820
AllowedIPs = 0.0.0.0/0
"""


def _make_mock_app_context():
    ctx = MagicMock()
    saved_profiles = []

    def _save(name, config):
        pid = f"wg-{len(saved_profiles) + 1}"
        saved_profiles.append({"id": pid, "name": name, "config": config})
        return pid

    ctx.profiles.save.side_effect = _save
    ctx.profiles.load_all.return_value = []
    ctx.subscriptions.load_all.return_value = []
    ctx.load_chains.return_value = []
    ctx.settings.get_last_selected_profile_id.return_value = None
    ctx.settings.get_sort_mode.return_value = "name"
    return ctx, saved_profiles


@pytest.mark.parametrize("dialog_cls", [AddServerModalContainer, AddServerDialog])
def test_clipboard_import_valid_wireguard(dialog_cls):
    added = []
    closed = []
    modal = dialog_cls(
        on_server_added=lambda name, cfg: added.append((name, cfg)),
        on_subscription_added=lambda name, url: None,
        on_close=lambda: closed.append(True),
    )
    modal._content_input.value = VALID_WG_CONF
    modal._handle_add()

    assert len(added) == 1
    assert added[0][0] == "WireGuard (wg.example.com)"
    assert added[0][1]["outbounds"][0]["protocol"] == "wireguard"
    assert closed == [True]


def test_clipboard_import_invalid_and_incompatible_wireguard_shows_specific_error():
    added = []
    modal = AddServerModalContainer(
        on_server_added=lambda name, cfg: added.append((name, cfg)),
        on_subscription_added=lambda name, url: None,
        on_close=lambda: None,
    )
    modal._content_input.value = (
        "[Interface]\nPrivateKey = invalid\nAddress = 10.0.0.2/32\n"
        "[Peer]\nPublicKey = invalid\nEndpoint = a.com:51820"
    )
    modal._handle_add()
    assert added == []
    assert modal._content_input.error_text is not None
    assert "WireGuard" in modal._content_input.error_text

    # Valid WireGuard syntax without Endpoint -> explicit compatibility error
    modal._content_input.value = f"[Interface]\nPrivateKey = {KEY_PRIV}\n[Peer]\nPublicKey = {KEY_PUB}"
    modal._handle_add()
    assert added == []
    assert "Endpoint" in modal._content_input.error_text


def test_existing_vless_vmess_trojan_multilink_and_subscription_preserved():
    added = []
    subs = []
    modal = AddServerModalContainer(
        on_server_added=lambda name, cfg: added.append((name, cfg)),
        on_subscription_added=lambda name, url: subs.append((name, url)),
        on_close=lambda: None,
    )

    vmess_json = (
        b'{"v":"2","ps":"VMessNode","add":"1.1.1.1","port":"443",'
        b'"id":"11111111-1111-1111-1111-111111111111","aid":"0","net":"tcp"}'
    )
    vmess_b64 = base64.b64encode(vmess_json).decode()
    multi = "\n".join(
        [
            "vless://11111111-1111-1111-1111-111111111111@vless.example.com:443?security=none#VlessNode",
            f"vmess://{vmess_b64}",
            "trojan://secret@trojan.example.com:443#TrojanNode",
        ]
    )
    modal._content_input.value = multi
    modal._handle_add()
    assert [name for name, _ in added] == ["VlessNode", "VMessNode", "TrojanNode"]

    modal._content_input.value = "https://sub.example.com/feed"
    modal._handle_add()
    assert subs == [("Sub (sub.example.com)", "https://sub.example.com/feed")]


def test_file_drop_imports_profile_with_filename_and_triggers_inspection(monkeypatch, tmp_path):
    ctx, saved_profiles = _make_mock_app_context()
    toast = MagicMock()
    inspected = []
    monkeypatch.setattr(
        "src.ui.components.servers.server_list_actions.server_inspector.inspect",
        lambda profile: inspected.append(profile),
    )

    sl = ServerList(app_context=ctx, on_server_selected=lambda p: None, toast_manager=toast)
    sl._load_profiles(update_ui=False)

    conf_file = tmp_path / "office-nl.CONF"
    conf_file.write_text(VALID_WG_CONF, encoding="utf-8-sig")

    imported = sl.handle_dropped_files([SimpleNamespace(path=str(conf_file))])

    assert imported == ["office-nl"]
    assert len(saved_profiles) == 1
    assert saved_profiles[0]["name"] == "office-nl"
    assert saved_profiles[0]["config"]["outbounds"][0]["protocol"] == "wireguard"
    assert "wg-1" in sl._item_map
    assert len(inspected) == 1
    assert inspected[0]["id"] == "wg-1"
    toast.success.assert_called_once()


def test_file_drop_rejects_unsupported_unreadable_oversized_and_invalid(monkeypatch, tmp_path):
    ctx, saved_profiles = _make_mock_app_context()
    toast = MagicMock()
    inspected = []
    monkeypatch.setattr(
        "src.ui.components.servers.server_list_actions.server_inspector.inspect",
        lambda profile: inspected.append(profile),
    )

    sl = ServerList(app_context=ctx, on_server_selected=lambda p: None, toast_manager=toast)
    sl._load_profiles(update_ui=False)

    txt_file = tmp_path / "notes.txt"
    txt_file.write_text(VALID_WG_CONF, encoding="utf-8")

    missing_file = tmp_path / "missing.conf"

    oversized_file = tmp_path / "huge.conf"
    oversized_file.write_bytes(b"a" * (MAX_WIREGUARD_CONF_BYTES + 1))

    invalid_file = tmp_path / "broken.conf"
    invalid_file.write_text("[Interface]\nPrivateKey = bad\n", encoding="utf-8")

    imported = sl.handle_dropped_files(
        [
            SimpleNamespace(path=str(txt_file)),
            SimpleNamespace(path=str(missing_file)),
            SimpleNamespace(path=str(oversized_file)),
            SimpleNamespace(path=str(invalid_file)),
        ]
    )

    assert imported == []
    assert saved_profiles == []
    assert inspected == []
    assert toast.error.call_count == 4


def test_file_drop_multiple_files_imports_valid_and_reports_invalid(monkeypatch, tmp_path):
    ctx, saved_profiles = _make_mock_app_context()
    toast = MagicMock()
    inspected = []
    monkeypatch.setattr(
        "src.ui.components.servers.server_list_actions.server_inspector.inspect",
        lambda profile: inspected.append(profile),
    )

    sl = ServerList(app_context=ctx, on_server_selected=lambda p: None, toast_manager=toast)
    sl._load_profiles(update_ui=False)

    f1 = tmp_path / "peer-one.conf"
    f1.write_text(VALID_WG_CONF, encoding="utf-8")
    f2 = tmp_path / "peer-two.conf"
    f2.write_text(VALID_WG_CONF, encoding="utf-8")
    f3 = tmp_path / "bad.conf"
    f3.write_text("[Interface]\n", encoding="utf-8")

    imported = sl.handle_dropped_files(
        [SimpleNamespace(path=str(f1)), SimpleNamespace(path=str(f2)), SimpleNamespace(path=str(f3))]
    )

    assert imported == ["peer-one", "peer-two"]
    assert len(saved_profiles) == 2
    assert len(inspected) == 2
    toast.success.assert_called_once()
    toast.error.assert_called_once()


def test_custom_client_detection_requires_native_plugin_and_falls_back_cleanly(monkeypatch, tmp_path):
    # Setting FLET_VIEW_PATH alone without desktop_drop_plugin must NOT enable dropzone
    (tmp_path / "flet.exe").write_bytes(b"")
    monkeypatch.setenv("FLET_VIEW_PATH", str(tmp_path))
    monkeypatch.setenv("XENRAY_ENABLE_DROPZONE", "1")
    assert _is_custom_dropzone_client_available() is False

    inner = ft.Container()
    wrapped = wrap_with_dropzone_if_supported(
        inner,
        on_dropped=lambda e: None,
        on_entered=lambda e: None,
        on_exited=lambda e: None,
    )
    assert wrapped is inner
