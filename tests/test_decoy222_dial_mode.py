"""Regression tests for transparent native Xray-core dialMode (Decoy222 / OOB / TTL)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.core.parsers.trojan import TrojanParser
from src.core.parsers.vless import VlessParser
from src.utils.link_parser import LinkParser
from src.platform.constants import XRAY_CORE_DOWNLOAD_BASE_URL, XRAY_GITHUB_RELEASES_API_URL
from src.repositories.settings_repository import SettingsRepository
from src.services.core_engines.xray_config_processor import XrayConfigProcessor
from src.services.core_engines.xray_service import XrayService
from src.services.sni_spoof.dial_mode import (
    DIAL_MODE_PRESETS,
    is_decoy222_supported,
    is_oob_ttl_supported,
    parse_dial_mode,
    validate_config_dial_modes,
    validate_dial_mode,
    validate_outbound_compatibility,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _make_sample_config(dial_mode: str | None = None, extra_sockopt: dict | None = None):
    sockopt: dict = {}
    if extra_sockopt:
        sockopt.update(extra_sockopt)
    if dial_mode is not None:
        sockopt["dialMode"] = dial_mode

    stream: dict = {
        "network": "tcp",
        "security": "tls",
        "tlsSettings": {"serverName": "example.com"},
    }
    if sockopt:
        stream["sockopt"] = sockopt

    return {
        "inbounds": [{"tag": "socks-in", "protocol": "socks", "port": 10805}],
        "outbounds": [
            {
                "tag": "proxy",
                "protocol": "vless",
                "settings": {
                    "address": "1.1.1.1",
                    "port": 443,
                    "id": "00000000-0000-0000-0000-000000000001",
                    "encryption": "none",
                },
                "streamSettings": stream,
            },
            {"tag": "direct", "protocol": "freedom"},
            {"tag": "block", "protocol": "blackhole"},
        ],
    }


def _make_processor(tmp_path: Path, sni_spoof_enabled: bool = False) -> tuple[XrayConfigProcessor, SettingsRepository]:
    repo = SettingsRepository(str(tmp_path))
    repo.set_sni_spoof_enabled(sni_spoof_enabled)
    dns_mock = MagicMock()
    dns_mock.load.return_value = {}
    routing_mock = MagicMock()
    routing_mock.load_rules.return_value = {}
    routing_mock.load_toggles.return_value = {}
    app_ctx = SimpleNamespace(settings=repo, dns=dns_mock, routing=routing_mock)
    return XrayConfigProcessor(app_ctx), repo


class TestDialModeParserAndPlatformRules:
    def test_exact_reference_presets_valid(self):
        assert DIAL_MODE_PRESETS == (
            "oob.0",
            "oob.0,0",
            "ttl.10",
            "Decoy222.auto.chatgpt.com",
        )
        for preset in DIAL_MODE_PRESETS:
            parsed, err = parse_dial_mode(preset)
            assert err is None, f"Preset {preset!r} failed: {err}"
            assert parsed is not None

    @pytest.mark.parametrize(
        "invalid_mode",
        [
            "",
            " oob.0",
            "oob.0\n",
            "OOB.0",
            "Decoy222",
            "Decoy222.auto",
            "Decoy222.0.a.com",
            "Decoy222.256.a.com",
            "Decoy222.auto.1.2.3.4",
            "decoy222.auto.a.com",
            "Decoy222.auto.a.com;oob.0",
            "ttl.1;Decoy222.auto.a.com",
            "Decoy222.embed.ipopt.a.com",
            "Decoy222.embed.md5.a.com",
            "ttl.0",
            "oob.256",
            "oob.0;oob4.1",
            "ttl.1;ttl6.2",
        ],
    )
    def test_invalid_dial_modes_rejected(self, invalid_mode):
        parsed, err = parse_dial_mode(invalid_mode)
        assert parsed is None
        assert err is not None

    def test_platform_support_matrix(self):
        assert is_decoy222_supported("win32") is True
        assert is_decoy222_supported("linux") is True
        assert is_decoy222_supported("android") is True
        assert is_decoy222_supported("darwin") is False

        for plat in ("win32", "linux", "darwin"):
            assert is_oob_ttl_supported(plat) is True

        ok_mac_decoy, err = validate_dial_mode("Decoy222.auto.chatgpt.com", platform_name="darwin")
        assert ok_mac_decoy is False
        assert "macOS" in err

        ok_mac_oob, _ = validate_dial_mode("oob.0", platform_name="darwin")
        assert ok_mac_oob is True

        ok_mac_embed, _ = validate_dial_mode("Decoy222.embed.a.com", platform_name="darwin")
        assert ok_mac_embed is True

    @pytest.mark.parametrize(
        "stream_patch",
        [
            {"sockopt": {"tcpFastOpen": True, "dialMode": "Decoy222.auto.chatgpt.com"}},
            {"sockopt": {"tcpFastOpen": 256, "dialMode": "Decoy222.auto.chatgpt.com"}},
            {"sockopt": {"tcpMptcp": True, "dialMode": "Decoy222.auto.chatgpt.com"}},
            {
                "finalmask": {"tcp": [{"type": "fragment", "settings": {"packets": "tlshello"}}]},
                "sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"},
            },
            {"network": "quic", "sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"}},
            {"network": "kcp", "sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"}},
        ],
    )
    def test_incompatible_outbound_settings_reported(self, stream_patch):
        cfg = _make_sample_config()
        cfg["outbounds"][0]["streamSettings"].update(stream_patch)
        ok, errs = validate_outbound_compatibility(
            cfg["outbounds"][0], "Decoy222.auto.chatgpt.com", platform_name="win32"
        )
        assert ok is False
        assert len(errs) >= 1


class TestTransparentImportToXrayPipeline:
    @pytest.mark.parametrize("dial_mode", ["Decoy222.auto.chatgpt.com", "oob.0", "ttl.10"])
    def test_imported_dial_mode_preserved_with_sni_spoof_disabled(self, tmp_path, dial_mode):
        proc, repo = _make_processor(tmp_path, sni_spoof_enabled=False)
        assert repo.get_sni_spoof_enabled() is False

        raw = _make_sample_config(dial_mode=dial_mode)
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed = proc.process_config(raw, mode="proxy")

        proxy = processed["outbounds"][0]
        assert proxy["settings"]["address"] == "1.1.1.1"
        assert proxy["settings"]["port"] == 443
        assert proxy["streamSettings"]["sockopt"]["dialMode"] == dial_mode

    def test_unrelated_sockopt_fields_survive_processing(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
        raw = _make_sample_config(
            dial_mode="Decoy222.auto.chatgpt.com",
            extra_sockopt={"mark": 255, "tcpKeepAliveInterval": 15, "interface": "eth0"},
        )
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed = proc.process_config(raw, mode="proxy")

        sockopt = processed["outbounds"][0]["streamSettings"]["sockopt"]
        assert sockopt["dialMode"] == "Decoy222.auto.chatgpt.com"
        assert sockopt["mark"] == 255
        assert sockopt["tcpKeepAliveInterval"] == 15
        assert sockopt["interface"] == "eth0"
        assert sockopt["tcpNoDelay"] is True

    def test_no_dial_mode_injected_when_absent(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
        raw = _make_sample_config(dial_mode=None)
        processed = proc.process_config(raw, mode="proxy")

        sockopt = processed["outbounds"][0]["streamSettings"].get("sockopt", {})
        assert "dialMode" not in sockopt

    def test_vless_and_trojan_share_links_preserve_dial_mode_end_to_end(self, tmp_path):
        vless_link = (
            "vless://00000000-0000-0000-0000-000000000001@1.1.1.1:443"
            "?type=tcp&security=tls&sni=example.com&dialMode=Decoy222.auto.chatgpt.com#DecoyNode"
        )
        parsed_vless = VlessParser.parse(vless_link)
        assert (
            parsed_vless["config"]["outbounds"][0]["streamSettings"]["sockopt"]["dialMode"]
            == "Decoy222.auto.chatgpt.com"
        )

        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed_vless = proc.process_config(parsed_vless["config"], mode="proxy")
        assert (
            processed_vless["outbounds"][0]["streamSettings"]["sockopt"]["dialMode"]
            == "Decoy222.auto.chatgpt.com"
        )
        assert processed_vless["outbounds"][0]["settings"]["address"] == "1.1.1.1"
        assert "vnext" not in processed_vless["outbounds"][0]["settings"]

        regenerated = VlessParser.generate(parsed_vless["config"]["outbounds"][0], "DecoyNode")
        assert "dialMode=Decoy222.auto.chatgpt.com" in regenerated

        trojan_link = (
            "trojan://secret@1.1.1.1:443"
            "?type=tcp&security=tls&sni=example.com&dialMode=ttl.10#TrojanDecoy"
        )
        parsed_trojan = TrojanParser.parse(trojan_link)
        assert parsed_trojan["config"]["outbounds"][0]["streamSettings"]["sockopt"]["dialMode"] == "ttl.10"
        assert "dialMode=ttl.10" in TrojanParser.generate(parsed_trojan["config"]["outbounds"][0], "TrojanDecoy")

    def test_native_decoy_does_not_start_legacy_relay(self, tmp_path):
        proc, repo = _make_processor(tmp_path, sni_spoof_enabled=False)
        raw = _make_sample_config(dial_mode="Decoy222.auto.chatgpt.com")
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            proc.process_config(raw, mode="proxy")

        svc = XrayService()
        with patch("src.repositories.settings_repository.SettingsRepository", return_value=repo), patch(
            "src.services.sni_spoof.sni_spoof_service.get_sni_spoof_service"
        ) as mock_get_sni:
            svc._start_sni_spoof_helper()
        mock_get_sni.assert_not_called()

    def test_conflict_between_legacy_sni_spoof_and_native_dial_mode_fails_explicitly(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=True)
        raw = _make_sample_config(dial_mode="Decoy222.auto.chatgpt.com")
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            with pytest.raises(ValueError, match="Legacy SNI Spoof relay cannot be enabled"):
                proc.process_config(raw, mode="proxy")

    def test_legacy_sni_spoof_still_redirects_when_no_dial_mode_present(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=True)
        raw = _make_sample_config(dial_mode=None)
        processed = proc.process_config(raw, mode="proxy")
        proxy = processed["outbounds"][0]
        assert proxy["settings"]["address"] == "127.0.0.1"
        assert proxy["settings"]["port"] == 40443

    def test_macos_rejects_imported_decoy222_without_mutating_config(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
        raw = _make_sample_config(dial_mode="Decoy222.auto.chatgpt.com")
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="darwin"):
            ok, errs = validate_config_dial_modes(raw)
            assert ok is False
            assert any("macOS" in e for e in errs)
            with pytest.raises(ValueError, match="macOS"):
                proc.process_config(raw, mode="proxy")
        assert raw["outbounds"][0]["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"


def test_patterniha_release_urls_configured():
    assert XRAY_GITHUB_RELEASES_API_URL == "https://api.github.com/repos/patterniha/Xray-core/releases"
    assert XRAY_CORE_DOWNLOAD_BASE_URL == "https://github.com/patterniha/Xray-core/releases/download"


def test_real_xray_binary_accepts_processed_decoy222_config_on_windows(tmp_path):
    xray_bin = PROJECT_ROOT / "bin" / "xray.exe"
    if not xray_bin.exists():
        pytest.skip("bin/xray.exe not present")

    ver = subprocess.run([str(xray_bin), "-version"], capture_output=True, text=True, check=True)
    assert "Xray 26.12.20" in ver.stdout

    proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
    raw = _make_sample_config(dial_mode="Decoy222.auto.chatgpt.com")
    with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
        processed = proc.process_config(raw, mode="proxy")

    assert processed["outbounds"][0]["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
    cfg_file = tmp_path / "decoy_processed.json"
    cfg_file.write_text(json.dumps(processed), encoding="utf-8")

    res = subprocess.run([str(xray_bin), "run", "-test", "-c", str(cfg_file)], capture_output=True, text=True)
    assert res.returncode == 0, f"xray -test failed: {res.stdout}\n{res.stderr}"


def test_pattn_vless_xhttp_decoy222_fixture_end_to_end(tmp_path):
    """Realistic PattN VLESS+XHTTP+TLS+extra+dialMode share link end-to-end test."""
    test_uuid = "11111111-1111-4111-8111-111111111111"
    pattn_link = (
        f"vless://{test_uuid}@chatgpt.com:443"
        "?alpn=h2&esr=1&fp=chrome&type=xhttp"
        "&sni=0747df98-3f59-4dbc-8502-7df12e9d5b9c.x.com"
        "&mode=auto&path=%2Fcalling&security=tls"
        "&dialMode=Decoy222.auto.chatgpt.com&encryption=none"
        "&extra=%7B%22noSSEHeader%22%3Atrue%2C%22downloadProxy%22%3Atrue"
        "%2C%22uplinkHTTPMethod%22%3A%22POST%22%2C%22downlinkHTTPMethod%22%3A%22GET%22"
        "%2C%22xPaddingBytes%22%3A%22100-1000%22"
        "%2C%22headers%22%3A%7B%22User-Agent%22%3A%22Mozilla%2F5.0%22%7D%7D"
        "&insecure=0&host=88951512-8ef6-489f-a3f9-056712127298.xenups.ir"
        "&allowInsecure=0#Ghost"
    )

    parsed = LinkParser.parse_link(pattn_link)
    assert parsed["name"] == "Ghost"
    outbound = parsed["config"]["outbounds"][0]
    stream = outbound["streamSettings"]

    # 1-5: dialMode in sockopt; all VLESS, TLS, XHTTP, extra fields intact; no dialMode in extra
    assert stream["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
    assert stream["network"] == "xhttp"
    assert stream["security"] == "tls"
    assert stream["tlsSettings"]["serverName"] == "0747df98-3f59-4dbc-8502-7df12e9d5b9c.x.com"
    assert stream["tlsSettings"]["alpn"] == ["h2"]
    assert stream["tlsSettings"]["fingerprint"] == "chrome"
    assert stream["tlsSettings"]["allowInsecure"] is False

    xhttp = stream["xhttpSettings"]
    assert xhttp["mode"] == "auto"
    assert xhttp["path"] == "/calling"
    assert xhttp["host"] == "88951512-8ef6-489f-a3f9-056712127298.xenups.ir"
    assert xhttp["extra"]["noSSEHeader"] is True
    assert xhttp["extra"]["downloadProxy"] is True
    assert xhttp["extra"]["uplinkHTTPMethod"] == "POST"
    assert xhttp["extra"]["downlinkHTTPMethod"] == "GET"
    assert xhttp["extra"]["xPaddingBytes"] == "100-1000"
    assert xhttp["extra"]["headers"]["User-Agent"] == "Mozilla/5.0"
    assert "dialMode" not in xhttp["extra"]

    # 6-7: Process with all SNI Spoof settings disabled
    proc, repo = _make_processor(tmp_path, sni_spoof_enabled=False)
    assert repo.get_sni_spoof_enabled() is False
    with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
        processed = proc.process_config(parsed["config"], mode="proxy")

    proc_ob = processed["outbounds"][0]
    assert proc_ob["settings"]["address"] == "chatgpt.com"
    assert proc_ob["settings"]["port"] == 443
    assert proc_ob["settings"]["id"] == test_uuid
    assert "vnext" not in proc_ob["settings"]
    assert proc_ob["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
    assert proc_ob["streamSettings"]["xhttpSettings"]["extra"]["headers"]["User-Agent"] == "Mozilla/5.0"

    # 8-9: Round-trip serialization without double-decoding or corrupting extra JSON
    regenerated = VlessParser.generate(outbound, "Ghost")
    assert "dialMode=Decoy222.auto.chatgpt.com" in regenerated
    reparsed = VlessParser.parse(regenerated)
    reparsed_stream = reparsed["config"]["outbounds"][0]["streamSettings"]
    assert reparsed_stream["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
    assert reparsed_stream["xhttpSettings"]["extra"] == xhttp["extra"]

    # Absent dialMode must not inject a default
    link_without_dial_mode = pattn_link.replace("&dialMode=Decoy222.auto.chatgpt.com", "")
    parsed_no_dm = VlessParser.parse(link_without_dial_mode)
    assert "dialMode" not in parsed_no_dm["config"]["outbounds"][0]["streamSettings"].get("sockopt", {})

    # 10: Validate directly with real Xray v26.12.20 binary (no manual schema patching needed)
    xray_bin = PROJECT_ROOT / "bin" / "xray.exe"
    if not xray_bin.exists():
        pytest.skip("bin/xray.exe not present")

    cfg_file = tmp_path / "pattn_vless_decoy222.json"
    cfg_file.write_text(json.dumps(processed), encoding="utf-8")

    res = subprocess.run([str(xray_bin), "run", "-test", "-c", str(cfg_file)], capture_output=True, text=True)
    assert res.returncode == 0, f"xray -test failed: {res.stdout}\n{res.stderr}"


class TestPingPipelineDialModePreservation:
    """Offline regression tests for ConnectionTester / Ping dialMode preservation."""

    PATTN_VLESS_LINK = (
        "vless://11111111-1111-4111-8111-111111111111@chatgpt.com:443"
        "?alpn=h2&esr=1&fp=chrome&type=xhttp"
        "&sni=0747df98-3f59-4dbc-8502-7df12e9d5b9c.x.com"
        "&mode=auto&path=%2Fcalling&security=tls"
        "&dialMode=Decoy222.auto.chatgpt.com&encryption=none"
        "&extra=%7B%22noSSEHeader%22%3Atrue%2C%22downloadProxy%22%3Atrue"
        "%2C%22uplinkHTTPMethod%22%3A%22POST%22%2C%22downlinkHTTPMethod%22%3A%22GET%22"
        "%2C%22xPaddingBytes%22%3A%22100-1000%22"
        "%2C%22headers%22%3A%7B%22User-Agent%22%3A%22Mozilla%2F5.0%22%7D%7D"
        "&insecure=0&host=88951512-8ef6-489f-a3f9-056712127298.xenups.ir"
        "&allowInsecure=0#Ghost"
    )

    def test_create_temp_config_preserves_decoy222_and_unrelated_sockopt(self, tmp_path, monkeypatch):
        from src.services.connection import connection_tester as ct_mod

        monkeypatch.setattr(ct_mod, "TMPDIR", str(tmp_path))
        monkeypatch.setattr(ct_mod, "_IS_WINDOWS", True)

        parsed = VlessParser.parse(self.PATTN_VLESS_LINK)
        outbound = parsed["config"]["outbounds"][0]
        outbound["streamSettings"]["sockopt"]["tcpKeepAliveInterval"] = 15
        outbound["streamSettings"]["sockopt"]["interface"] = "eth0"

        cfg_path = ct_mod.ConnectionTester._create_temp_config(12345, outbound)
        assert cfg_path
        data = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
        out0 = data["outbounds"][0]
        assert out0["settings"]["address"] == "chatgpt.com"
        assert "vnext" not in out0["settings"]
        assert out0["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
        assert out0["streamSettings"]["sockopt"]["tcpKeepAliveInterval"] == 15
        assert out0["streamSettings"]["sockopt"]["interface"] == "eth0"
        assert out0["streamSettings"]["xhttpSettings"]["extra"]["headers"]["User-Agent"] == "Mozilla/5.0"

    def test_create_temp_config_linux_mark_does_not_overwrite_dial_mode(self, tmp_path, monkeypatch):
        from src.services.connection import connection_tester as ct_mod

        monkeypatch.setattr(ct_mod, "TMPDIR", str(tmp_path))
        monkeypatch.setattr(ct_mod, "_IS_WINDOWS", False)

        parsed = VlessParser.parse(self.PATTN_VLESS_LINK)
        outbound = parsed["config"]["outbounds"][0]

        cfg_path = ct_mod.ConnectionTester._create_temp_config(12346, outbound)
        data = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
        sockopt = data["outbounds"][0]["streamSettings"]["sockopt"]
        assert sockopt["dialMode"] == "Decoy222.auto.chatgpt.com"
        assert sockopt["mark"] == 255

    def test_create_temp_config_absent_dial_mode_not_injected(self, tmp_path, monkeypatch):
        from src.services.connection import connection_tester as ct_mod

        monkeypatch.setattr(ct_mod, "TMPDIR", str(tmp_path))
        link_no_dm = self.PATTN_VLESS_LINK.replace("&dialMode=Decoy222.auto.chatgpt.com", "")
        outbound = VlessParser.parse(link_no_dm)["config"]["outbounds"][0]

        cfg_path = ct_mod.ConnectionTester._create_temp_config(12347, outbound)
        data = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
        sockopt = data["outbounds"][0]["streamSettings"].get("sockopt", {})
        assert "dialMode" not in sockopt

    def test_temp_xray_ping_mode_preserves_dialer_proxy_and_auxiliary_outbounds(self, tmp_path, monkeypatch):
        from src.services.connection import connection_tester as ct_mod

        monkeypatch.setattr(ct_mod, "TMPDIR", str(tmp_path))
        monkeypatch.setattr(ct_mod, "_IS_WINDOWS", True)
        monkeypatch.setattr(ct_mod.ConnectionTester, "_is_sni_spoof_enabled", staticmethod(lambda: False))
        monkeypatch.setattr(ct_mod.time, "sleep", lambda _s: None)

        captured_configs: list[dict] = []

        class FakeProc:
            def poll(self):
                return None

            def terminate(self):
                pass

            def wait(self, timeout=None):
                pass

            def kill(self):
                pass

        def fake_popen(cmd, **kwargs):
            cfg_idx = cmd.index("-c") + 1
            captured_configs.append(json.loads(Path(cmd[cfg_idx]).read_text(encoding="utf-8")))
            return FakeProc()

        class FakeResp:
            status_code = 204

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

        monkeypatch.setattr(ct_mod.subprocess, "Popen", fake_popen)
        monkeypatch.setattr(ct_mod.requests, "get", lambda *a, **kw: FakeResp())

        parsed = VlessParser.parse(self.PATTN_VLESS_LINK)
        primary = parsed["config"]["outbounds"][0]
        primary["streamSettings"]["sockopt"]["dialerProxy"] = "dialer-relay"
        aux = {
            "tag": "dialer-relay",
            "protocol": "freedom",
            "streamSettings": {"sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"}},
        }
        profile_cfg = {
            "outbounds": [
                primary,
                aux,
                {"tag": "direct", "protocol": "freedom"},
                {"tag": "block", "protocol": "blackhole"},
            ]
        }

        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            ok, latency_str, _ = ct_mod.ConnectionTester.test_connection_sync(profile_cfg, socks_port=0)

        assert ok is True
        assert "ms" in latency_str
        assert len(captured_configs) == 1
        outbounds = captured_configs[0]["outbounds"]
        tags = {ob.get("tag"): ob for ob in outbounds}
        assert "proxy" in tags and "dialer-relay" in tags
        assert tags["proxy"]["streamSettings"]["sockopt"]["dialerProxy"] == "dialer-relay"
        assert tags["dialer-relay"]["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
        assert tags["proxy"]["settings"]["address"] == "chatgpt.com"

    def test_existing_socks_proxy_ping_mode_routes_through_socks_without_spawning(self, monkeypatch):
        from src.services.connection import connection_tester as ct_mod
        from src.utils.network_utils import NetworkUtils

        monkeypatch.setattr(ct_mod.ConnectionTester, "_is_sni_spoof_enabled", staticmethod(lambda: False))
        popen_mock = MagicMock()
        sni_probe_mock = MagicMock()
        monkeypatch.setattr(ct_mod.subprocess, "Popen", popen_mock)
        monkeypatch.setattr(ct_mod.ConnectionTester, "_sni_spoof_probe", sni_probe_mock)
        check_mock = MagicMock(return_value=True)
        monkeypatch.setattr(NetworkUtils, "check_proxy_connectivity", check_mock)

        parsed = VlessParser.parse(self.PATTN_VLESS_LINK)
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            ok, _, _ = ct_mod.ConnectionTester.test_connection_sync(parsed["config"], socks_port=10805, timeout=4.0)

        assert ok is True
        check_mock.assert_called_once_with(10805, timeout=4.0)
        popen_mock.assert_not_called()
        sni_probe_mock.assert_not_called()

    def test_legacy_sni_spoof_conflict_surfaced_in_ping(self, monkeypatch):
        from src.services.connection import connection_tester as ct_mod

        monkeypatch.setattr(ct_mod.ConnectionTester, "_is_sni_spoof_enabled", staticmethod(lambda: True))
        sni_probe_mock = MagicMock()
        monkeypatch.setattr(ct_mod.ConnectionTester, "_sni_spoof_probe", sni_probe_mock)

        parsed = VlessParser.parse(self.PATTN_VLESS_LINK)
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            ok, _, _ = ct_mod.ConnectionTester.test_connection_sync(parsed["config"], socks_port=0)

        assert ok is False
        sni_probe_mock.assert_not_called()

    def test_unrelated_auxiliary_outbound_dial_mode_does_not_trigger_conflict(self, tmp_path, monkeypatch):
        from src.services.connection import connection_tester as ct_mod

        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=True)
        cfg = _make_sample_config(dial_mode=None)
        cfg["outbounds"].insert(
            1,
            {
                "tag": "aux-proxy",
                "protocol": "vless",
                "settings": {"address": "2.2.2.2", "port": 443, "id": "uuid-2", "encryption": "none"},
                "streamSettings": {"network": "tcp", "sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"}},
            },
        )
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed = proc.process_config(cfg, mode="proxy")
        assert processed["outbounds"][0]["settings"]["address"] == "127.0.0.1"
        assert processed["outbounds"][1]["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"

        monkeypatch.setattr(ct_mod.ConnectionTester, "_is_sni_spoof_enabled", staticmethod(lambda: True))
        monkeypatch.setattr(
            ct_mod.ConnectionTester, "_sni_spoof_endpoint", staticmethod(lambda: {"host": "127.0.0.1", "port": 40443})
        )
        monkeypatch.setattr(ct_mod.ConnectionTester, "_sni_spoof_probe", staticmethod(lambda _s: (True, 25)))
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            ok, latency_str, _ = ct_mod.ConnectionTester.test_connection_sync(cfg, socks_port=0)
        assert ok is True
        assert "25" in latency_str

    def test_connection_orchestrator_existing_socks_ping_integration(self, tmp_path, monkeypatch):
        from src.services.connection import connection_tester as ct_mod
        from src.services.connection.connection_orchestrator import ConnectionOrchestrator
        from src.utils.network_utils import NetworkUtils

        repo = SettingsRepository(str(tmp_path))
        repo.set_sni_spoof_enabled(False)
        repo.set_proxy_port(10805)
        dns_mock = MagicMock()
        dns_mock.load.return_value = {}
        routing_mock = MagicMock()
        routing_mock.load_rules.return_value = {}
        routing_mock.load_toggles.return_value = {}
        app_ctx = SimpleNamespace(settings=repo, dns=dns_mock, routing=routing_mock)

        xray_processor = XrayConfigProcessor(app_ctx)
        saved_configs: list[dict] = []
        xray_processor.save_config = lambda cfg, path: saved_configs.append(cfg) or True

        xray_service = MagicMock()
        singbox_service = MagicMock()
        orchestrator = ConnectionOrchestrator(
            xray_service=xray_service,
            singbox_service=singbox_service,
            xray_processor=xray_processor,
            network_validator=MagicMock(),
            legacy_config_service=MagicMock(),
            app_context=app_ctx,
        )

        parsed = VlessParser.parse(self.PATTN_VLESS_LINK)
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed_cfg, socks_port = orchestrator._prepare_configuration(
                parsed["config"], mode="proxy", step_callback=None
            )

        assert socks_port == 10805
        assert len(saved_configs) == 1
        assert saved_configs[0]["outbounds"][0]["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
        assert processed_cfg["outbounds"][0]["settings"]["address"] == "chatgpt.com"

        popen_mock = MagicMock()
        sni_probe_mock = MagicMock()
        check_mock = MagicMock(return_value=True)
        monkeypatch.setattr(ct_mod.subprocess, "Popen", popen_mock)
        monkeypatch.setattr(ct_mod.ConnectionTester, "_sni_spoof_probe", sni_probe_mock)
        monkeypatch.setattr(NetworkUtils, "check_proxy_connectivity", check_mock)
        monkeypatch.setattr(ct_mod.ConnectionTester, "_is_sni_spoof_enabled", staticmethod(lambda: False))

        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            healthy = orchestrator._verify_connection_health(
                processed_cfg,
                step_callback=None,
                health_socks_port=socks_port,
                warm_up=False,
            )

        assert healthy is True
        check_mock.assert_called_once()
        assert check_mock.call_args.args[0] == 10805
        popen_mock.assert_not_called()
        sni_probe_mock.assert_not_called()


class TestRedirectTargetSelectionAndErrorPropagation:
    """Verify unified redirect target selection and explicit error propagation."""

    def test_false_negative_conflict_on_second_redirectable_outbound_detected(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=True)
        cfg = {
            "inbounds": [{"tag": "socks-in", "protocol": "socks", "port": 10805}],
            "outbounds": [
                {"tag": "empty-vless", "protocol": "vless", "settings": {}},
                {
                    "tag": "real-proxy",
                    "protocol": "vless",
                    "settings": {"address": "1.1.1.1", "port": 443, "id": "uuid-1", "encryption": "none"},
                    "streamSettings": {"network": "tcp", "sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"}},
                },
                {"tag": "direct", "protocol": "freedom"},
            ],
        }
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            with pytest.raises(ValueError, match="real-proxy"):
                proc.process_config(cfg, mode="proxy")

    def test_false_positive_non_redirectable_first_outbound_does_not_block_redirect(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=True)
        cfg = {
            "inbounds": [{"tag": "socks-in", "protocol": "socks", "port": 10805}],
            "outbounds": [
                {
                    "tag": "empty-vless",
                    "protocol": "vless",
                    "settings": {},
                    "streamSettings": {"network": "tcp", "sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"}},
                },
                {
                    "tag": "real-proxy",
                    "protocol": "vless",
                    "settings": {"address": "1.1.1.1", "port": 443, "id": "uuid-1", "encryption": "none"},
                    "streamSettings": {"network": "tcp"},
                },
                {"tag": "direct", "protocol": "freedom"},
            ],
        }
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed = proc.process_config(cfg, mode="proxy")
        assert processed["outbounds"][1]["settings"]["address"] == "127.0.0.1"
        assert processed["outbounds"][1]["settings"]["port"] == 40443

    def test_no_redirectable_target_leaves_outbounds_unchanged(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=True)
        cfg = {
            "inbounds": [{"tag": "socks-in", "protocol": "socks", "port": 10805}],
            "outbounds": [{"tag": "direct", "protocol": "freedom"}],
        }
        processed = proc.process_config(cfg, mode="proxy")
        assert processed["outbounds"][0] == {"tag": "direct", "protocol": "freedom"}

    def test_settings_read_failure_propagates_when_sni_spoof_enabled(self, tmp_path):
        proc, repo = _make_processor(tmp_path, sni_spoof_enabled=True)
        cfg = _make_sample_config(dial_mode=None)

        with patch.object(repo, "get_sni_spoof_enabled", side_effect=RuntimeError("disk read failed")):
            with pytest.raises(RuntimeError, match="disk read failed"):
                proc.process_config(cfg, mode="proxy")

        with patch.object(repo, "get_sni_listen_port", side_effect=RuntimeError("port read failed")):
            with pytest.raises(RuntimeError, match="port read failed"):
                proc.process_config(cfg, mode="proxy")

    def test_redirect_failure_not_swallowed(self, tmp_path):
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=True)
        cfg = _make_sample_config(dial_mode=None)

        with patch.object(proc, "_redirect_proxy_outbounds", side_effect=RuntimeError("redirect boom")):
            with pytest.raises(RuntimeError, match="redirect boom"):
                proc.process_config(cfg, mode="proxy")


class TestDecoyDiagnosticsRuntimeMode:
    """Verify opt-in XENRAY_DECOY_DIAGNOSTICS=1 runtime debug mode without live network."""

    def test_diagnostic_mode_enables_debug_log_and_preserves_dial_mode(self, tmp_path, monkeypatch):
        from loguru import logger as loguru_logger

        monkeypatch.setenv("XENRAY_DECOY_DIAGNOSTICS", "1")
        monkeypatch.setattr("src.utils.platform_utils.PlatformUtils.get_temp_dir", lambda: str(tmp_path))

        secret_uuid = "99999999-8888-4777-8666-555555555555"
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
        cfg = _make_sample_config(dial_mode="Decoy222.auto.chatgpt.com")
        cfg["outbounds"][0]["settings"]["id"] = secret_uuid

        captured_logs: list[str] = []
        sink_id = loguru_logger.add(lambda msg: captured_logs.append(str(msg)), level="INFO")
        try:
            with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
                processed = proc.process_config(cfg, mode="proxy")
        finally:
            loguru_logger.remove(sink_id)

        expected_log_path = str(tmp_path / "xenray_decoy_diagnostics.log")
        assert processed["log"] == {
            "logLevel": "debug",
            "access": "none",
            "error": expected_log_path,
        }
        assert processed["outbounds"][0]["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
        assert processed["outbounds"][0]["streamSettings"]["tlsSettings"]["serverName"] == "example.com"
        assert processed["outbounds"][0]["settings"]["address"] == "1.1.1.1"

        # Log path must be writable
        Path(expected_log_path).write_text("probe\n", encoding="utf-8")
        assert Path(expected_log_path).exists()

        # Diagnostic logs must show stages without leaking UUID/credentials
        joined = "\n".join(captured_logs)
        assert "Imported dialMode detected" in joined
        assert "dialMode validated" in joined
        assert "Final Xray config preserves dialMode='Decoy222.auto.chatgpt.com'" in joined
        assert secret_uuid not in joined

    def test_normal_mode_retains_production_log_settings(self, tmp_path, monkeypatch):
        monkeypatch.delenv("XENRAY_DECOY_DIAGNOSTICS", raising=False)
        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
        cfg = _make_sample_config(dial_mode="Decoy222.auto.chatgpt.com")
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed = proc.process_config(cfg, mode="proxy")
        assert processed["log"] == {"loglevel": "warning", "access": "", "error": ""}

    def test_real_xray_binary_accepts_diagnostic_log_config(self, tmp_path, monkeypatch):
        xray_bin = PROJECT_ROOT / "bin" / "xray.exe"
        if not xray_bin.exists():
            pytest.skip("bin/xray.exe not present")

        monkeypatch.setenv("XENRAY_DECOY_DIAGNOSTICS", "1")
        monkeypatch.setattr("src.utils.platform_utils.PlatformUtils.get_temp_dir", lambda: str(tmp_path))

        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
        cfg = _make_sample_config(dial_mode="Decoy222.auto.chatgpt.com")
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed = proc.process_config(cfg, mode="proxy")

        cfg_file = tmp_path / "decoy_diag_test.json"
        cfg_file.write_text(json.dumps(processed), encoding="utf-8")
        res = subprocess.run([str(xray_bin), "run", "-test", "-c", str(cfg_file)], capture_output=True, text=True)
        assert res.returncode == 0, f"xray -test failed: {res.stdout}\n{res.stderr}"


class TestXray26OutboundNormalization:
    """Verify legacy vnext/servers normalization to flat settings and idempotency."""

    def test_legacy_vless_vmess_trojan_ss_normalized_and_idempotent(self):
        from src.services.core_engines.config_utils import normalize_outbound_for_xray_26

        legacy_vless = {
            "tag": "proxy",
            "protocol": "vless",
            "settings": {
                "vnext": [
                    {
                        "address": "vless.example",
                        "port": 443,
                        "users": [{"id": "uuid-1", "encryption": "none", "flow": "xtls-rprx-vision"}],
                    }
                ]
            },
            "streamSettings": {"network": "xhttp", "sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"}},
        }
        normalize_outbound_for_xray_26(legacy_vless)
        assert legacy_vless["settings"] == {
            "address": "vless.example",
            "port": 443,
            "id": "uuid-1",
            "encryption": "none",
            "flow": "xtls-rprx-vision",
        }
        assert legacy_vless["streamSettings"]["sockopt"]["dialMode"] == "Decoy222.auto.chatgpt.com"
        # Idempotent on second pass
        snapshot = json.loads(json.dumps(legacy_vless))
        normalize_outbound_for_xray_26(legacy_vless)
        assert legacy_vless == snapshot

        legacy_vmess = {
            "protocol": "vmess",
            "settings": {
                "vnext": [{"address": "vmess.example", "port": 443, "users": [{"id": "uuid-2", "security": "auto"}]}]
            },
        }
        normalize_outbound_for_xray_26(legacy_vmess)
        assert legacy_vmess["settings"] == {
            "address": "vmess.example",
            "port": 443,
            "id": "uuid-2",
            "security": "auto",
        }

        legacy_trojan = {
            "protocol": "trojan",
            "settings": {"servers": [{"address": "tj.example", "port": 443, "password": "pw"}]},
        }
        normalize_outbound_for_xray_26(legacy_trojan)
        assert legacy_trojan["settings"] == {"address": "tj.example", "port": 443, "password": "pw"}

        legacy_ss = {
            "protocol": "shadowsocks",
            "settings": {
                "servers": [{"address": "ss.example", "port": 8388, "method": "aes-256-gcm", "password": "pw"}]
            },
        }
        normalize_outbound_for_xray_26(legacy_ss)
        assert legacy_ss["settings"] == {
            "address": "ss.example",
            "port": 8388,
            "method": "aes-256-gcm",
            "password": "pw",
        }


class TestXrayStartupReadiness:
    """Verify early Xray exit detection and XRAY_READY gating."""

    def test_early_xray_exit_returns_none_and_does_not_mark_ready(self, tmp_path):
        from src.services.connection.connection_orchestrator import ConnectionOrchestrator

        cfg_file = tmp_path / "xray_bad.json"
        cfg_file.write_text(json.dumps({"inbounds": [{"protocol": "socks", "port": 10805}]}), encoding="utf-8")

        svc = XrayService()

        class EarlyExitProc:
            pid = 4242

            def poll(self):
                return 23

        def fake_pm_start(path, log_file):
            svc._process_mgr._process = EarlyExitProc()
            svc._process_mgr._pid = 4242
            return 4242

        with patch.object(svc._process_mgr, "start", side_effect=fake_pm_start), patch.object(
            svc._process_mgr, "kill_and_cleanup"
        ) as mock_kill, patch.object(svc._process_mgr, "cleanup_previous_instance"), patch(
            "src.services.core_engines.xray_service.time.sleep"
        ):
            pid = svc.start(str(cfg_file), socks_port=10805)

        assert pid is None
        mock_kill.assert_called_once()

        # Verify ConnectionOrchestrator does NOT mark XRAY_READY or start sing-box when Xray fails
        singbox_svc = MagicMock()
        xray_svc = MagicMock()
        xray_svc.start.return_value = None
        xray_proc = MagicMock()
        xray_proc.process_config.return_value = {"inbounds": [{"protocol": "socks", "port": 10805}]}
        xray_proc.get_socks_port.return_value = 10805
        orch = ConnectionOrchestrator(
            xray_service=xray_svc,
            singbox_service=singbox_svc,
            xray_processor=xray_proc,
            network_validator=MagicMock(),
            legacy_config_service=MagicMock(),
            app_context=SimpleNamespace(settings=SettingsRepository(str(tmp_path))),
        )
        trace = MagicMock()
        with patch("builtins.open", MagicMock()):
            status, _ = orch._attempt_single_connection("standard", {"x": 1}, "proxy", False, "c.json", None, trace)
        assert status == orch.ATTEMPT_SKIPPED
        assert "XRAY_READY" not in [c.args[0] for c in trace.mark.call_args_list]
        singbox_svc.start.assert_not_called()

    def test_alive_process_without_socks_listener_times_out_and_cleans_up(self, tmp_path):
        import socket as _sock

        with _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            unused_port = s.getsockname()[1]

        cfg_file = tmp_path / "xray_no_socks.json"
        cfg_file.write_text(json.dumps({"inbounds": [{"protocol": "socks", "port": unused_port}]}), encoding="utf-8")

        svc = XrayService()
        real_looking_proc = MagicMock(spec=subprocess.Popen)
        real_looking_proc.pid = 5353
        real_looking_proc.poll.return_value = None

        def fake_pm_start(path, log_file):
            svc._process_mgr._process = real_looking_proc
            svc._process_mgr._pid = 5353
            return 5353

        with patch.object(svc._process_mgr, "start", side_effect=fake_pm_start), patch.object(
            svc._process_mgr, "kill_and_cleanup"
        ) as mock_kill, patch.object(svc._process_mgr, "cleanup_previous_instance"), patch(
            "src.services.core_engines.xray_service.time.sleep"
        ):
            # Override _wait_for_xray_ready timeout to 0.05s for fast deterministic test
            orig_wait = svc._wait_for_xray_ready
            with patch.object(svc, "_wait_for_xray_ready", lambda p: orig_wait(p, timeout=0.05)):
                pid = svc.start(str(cfg_file), socks_port=unused_port)

        assert pid is None
        mock_kill.assert_called_once()

    def test_real_xray_binary_opens_socks_and_writes_diagnostic_log_file(self, tmp_path, monkeypatch):
        import socket as _sock

        xray_bin = PROJECT_ROOT / "bin" / "xray.exe"
        if not xray_bin.exists():
            pytest.skip("bin/xray.exe not present")

        with _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM) as s1, _sock.socket(
            _sock.AF_INET, _sock.SOCK_STREAM
        ) as s2:
            s1.bind(("127.0.0.1", 0))
            s2.bind(("127.0.0.1", 0))
            socks_port = s1.getsockname()[1]
            http_port = s2.getsockname()[1]

        monkeypatch.setenv("XENRAY_DECOY_DIAGNOSTICS", "1")
        monkeypatch.setattr("src.utils.platform_utils.PlatformUtils.get_temp_dir", lambda: str(tmp_path))

        proc, repo = _make_processor(tmp_path, sni_spoof_enabled=False)
        repo.set_proxy_port(socks_port)
        repo.set_http_port(http_port)
        raw = _make_sample_config(dial_mode="Decoy222.auto.chatgpt.com")
        raw["inbounds"] = [{"tag": "socks-in", "protocol": "socks", "listen": "127.0.0.1", "port": socks_port}]
        with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
            processed = proc.process_config(raw, mode="proxy")

        diag_log = Path(processed["log"]["error"])
        cfg_file = tmp_path / "real_diag_run.json"
        cfg_file.write_text(json.dumps(processed), encoding="utf-8")

        child = subprocess.Popen(
            [str(xray_bin), "run", "-c", str(cfg_file)], stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        try:
            # Wait for real SOCKS listener to accept connections (max 5s)
            ready = False
            for _ in range(100):
                if child.poll() is not None:
                    break
                try:
                    with _sock.create_connection(("127.0.0.1", socks_port), timeout=0.2):
                        ready = True
                        break
                except OSError:
                    import time as _t

                    _t.sleep(0.05)

            assert ready is True, f"xray.exe did not open SOCKS port {socks_port}"
            assert diag_log.exists(), "Xray diagnostic log file was not created"
            assert diag_log.stat().st_size > 0, "Xray diagnostic log file is empty"
            content = diag_log.read_text(encoding="utf-8", errors="replace")
            assert "Xray 26.12.20" in content or "started" in content.lower()
        finally:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()


class TestLegacyPersistenceAndMultiEntrySafety:
    """Verify ProfileRepository persistence path and multi-server/user rejection."""

    def test_multi_server_and_multi_user_rejected_without_silent_loss(self):
        from src.services.core_engines.config_utils import normalize_outbound_for_xray_26

        multi_vnext = {
            "protocol": "vless",
            "settings": {
                "vnext": [
                    {"address": "a.example", "port": 443, "users": [{"id": "u1"}]},
                    {"address": "b.example", "port": 443, "users": [{"id": "u2"}]},
                ]
            },
        }
        with pytest.raises(ValueError, match="2 server entries"):
            normalize_outbound_for_xray_26(multi_vnext)

        multi_users = {
            "protocol": "vmess",
            "settings": {
                "vnext": [
                    {
                        "address": "a.example",
                        "port": 443,
                        "users": [{"id": "u1"}, {"id": "u2"}],
                    }
                ]
            },
        }
        with pytest.raises(ValueError, match="2 users"):
            normalize_outbound_for_xray_26(multi_users)

        multi_servers = {
            "protocol": "trojan",
            "settings": {
                "servers": [
                    {"address": "a.example", "port": 443, "password": "p1"},
                    {"address": "b.example", "port": 443, "password": "p2"},
                ]
            },
        }
        with pytest.raises(ValueError, match="2 server entries"):
            normalize_outbound_for_xray_26(multi_servers)

    def test_previous_version_profiles_json_loads_and_validates_with_real_xray(self, tmp_path):
        from src.repositories.profile_repository import ProfileRepository

        xray_bin = PROJECT_ROOT / "bin" / "xray.exe"
        if not xray_bin.exists():
            pytest.skip("bin/xray.exe not present")

        legacy_profiles = [
            {
                "id": "legacy-vless-1",
                "name": "Old VLESS",
                "config": {
                    "outbounds": [
                        {
                            "tag": "proxy",
                            "protocol": "vless",
                            "settings": {
                                "vnext": [
                                    {
                                        "address": "1.1.1.1",
                                        "port": 443,
                                        "users": [
                                            {
                                                "id": "00000000-0000-0000-0000-000000000001",
                                                "encryption": "none",
                                            }
                                        ],
                                    }
                                ]
                            },
                            "streamSettings": {
                                "network": "tcp",
                                "security": "tls",
                                "tlsSettings": {"serverName": "example.com"},
                                "sockopt": {"dialMode": "Decoy222.auto.chatgpt.com"},
                            },
                        }
                    ]
                },
            },
            {
                "id": "legacy-vmess-1",
                "name": "Old VMess",
                "config": {
                    "outbounds": [
                        {
                            "tag": "proxy",
                            "protocol": "vmess",
                            "settings": {
                                "vnext": [
                                    {
                                        "address": "1.1.1.1",
                                        "port": 443,
                                        "users": [
                                            {
                                                "id": "00000000-0000-0000-0000-000000000002",
                                                "alterId": 0,
                                                "security": "auto",
                                            }
                                        ],
                                    }
                                ]
                            },
                            "streamSettings": {"network": "tcp"},
                        }
                    ]
                },
            },
            {
                "id": "legacy-trojan-1",
                "name": "Old Trojan",
                "config": {
                    "outbounds": [
                        {
                            "tag": "proxy",
                            "protocol": "trojan",
                            "settings": {
                                "servers": [{"address": "1.1.1.1", "port": 443, "password": "secret-password"}]
                            },
                            "streamSettings": {"network": "tcp", "security": "tls"},
                        }
                    ]
                },
            },
        ]
        profiles_file = tmp_path / "profiles.json"
        original_text = json.dumps(legacy_profiles, indent=2)
        profiles_file.write_text(original_text, encoding="utf-8")

        repo = ProfileRepository(str(tmp_path))
        loaded = repo.load_all()
        assert len(loaded) == 3

        proc, _ = _make_processor(tmp_path, sni_spoof_enabled=False)
        for idx, prof in enumerate(loaded):
            with patch("src.services.sni_spoof.dial_mode.get_platform_key", return_value="windows"):
                processed = proc.process_config(prof["config"], mode="proxy")
            cfg_out = tmp_path / f"legacy_migrated_{idx}.json"
            cfg_out.write_text(json.dumps(processed), encoding="utf-8")
            res = subprocess.run([str(xray_bin), "run", "-test", "-c", str(cfg_out)], capture_output=True, text=True)
            assert res.returncode == 0, f"{prof['name']} failed xray -test: {res.stdout}\n{res.stderr}"

        # Saved profiles.json on disk must remain untouched
        assert profiles_file.read_text(encoding="utf-8") == original_text
