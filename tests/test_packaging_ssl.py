"""Tests for SSL certificate configuration and Flet desktop client bundling."""

import os
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import certifi

from src.core.app_initializer import AppInitializer


class TestConfigureSSLCertificates:
    """Tests for AppInitializer.configure_ssl_certificates."""

    def test_sets_env_vars_when_unset(self, monkeypatch):
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)
        monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)

        AppInitializer.configure_ssl_certificates()

        expected = certifi.where()
        assert os.environ.get("SSL_CERT_FILE") == expected
        assert os.environ.get("REQUESTS_CA_BUNDLE") == expected

    def test_preserves_existing_env_vars(self, monkeypatch):
        monkeypatch.setenv("SSL_CERT_FILE", "/custom/ca.pem")
        monkeypatch.setenv("REQUESTS_CA_BUNDLE", "/custom/req.pem")

        AppInitializer.configure_ssl_certificates()

        assert os.environ.get("SSL_CERT_FILE") == "/custom/ca.pem"
        assert os.environ.get("REQUESTS_CA_BUNDLE") == "/custom/req.pem"


class TestFletDesktopBundling:
    """Tests for build_pyinstaller.get_flet_desktop_args."""

    def test_uses_prebundled_archive_when_present(self, tmp_path, monkeypatch):
        import build_pyinstaller

        pkg_bin = tmp_path / "app"
        pkg_bin.mkdir()
        bundled_zip = pkg_bin / "flet-windows.zip"
        bundled_zip.write_bytes(b"PK\x03\x04dummy")

        monkeypatch.setattr("flet_desktop.get_artifact_filename", lambda: "flet-windows.zip")
        monkeypatch.setattr("flet_desktop.get_package_bin_dir", lambda: str(pkg_bin))

        args = build_pyinstaller.get_flet_desktop_args()
        assert args == [f"--add-data={bundled_zip}{os.pathsep}{os.path.join('flet_desktop', 'app')}"]

    def test_downloads_and_caches_archive_when_missing(self, tmp_path, monkeypatch):
        import build_pyinstaller

        monkeypatch.setattr(build_pyinstaller, "PROJECT_ROOT", str(tmp_path))
        monkeypatch.setattr("flet_desktop.get_artifact_filename", lambda: "flet-windows.zip")
        monkeypatch.setattr("flet_desktop.get_package_bin_dir", lambda: str(tmp_path / "empty_app"))
        monkeypatch.setattr("flet_desktop.version.version", "1.0.4")

        mock_resp = MagicMock()
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False
        mock_resp.iter_content.return_value = [b"PK\x03\x04payload"]

        with patch("requests.get", return_value=mock_resp) as mock_get:
            args = build_pyinstaller.get_flet_desktop_args()

        expected_path = tmp_path / ".cache" / "flet_desktop" / "1.0.4" / "flet-windows.zip"
        assert expected_path.is_file()
        assert expected_path.read_bytes() == b"PK\x03\x04payload"
        assert args == [f"--add-data={expected_path}{os.pathsep}{os.path.join('flet_desktop', 'app')}"]
        mock_get.assert_called_once()

    def test_falls_back_to_local_flet_cache_on_download_error(self, tmp_path, monkeypatch):
        import build_pyinstaller

        fake_home = tmp_path / "home"
        local_client = fake_home / ".flet" / "client" / "flet-desktop-full-1.0.4"
        local_client.mkdir(parents=True)
        (local_client / "flet.exe").write_bytes(b"MZ")
        (local_client / ".last-used").write_text("")

        monkeypatch.setattr(build_pyinstaller, "PROJECT_ROOT", str(tmp_path))
        monkeypatch.setattr(build_pyinstaller, "get_platform", lambda: "windows")
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
        monkeypatch.setattr("flet_desktop.get_artifact_filename", lambda: "flet-windows.zip")
        monkeypatch.setattr("flet_desktop.get_package_bin_dir", lambda: str(tmp_path / "empty_app"))
        monkeypatch.setattr("flet_desktop.version.version", "1.0.4")

        with patch("requests.get", side_effect=OSError("network blocked")):
            args = build_pyinstaller.get_flet_desktop_args()

        expected_path = tmp_path / ".cache" / "flet_desktop" / "1.0.4" / "flet-windows.zip"
        assert expected_path.is_file()
        with zipfile.ZipFile(expected_path, "r") as zf:
            names = zf.namelist()
            assert "flet.exe" in names
            assert ".last-used" not in names
        assert args == [f"--add-data={expected_path}{os.pathsep}{os.path.join('flet_desktop', 'app')}"]
