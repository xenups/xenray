"""Connection Tester Service."""

import copy
import json
import os
import socket
import subprocess
import threading
import time
import uuid
from typing import List, Optional, Tuple

import requests

from src.core.constants import TMPDIR, XRAY_EXECUTABLE
from src.core.i18n import t
from src.core.logger import logger
from src.services.core_engines.config_utils import normalize_config_for_xray_26

# Timeout configuration
TEST_TIMEOUT = 10  # seconds for the whole test
# Hard per-node timeout for the HTTP latency probe. Raised to 5s because in TUN
# mode the SNI wrong_seq injector's initial packets add latency right after start;
# a too-short timeout turns a healthy-but-slow connection into a false teardown.
CONNECT_TIMEOUT = 5  # hard per-node timeout for the HTTP latency probe

# A real cross-internet RTT cannot be this small. A ping below this means the
# probe only touched the loopback listener and never crossed to the real server
# (the fake "0/1ms" bug) — such a reading is rejected as invalid.
SNI_PROBE_MIN_MS = 5

# A few TLS-record bytes. The transparent relay forwards them to CONNECT_IP (a
# TLS server), which rejects/responds with a TLS alert record — giving us a real
# first-byte (TTFB) that has actually traversed the relay<->server link.
SNI_PROBE_PAYLOAD = b"\x16\x03\x01\x00\x02\x01\x00"

# v2rayNG-style latency probing: dedicated HTTP 204 No-Content endpoints with a
# zero-byte body. Primary endpoint first, then a fallback. The probe measures the
# handshake + first-byte (status header) RTT and never downloads a body.
GENERATE_204_URLS = [
    "http://www.gstatic.com/generate_204",
    "http://cp.cloudflare.com/generate_204",
]

# SO_MARK is Linux-only; omitted on Windows where sing-box TUN
# provides bypass via ip_cidr / process_name route rules instead.
_IS_WINDOWS = os.name == "nt"

# Geo-location endpoint (+ timeout) used by the Direct-mode probe for country info.
GEOIP_API_URL = "http://ip-api.com/json"
GEOIP_API_TIMEOUT = 3
# Warm-up wait after spawning a trial Xray instance before probing it.
XRAY_SPAWN_WARMUP = 2.5


class ConnectionTester:
    """Tests real connection latency via Xray Core."""

    @staticmethod
    def _probe_204(proxies: dict, timeout: float = CONNECT_TIMEOUT) -> Tuple[bool, int]:
        """Measure handshake + first-byte RTT to a 204 No-Content endpoint.

        Uses ``stream=True`` and never reads the response body, so the latency
        reflects how long the proxy takes to reach the endpoint's status header —
        matching v2rayNG-style delay numbers instead of full-body downloads.
        Each endpoint gets one attempt, then we fail over to the next URL.

        Returns (ok, latency_ms).
        """
        for url in GENERATE_204_URLS:
            start_time = time.time()
            try:
                with requests.get(url, proxies=proxies, timeout=timeout, stream=True) as resp:
                    latency = int((time.time() - start_time) * 1000)
                    if 200 <= resp.status_code < 300:
                        return True, latency
            except (
                requests.exceptions.Timeout,
                requests.exceptions.RequestException,
                OSError,
            ):
                continue
        return False, 0

    @staticmethod
    def _find_free_port() -> int:
        """Find a free local port."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("", 0))
            s.listen(1)
            port = s.getsockname()[1]
        return port

    @staticmethod
    def _create_temp_config(
        listen_port: int,
        outbound_config: dict,
        extra_outbounds: Optional[List[dict]] = None,
    ) -> str:
        """Create a temporary Xray config for testing.

        On Windows the SO_MARK socket option is silently ignored by the
        kernel, so we skip it entirely.
        """
        outbounds = [copy.deepcopy(outbound_config)]
        if extra_outbounds:
            for ob in extra_outbounds:
                if isinstance(ob, dict) and ob not in outbounds:
                    outbounds.append(copy.deepcopy(ob))

        existing_tags = {o.get("tag") for o in outbounds if o.get("tag")}
        if "direct" not in existing_tags:
            outbounds.append(
                {
                    "protocol": "freedom",
                    "tag": "direct",
                }
            )

        config = {
            "log": {"loglevel": "none"},
            "inbounds": [
                {
                    "port": listen_port,
                    "protocol": "http",
                    "settings": {"allowTransparent": False},
                    "sniffing": {"enabled": True, "destOverride": ["http", "tls"]},
                }
            ],
            "outbounds": outbounds,
        }

        # On Linux, mark=255 helps bypass VPN routing for the test Xray.
        # Omitted on Windows (no-op / may cause warnings).
        normalize_config_for_xray_26(config)
        if not _IS_WINDOWS:
            for ob in config["outbounds"]:
                if ob.get("protocol") != "blackhole":
                    stream = ob.setdefault("streamSettings", {})
                    sockopt = stream.setdefault("sockopt", {})
                    if "mark" not in sockopt:
                        sockopt["mark"] = 255

        filename = f"test_{uuid.uuid4()}.json"
        path = os.path.join(TMPDIR, filename)

        try:
            with open(path, "w") as f:
                json.dump(config, f)
            return path
        except Exception as e:
            logger.error(f"[ConnectionTester] Failed to write temp config: {e}")
            return ""

    @staticmethod
    def _is_sni_spoof_enabled() -> bool:
        """Check if SNI spoofing is explicitly enabled in persisted settings."""
        try:
            from src.core.constants import CONFIG_DIR
            from src.repositories.settings_repository import SettingsRepository

            repo = SettingsRepository(CONFIG_DIR)
            return bool(repo.get_sni_spoof_enabled())
        except Exception as e:
            logger.debug(f"[ConnectionTester] SNI spoof enabled check failed: {e}")
            return False

    @staticmethod
    def _sni_spoof_endpoint() -> Optional[dict]:
        """Return the SNI-spoof relay endpoint when spoofing is enabled.

        Reads persisted settings; returns None when disabled so latency tests
        keep the standard (non-spoofed) path.
        """
        if not ConnectionTester._is_sni_spoof_enabled():
            return None
        try:
            from src.core.constants import CONFIG_DIR
            from src.repositories.settings_repository import SettingsRepository

            repo = SettingsRepository(CONFIG_DIR)
            host = repo.get_sni_listen_host()
            port = repo.get_sni_listen_port()
            if not host or not port:
                return None
            return {"host": host, "port": port}
        except Exception as e:
            logger.debug(f"[ConnectionTester] SNI spoof endpoint read failed: {e}")
            return None

    @staticmethod
    def _sni_spoof_probe(sni: dict) -> Tuple[bool, int]:
        """Probe the SNI-spoof relay END-TO-END (real TTFB), not loopback connect.

        A plain ``connect`` to 127.0.0.1:LISTEN_PORT is answered instantly by the
        local listener and reported a fake 0-1ms ping. Here we instead connect to
        the relay, send a small probe that it forwards to CONNECT_IP, then wait
        for the FIRST byte back from the real server. The measured latency is the
        relay→server→back round trip (TTFB), and readings below SNI_PROBE_MIN_MS
        (loopback-only, implausible across the internet) are rejected as invalid.
        """
        sock = None
        try:
            sock = socket.create_connection((sni["host"], sni["port"]), timeout=CONNECT_TIMEOUT)
            sock.settimeout(CONNECT_TIMEOUT)
            start_time = time.monotonic()
            sock.sendall(SNI_PROBE_PAYLOAD)
            data = sock.recv(1)
            if not data:
                return False, 999999
            latency = int(round((time.monotonic() - start_time) * 1000))
            if latency < SNI_PROBE_MIN_MS:
                # Loopback-only round trip — never a genuine internet RTT.
                logger.debug(
                    f"[ConnectionTester] SNI-spoof latency {latency}ms < "
                    f"{SNI_PROBE_MIN_MS}ms — rejecting loopback-only reading"
                )
                return False, 999999
            return True, latency
        except Exception as e:
            logger.debug(f"[ConnectionTester] SNI-spoof relay probe failed: {e}")
            return False, 999999
        finally:
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass

    @staticmethod
    def test_connection_sync(
        profile_config: dict,
        fetch_country: bool = False,
        socks_port: int = 0,
        timeout: Optional[float] = None,
    ) -> Tuple[bool, str, Optional[dict]]:
        """
        Test connection for a profile synchronously.

        When *socks_port* is > 0 the test is performed through an existing Xray
        SOCKS proxy directly (avoids spawning a second Xray that would be
        disrupted by the sing-box TUN on Windows). *timeout* caps the whole
        check; callers that retry pass their remaining budget so retries do not
        multiply startup time.

        Returns (success, latency_ms_str, country_data).
        country_data is {'code': 'XX', 'name': 'Country'} or None.
        This must be run in a thread.
        """
        # ── SNI Spoof gate (applies to BOTH SOCKS-proxy and Direct modes) ──
        # When SNI Spoofing is enabled, ping/latency must probe THROUGH the
        # spoof relay (127.0.0.1:LISTEN_PORT -> CONNECT_IP), never a bare direct
        # connection to a possibly-filtered server. Direct probing of a filtered
        # server timeouts — the very thing spoofing is meant to bypass — so the
        # relay handshake is the only real "connection alive" signal.
        #
        # Explicit status guard: Check if SNI Spoof is enabled before probing relay or touching port 40443.
        # If disabled: immediately bypass relay probing and run standard probe path.
        # Only when enabled: probe the local relay.
        from src.services.sni_spoof.dial_mode import get_outbound_dial_mode, validate_config_dial_modes

        dial_ok, dial_errors = validate_config_dial_modes(profile_config)
        if not dial_ok:
            logger.error(f"[ConnectionTester] Invalid native dialMode in ping config: {'; '.join(dial_errors)}")
            return False, t("connection.invalid_config"), None

        # Only check the target proxy outbound that legacy SNI Spoof would redirect.
        legacy_target = None
        if "outbounds" in profile_config:
            legacy_target = next(
                (
                    out
                    for out in profile_config["outbounds"]
                    if isinstance(out, dict)
                    and (
                        out.get("tag") == "proxy"
                        or out.get("protocol") not in ["freedom", "direct", "blackhole", "dns"]
                    )
                ),
                None,
            )
        elif "protocol" in profile_config:
            legacy_target = profile_config

        target_has_dial_mode = get_outbound_dial_mode(legacy_target) is not None if legacy_target else False

        if ConnectionTester._is_sni_spoof_enabled():
            if target_has_dial_mode:
                logger.error(
                    "[ConnectionTester] Legacy SNI Spoof relay conflicts with native Xray sockopt.dialMode "
                    "on the target outbound."
                )
                return False, t("connection.invalid_config"), None
            sni = ConnectionTester._sni_spoof_endpoint()
            if sni:
                ok, latency = ConnectionTester._sni_spoof_probe(sni)
                if ok:
                    logger.info(
                        f"[ConnectionTester] SNI-spoof probe verified via relay "
                        f"{sni['host']}:{sni['port']} ({latency}ms)"
                    )
                    return (True, t("connection.latency_ms", value=latency), None)
                # Relay not reachable right now — fall through to the standard path
                # rather than reporting a false failure.
                logger.debug(
                    f"[ConnectionTester] SNI-spoof relay unavailable "
                    f"({sni['host']}:{sni['port']}) — falling back to standard probe"
                )

        # ── SOCKS proxy mode (bypass TUN interference on Windows) ──
        # For the real end-to-end check we route an HTTP/generate_204 probe
        # through the existing SOCKS proxy. A bare TCP connect to the proxy port
        # does NOT prove the tunnel routes data, so no TCP-only fallback is used:
        # if the HTTP probe cannot reach a remote endpoint, the check fails.
        if socks_port:
            from src.utils.network_utils import NetworkUtils

            start_time = time.time()
            if NetworkUtils.check_proxy_connectivity(socks_port, timeout=timeout or CONNECT_TIMEOUT):
                latency = int((time.time() - start_time) * 1000)
                logger.info(f"[ConnectionTester] SOCKS proxy verified at 127.0.0.1:{socks_port} ({latency}ms)")
                return (True, t("connection.latency_ms", value=latency), None)

            logger.warning(f"[ConnectionTester] HTTP health check failed through SOCKS proxy {socks_port}")
            return False, t("connection.conn_error"), None

        # ── Direct Xray instance mode (proxy mode / Linux) ──
        # Find the primary proxy outbound (vmess/vless/etc) and any auxiliary outbounds
        target_outbound = None
        extra_outbounds = []
        if "outbounds" in profile_config:
            for out in profile_config["outbounds"]:
                if out.get("tag") == "proxy" or out.get("protocol") not in ["freedom", "direct", "blackhole", "dns"]:
                    target_outbound = out
                    break

            if target_outbound:
                for out in profile_config["outbounds"]:
                    if out is not target_outbound and out.get("tag") not in ["direct", "block"]:
                        extra_outbounds.append(out)

        if not target_outbound:
            if "protocol" in profile_config:
                target_outbound = profile_config
            else:
                return False, t("connection.invalid_config"), None

        # Check for attached _ech_outbound if not already collected
        if target_outbound and "_ech_outbound" in target_outbound:
            ech_ob = target_outbound["_ech_outbound"]
            if isinstance(ech_ob, dict) and ech_ob not in extra_outbounds:
                extra_outbounds.append(ech_ob)

        port = ConnectionTester._find_free_port()
        config_path = ConnectionTester._create_temp_config(port, target_outbound, extra_outbounds=extra_outbounds)

        if not config_path:
            return False, t("connection.error"), None

        process = None
        try:
            cmd = [XRAY_EXECUTABLE, "run", "-c", config_path]

            from src.platform.factory import get_process_adapter

            process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                startupinfo=get_process_adapter().get_startupinfo(),
                creationflags=get_process_adapter().get_subprocess_flags(),
            )

            time.sleep(XRAY_SPAWN_WARMUP)

            if process.poll() is not None:
                return False, t("connection.core_failed"), None

            proxies = {
                "http": f"http://127.0.0.1:{port}",
                "https": f"http://127.0.0.1:{port}",
            }

            # v2rayNG-style probe: 204 No-Content endpoint, headers only. A single
            # retry rides out transient stalls; each request is bounded by the 3s
            # CONNECT_TIMEOUT and the probe never downloads a response body.
            for attempt in range(2):
                ok, latency = ConnectionTester._probe_204(proxies, timeout=CONNECT_TIMEOUT)
                if ok:
                    country_data = None
                    if fetch_country:
                        try:
                            geo_resp = requests.get(
                                GEOIP_API_URL,
                                proxies=proxies,
                                timeout=GEOIP_API_TIMEOUT,
                            )
                            if geo_resp.status_code == 200:
                                gdata = geo_resp.json()
                                if gdata.get("status") == "success":
                                    country_data = {
                                        "country_code": gdata.get("countryCode"),
                                        "country_name": gdata.get("country"),
                                        "city": gdata.get("city"),
                                    }
                        except Exception:
                            pass  # country fetch is best-effort

                    return (
                        True,
                        t("connection.latency_ms", value=latency),
                        country_data,
                    )
                if attempt == 0:
                    time.sleep(0.3)

            return False, t("connection.conn_error"), None

        except Exception:
            return False, t("connection.error"), None
        finally:
            # 4. Cleanup
            if process:
                process.terminate()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()

            if os.path.exists(config_path):
                try:
                    os.remove(config_path)
                except Exception:
                    pass

    @staticmethod
    def test_connection(profile_config: dict, callback, fetch_country: bool = False):
        """Run test in a dedicated thread and invoke callback(success, result_str, country_data)."""

        def _wrapper():
            success, result, country_data = ConnectionTester.test_connection_sync(profile_config, fetch_country)
            if callback:
                callback(success, result, country_data)

        threading.Thread(target=_wrapper, daemon=True).start()
