"""Tests for the XenRay Python backend sidecar IPC protocol and dispatcher."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from unittest.mock import MagicMock

import pytest

from src.backend.commands import register_all_commands
from src.backend.dispatcher import CommandDispatcher
from src.backend.protocol import (
    ERR_INVALID_JSON,
    ERR_INVALID_REQUEST,
    ERR_UNKNOWN_METHOD,
    ERR_UNSUPPORTED_VERSION,
    PROTOCOL_VERSION,
    ProtocolWriter,
    redact_secrets,
)
from src.backend.runtime import BackendRuntime
from src.core.app_context import AppContext
from src.core.profile_resolver import ProfileResolver
from src.repositories import (
    ChainRepository,
    ConfigFileLoader,
    DNSRepository,
    ProfileRepository,
    RecentFilesRepository,
    RoutingRepository,
    SettingsRepository,
    SubscriptionRepository,
)


def _create_isolated_app_context(tmp_path) -> AppContext:
    config_dir = str(tmp_path / "config")
    os.makedirs(config_dir, exist_ok=True)
    profiles = ProfileRepository(config_dir)
    subscriptions = SubscriptionRepository(config_dir)
    chains = ChainRepository(config_dir)
    return AppContext(
        config_dir=config_dir,
        profiles=profiles,
        subscriptions=subscriptions,
        chains=chains,
        settings=SettingsRepository(config_dir),
        routing=RoutingRepository(config_dir),
        dns=DNSRepository(config_dir),
        recent_files=RecentFilesRepository(),
        config_loader=ConfigFileLoader(),
        profile_resolver=ProfileResolver(profiles, subscriptions, chains),
    )


@pytest.fixture
def ipc_harness(tmp_path):
    stream = io.StringIO()
    writer = ProtocolWriter(stream=stream)
    ctx = _create_isolated_app_context(tmp_path)

    conn_mgr = MagicMock()
    conn_mgr.is_connected.return_value = False
    conn_mgr.get_current_connection.return_value = None

    net_stats = MagicMock()
    net_stats.get_stats.return_value = {
        "download_speed": "0 B/s",
        "upload_speed": "0 B/s",
        "total_bps": 0,
    }

    runtime = BackendRuntime(
        writer=writer,
        app_context=ctx,
        connection_manager=conn_mgr,
        network_stats=net_stats,
    )
    dispatcher = CommandDispatcher(runtime=runtime, writer=writer)
    register_all_commands(dispatcher)

    def read_messages():
        lines = [line.strip() for line in stream.getvalue().splitlines() if line.strip()]
        return [json.loads(line) for line in lines]

    return dispatcher, runtime, read_messages


def test_secret_redaction():
    raw = 'Failed on vless://secret-uuid@1.2.3.4:443?type=ws#node and {"password":"my-secret"}'
    redacted = redact_secrets(raw)
    assert "secret-uuid" not in redacted
    assert "my-secret" not in redacted
    assert "vless://[REDACTED]" in redacted


def test_malformed_json_returns_error(ipc_harness):
    dispatcher, _, read_messages = ipc_harness
    dispatcher.handle_line("{not valid json")
    msgs = read_messages()
    assert len(msgs) == 1
    assert msgs[0]["success"] is False
    assert msgs[0]["error"]["code"] == ERR_INVALID_JSON


def test_unsupported_version_returns_error(ipc_harness):
    dispatcher, _, read_messages = ipc_harness
    dispatcher.handle_line(
        json.dumps({"version": 99, "id": "req-1", "type": "request", "method": "application.get_status", "payload": {}})
    )
    msgs = read_messages()
    assert msgs[0]["id"] == "req-1"
    assert msgs[0]["success"] is False
    assert msgs[0]["error"]["code"] == ERR_UNSUPPORTED_VERSION


def test_unknown_method_returns_error(ipc_harness):
    dispatcher, _, read_messages = ipc_harness
    dispatcher.handle_line(
        json.dumps({"version": PROTOCOL_VERSION, "id": "req-2", "type": "request", "method": "nope.missing", "payload": {}})
    )
    msgs = read_messages()
    assert msgs[0]["id"] == "req-2"
    assert msgs[0]["success"] is False
    assert msgs[0]["error"]["code"] == ERR_UNKNOWN_METHOD


def test_invalid_request_envelope(ipc_harness):
    dispatcher, _, read_messages = ipc_harness
    dispatcher.handle_line(json.dumps([1, 2, 3]))
    msgs = read_messages()
    assert msgs[0]["success"] is False
    assert msgs[0]["error"]["code"] == ERR_INVALID_REQUEST


def test_valid_settings_and_profiles_roundtrip(ipc_harness):
    dispatcher, _, read_messages = ipc_harness
    dispatcher.handle_line(
        json.dumps(
            {
                "version": PROTOCOL_VERSION,
                "id": "req-settings-1",
                "type": "request",
                "method": "settings.update",
                "payload": {"proxy_port": 10809, "language": "fa"},
            }
        )
    )
    dispatcher.handle_line(
        json.dumps(
            {
                "version": PROTOCOL_VERSION,
                "id": "req-profiles-add",
                "type": "request",
                "method": "profiles.add",
                "payload": {
                    "name": "Test Node",
                    "config": {"outbounds": [{"protocol": "freedom"}]},
                },
            }
        )
    )
    dispatcher.handle_line(
        json.dumps(
            {
                "version": PROTOCOL_VERSION,
                "id": "req-profiles-list",
                "type": "request",
                "method": "profiles.list",
                "payload": {},
            }
        )
    )

    msgs = read_messages()
    assert len(msgs) == 3
    assert msgs[0]["id"] == "req-settings-1"
    assert msgs[0]["success"] is True
    assert msgs[0]["payload"]["settings"]["proxy_port"] == 10809
    assert msgs[0]["payload"]["settings"]["language"] == "fa"

    assert msgs[1]["id"] == "req-profiles-add"
    assert msgs[1]["success"] is True
    assert msgs[1]["payload"]["profile"]["name"] == "Test Node"

    assert msgs[2]["id"] == "req-profiles-list"
    assert msgs[2]["success"] is True
    assert len(msgs[2]["payload"]["profiles"]) == 1


def test_connection_event_forwarding_and_shutdown(ipc_harness):
    dispatcher, runtime, read_messages = ipc_harness
    runtime._on_connection_event("connected", {"connected_at": 12345.0})
    dispatcher.handle_line(
        json.dumps({"version": PROTOCOL_VERSION, "id": "req-exit", "type": "request", "method": "application.shutdown", "payload": {}})
    )
    msgs = read_messages()
    assert msgs[0]["type"] == "event"
    assert msgs[0]["name"] == "connection.state_changed"
    assert msgs[0]["payload"]["state"] == "connected"

    assert msgs[1]["type"] == "response"
    assert msgs[1]["id"] == "req-exit"
    assert msgs[1]["success"] is True
    assert runtime.shutdown_event.is_set() is True


def test_real_subprocess_handshake_and_shutdown(tmp_path):
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = os.environ.copy()
    env["TEMP"] = str(tmp_path)
    env["TMP"] = str(tmp_path)
    env["USERPROFILE"] = str(tmp_path)
    env["HOME"] = str(tmp_path)
    proc = subprocess.Popen(
        [sys.executable, "-u", "-m", "src.backend.main"],
        cwd=repo_root,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        ready_line = proc.stdout.readline()
        ready = json.loads(ready_line)
        assert ready["version"] == PROTOCOL_VERSION
        assert ready["type"] == "event"
        assert ready["name"] == "backend.ready"

        proc.stdin.write(
            json.dumps(
                {
                    "version": PROTOCOL_VERSION,
                    "id": "sub-1",
                    "type": "request",
                    "method": "application.get_status",
                    "payload": {},
                }
            )
            + "\n"
        )
        proc.stdin.flush()

        resp_line = proc.stdout.readline()
        resp = json.loads(resp_line)
        assert resp["id"] == "sub-1"
        assert resp["success"] is True
        assert "version" in resp["payload"]

        proc.stdin.write(
            json.dumps(
                {
                    "version": PROTOCOL_VERSION,
                    "id": "sub-exit",
                    "type": "request",
                    "method": "application.shutdown",
                    "payload": {},
                }
            )
            + "\n"
        )
        proc.stdin.flush()
        proc.wait(timeout=10)
        assert proc.returncode == 0
    finally:
        if proc.poll() is None:
            proc.kill()


def test_all_ui_commands_smoke(ipc_harness, monkeypatch):
    """Exercise every UI-facing backend command except connection.connect/disconnect."""
    dispatcher, runtime, read_messages = ipc_harness

    def call(method: str, payload: dict | None = None) -> dict:
        req_id = f"req-{method}-{len(read_messages())}"
        dispatcher.handle_line(
            json.dumps(
                {
                    "version": PROTOCOL_VERSION,
                    "id": req_id,
                    "type": "request",
                    "method": method,
                    "payload": payload or {},
                }
            )
        )
        responses = [m for m in read_messages() if m.get("type") == "response" and m.get("id") == req_id]
        assert responses, f"No response for {method}"
        resp = responses[-1]
        assert resp["success"] is True, f"{method} failed: {resp.get('error')}"
        return resp["payload"]

    # Application & translations
    status = call("application.get_status")
    assert "version" in status
    tr_fa = call("application.get_translations", {"language": "fa"})
    assert tr_fa["language"] == "fa"
    assert isinstance(tr_fa["translations"], dict) and len(tr_fa["translations"]) > 0

    # Settings
    s = call("settings.get")["settings"]
    assert "proxy_port" in s
    s_upd = call(
        "settings.update",
        {
            "proxy_port": 10810,
            "http_port": 10811,
            "connection_mode": "proxy",
            "tun_engine": "xray",
            "direct_country": "ir",
            "language": "en",
            "auto_reconnect_enabled": True,
            "remember_close_choice": False,
        },
    )["settings"]
    assert s_upd["proxy_port"] == 10810
    assert s_upd["direct_country"] == "ir"

    # Profiles (add, list, get, select, inspect, ping_all, remove)
    p1 = call(
        "profiles.add",
        {
            "name": "Node 1",
            "config": {"outbounds": [{"protocol": "vless", "settings": {"vnext": [{"address": "1.2.3.4", "port": 443}]}}]},
        },
    )["profile"]
    p2 = call(
        "profiles.add",
        {
            "name": "Node 2",
            "config": {"outbounds": [{"protocol": "vmess", "settings": {"vnext": [{"address": "5.6.7.8", "port": 443}]}}]},
        },
    )["profile"]
    plist = call("profiles.list")
    assert len(plist["profiles"]) == 2
    assert plist["profiles"][0]["protocol"] == "vless"
    assert plist["profiles"][0]["server"] == "1.2.3.4"
    assert plist["profiles"][0]["port"] == 443
    assert call("profiles.get", {"profile_id": p1["id"]})["profile"]["id"] == p1["id"]
    assert call("profiles.select", {"profile_id": p1["id"]})["selected_profile_id"] == p1["id"]
    inspected = call("profiles.inspect", {"profile_id": p1["id"]})
    assert "details" in inspected
    shared = call("profiles.share", {"profile_id": p1["id"]})
    assert shared["link"]

    # Chains
    chain = call("chains.create", {"name": "Test Chain", "profile_ids": [p1["id"], p2["id"]]})["chain"]
    assert len(call("chains.list")["chains"]) == 1
    call("chains.update", {"chain_id": chain["id"], "name": "Renamed Chain"})
    call("chains.remove", {"chain_id": chain["id"]})
    call("profiles.remove", {"profile_id": p1["id"]})
    call("profiles.remove", {"profile_id": p2["id"]})

    # Subscriptions
    assert isinstance(call("subscriptions.list")["subscriptions"], list)

    # Routing & DNS
    routing = call("routing.get")
    assert "rules" in routing and "toggles" in routing
    call("routing.update", {"toggles": {"bypass_lan": True}, "rules": {"direct": ["domain:example.com"], "proxy": [], "block": []}})

    dns = call("dns.get")
    assert "servers" in dns
    call("dns.update", {"servers": [{"address": "1.1.1.1", "protocol": "udp", "domains": []}]})

    # LAN & SNI (without starting WinDivert)
    lan = call("lan.get_status")
    assert "socks_port" in lan
    call("lan.enable")
    call("lan.disable")
    sni = call("sni.get_status")
    assert "fake_sni" in sni
    call("sni.update", {"fake_sni": "speedtest.net", "connect_port": 443})

    # Statistics & Logs
    assert "stats" in call("statistics.get")
    assert call("statistics.subscribe", {"subscribed": True})["subscribed"] is True
    assert call("statistics.subscribe", {"subscribed": False})["subscribed"] is False
    assert "app_logs" in call("logs.read", {"source": "all", "limit": 50})
    assert call("logs.clear")["cleared"] is True

    # Updates check (mocked HTTP so offline CI works, while exercising real VersionChecker constructors & unpacking)
    class _FakeResp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    def _fake_get(url, *args, **kwargs):
        if "SagerNet/sing-box" in url or "XTLS/Xray-core" in url:
            return _FakeResp([{"tag_name": "v99.0.0", "prerelease": False}])
        return _FakeResp({"tag_name": "v99.0.0", "body": "notes", "assets": []})

    monkeypatch.setattr("requests.get", _fake_get)
    upd = call("updates.check", {"target": "all"})
    assert upd["app"]["latest_version"] == "99.0.0" or upd["app"]["latest_version"] is not None
    assert "xray" in upd and upd["xray"]["latest_version"] == "99.0.0"
    assert "singbox" in upd and upd["singbox"]["latest_version"] == "99.0.0"

    # VPN connect without Administrator privileges must fail with ERR_ADMIN_REQUIRED
    p_vpn = call(
        "profiles.add",
        {"name": "VPN Node", "config": {"outbounds": [{"protocol": "freedom"}]}},
    )["profile"]
    monkeypatch.setattr("src.backend.commands.connection.NetworkUtils.check_internet_connection", lambda: True)
    proc_adapter_mock = type("Proc", (), {"is_elevated": staticmethod(lambda: False)})()
    monkeypatch.setattr("src.backend.commands.connection.get_process_adapter", lambda: proc_adapter_mock)
    req_vpn = "req-vpn-admin"
    dispatcher.handle_line(
        json.dumps(
            {
                "version": PROTOCOL_VERSION,
                "id": req_vpn,
                "type": "request",
                "method": "connection.connect",
                "payload": {"profile_id": p_vpn["id"], "mode": "vpn"},
            }
        )
    )
    vpn_resp = [m for m in read_messages() if m.get("type") == "response" and m.get("id") == req_vpn][-1]
    assert vpn_resp["success"] is False
    assert vpn_resp["error"]["code"] == "ERR_ADMIN_REQUIRED"
