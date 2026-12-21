"""VLESS protocol parser and generator."""

from __future__ import annotations

import json
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from loguru import logger

from src.core.parsers.base import (
    DEFAULT_ENCRYPTION,
    DEFAULT_FINGERPRINT,
    DEFAULT_NETWORK,
    DEFAULT_PATH,
    DEFAULT_PORT,
    DEFAULT_SECURITY,
    UUID_PATTERN,
    VALID_NETWORKS,
    VALID_SECURITY,
    _cast_value,
    _expand_fm_to_params,
    _get_cipher_suites,
    _maybe_split,
    _nest_xhttp_extra,
    _route_fm_params,
    _route_xhttp_params,
    _validate_fingerprint,
    build_minimal_config,
)
from src.utils.ip_classification import parse_endpoint


class VlessParser:
    """Parses and generates VLESS configurations."""

    @staticmethod
    def parse(link: str) -> Dict[str, Any]:
        """Parse VLESS link into Xray configuration."""
        if not link or not isinstance(link, str):
            raise ValueError("Link must be a non-empty string")

        link = link.strip()
        if not link.startswith("vless://"):
            raise ValueError("Invalid VLESS link: must start with 'vless://'")

        try:
            parsed = urllib.parse.urlparse(link)
        except Exception as e:
            raise ValueError(f"Failed to parse URL: {e}") from e

        if "@" in parsed.netloc:
            try:
                user_id, host_port = parsed.netloc.split("@", 1)
            except ValueError as e:
                raise ValueError("Invalid VLESS link: malformed netloc") from e
            if not UUID_PATTERN.match(user_id):
                logger.warning(f"UUID format may be invalid: {user_id}")
        else:
            user_id = "00000000-0000-0000-0000-000000000000"
            host_port = parsed.netloc
            logger.debug("VLESS link without UUID — using zero-UUID placeholder")

        endpoint = parse_endpoint(host_port) if host_port else None
        if endpoint is None:
            missing_host = not host_port.partition(":")[0]
            if missing_host:
                raise ValueError("Invalid VLESS link: missing address")
            raise ValueError(f"Invalid port in link: {host_port}")
        address, endpoint_port = endpoint
        if endpoint_port is not None and not 1 <= endpoint_port <= 65535:
            raise ValueError(f"Invalid port number: {endpoint_port}")
        port = endpoint_port if endpoint_port is not None else DEFAULT_PORT

        if not address:
            raise ValueError("Invalid VLESS link: missing address")

        # Reject malformed percent-encoding in query parameters (e.g. %ZZ, %2)
        if re.search(r"%(?![0-9a-fA-F]{2})", parsed.query):
            raise ValueError("Malformed percent-encoding in query parameters")

        try:
            raw_params = urllib.parse.parse_qs(parsed.query)
        except Exception as e:
            raise ValueError(f"Failed to parse query parameters: {e}") from e

        def get_param(key: str, default: Optional[str] = None) -> Optional[str]:
            values = raw_params.get(key)
            return values[0] if values and len(values) > 0 else default

        name = urllib.parse.unquote(parsed.fragment) if parsed.fragment else "VLESS Server"
        encryption = get_param("encryption", DEFAULT_ENCRYPTION)

        security = get_param("security", DEFAULT_SECURITY)
        if security not in VALID_SECURITY:
            logger.warning(f"Unknown security: {security}, using default")
            security = DEFAULT_SECURITY

        sni = get_param("sni")
        fp = _validate_fingerprint(get_param("fp") or "")
        flow = get_param("flow", "")
        if flow in ("xtls-rprx-origin", "xtls-rprx-direct"):
            logger.warning(f"Legacy flow '{flow}' is deprecated in modern Xray-core; converting to xtls-rprx-vision")
            flow = "xtls-rprx-vision"
        allow_insecure = get_param("allowInsecure", get_param("insecure", "0")) == "1"

        outbound: Dict[str, Any] = {
            "tag": "proxy",
            "protocol": "vless",
            "settings": {
                "address": address,
                "port": port,
                "id": user_id,
                "encryption": encryption,
                "flow": flow,
            },
            "streamSettings": {
                "network": get_param("type", DEFAULT_NETWORK),
                "security": security,
            },
        }

        if "vision" in flow:
            outbound["mux"] = {"enabled": False}

        dial_mode = get_param("dialMode")
        if dial_mode:
            outbound["streamSettings"].setdefault("sockopt", {})["dialMode"] = dial_mode

        network = get_param("type", outbound["streamSettings"]["network"])
        if network not in VALID_NETWORKS:
            logger.warning(f"Unknown network type: {network}, using default")
            network = DEFAULT_NETWORK
            outbound["streamSettings"]["network"] = network

        # TLS settings
        if security == "tls":
            tls_settings: Dict[str, Any] = {
                "serverName": sni or address,
                "allowInsecure": allow_insecure,
            }
            alpn_raw = get_param("alpn")
            if alpn_raw:
                alpn_list = _maybe_split("alpn", alpn_raw)
                if isinstance(alpn_list, list) and alpn_list:
                    tls_settings["alpn"] = alpn_list
            if fp:
                tls_settings["fingerprint"] = fp
            cipher = _get_cipher_suites(get_param)
            if cipher:
                tls_settings["cipherSuites"] = cipher

            # ECH (Encrypted Client Hello)
            ech = get_param("ech")
            if ech:
                try:
                    ech_decoded = urllib.parse.unquote(ech)
                    tls_settings["echConfigList"] = ech_decoded
                    ech_force = get_param("echForceQuery")
                    if ech_force:
                        tls_settings["echForceQuery"] = _cast_value(ech_force)
                    ech_sockopt_raw = get_param("echSockopt")
                    if ech_sockopt_raw:
                        try:
                            decoded = urllib.parse.unquote(ech_sockopt_raw)
                            ech_sockopt = json.loads(decoded)
                            if isinstance(ech_sockopt, dict):
                                tls_settings["echSockopt"] = ech_sockopt
                        except (json.JSONDecodeError, ValueError):
                            logger.warning(f"Failed to parse echSockopt: {ech_sockopt_raw}")
                    logger.info(f"[TLS] ECH enabled with config: {ech_decoded}")
                except Exception as e:
                    logger.warning(f"Failed to configure ECH: {e}")

            outbound["streamSettings"]["tlsSettings"] = tls_settings

        # ECH Outbound (e.g. tls-repack-dns)
        ech_outbound_obj: Optional[Dict[str, Any]] = None
        ech_outbound_raw = get_param("echOutbound") or get_param("ech_outbound")
        if ech_outbound_raw:
            try:
                try:
                    parsed_json = json.loads(ech_outbound_raw)
                except (json.JSONDecodeError, ValueError):
                    parsed_json = json.loads(urllib.parse.unquote(ech_outbound_raw))
            except Exception as e:
                raise ValueError(f"Invalid echOutbound: malformed JSON: {e}") from e

            if not isinstance(parsed_json, dict):
                raise ValueError("Invalid echOutbound: must be a JSON object")

            ob_tag = parsed_json.get("tag")
            if not ob_tag or not isinstance(ob_tag, str) or not ob_tag.strip():
                raise ValueError("Invalid echOutbound: missing or empty 'tag'")
            ob_tag = ob_tag.strip()

            ob_proto = parsed_json.get("protocol")
            if not ob_proto or not isinstance(ob_proto, str) or not ob_proto.strip():
                raise ValueError("Invalid echOutbound: missing or empty 'protocol'")

            if ob_tag == outbound.get("tag"):
                raise ValueError(f"Invalid echOutbound: tag '{ob_tag}' collides with primary outbound tag")

            if "settings" in parsed_json and not isinstance(parsed_json["settings"], dict):
                raise ValueError("Invalid echOutbound: 'settings' must be an object")

            if "streamSettings" in parsed_json and not isinstance(parsed_json["streamSettings"], dict):
                raise ValueError("Invalid echOutbound: 'streamSettings' must be an object")

            ech_outbound_obj = parsed_json

            # Link with primary outbound TLS settings if security == 'tls'
            if security == "tls":
                tls_settings = outbound["streamSettings"].setdefault("tlsSettings", {})
                sockopt = tls_settings.setdefault("echSockopt", {})
                if not sockopt.get("dialerProxy"):
                    sockopt["dialerProxy"] = ob_tag

        # Reality settings
        if security == "reality":
            pbk = get_param("pbk", "")
            sid_raw = get_param("sid", "")

            if not pbk:
                raise ValueError("Reality configuration missing required 'pbk' parameter")
            if not sni:
                raise ValueError("Reality configuration missing required 'sni' parameter")

            # Outbound REALITY client requires single string "shortId".
            # "shortIds" is an inbound-only field; passing it to outbound causes Xray-core to fail with:
            # 'non-empty "shortIds", please use "shortId" instead'
            sid = sid_raw.split(",")[0].strip() if sid_raw else ""
            reality_settings: Dict[str, Any] = {
                "show": False,
                "serverName": sni,
                "publicKey": pbk,
                "shortId": sid,
                "fingerprint": fp or DEFAULT_FINGERPRINT,
            }
            pqv = get_param("pqv")
            if pqv:
                reality_settings["mldsa65Verify"] = pqv

            spx = get_param("spx")
            if spx:
                reality_settings["spiderX"] = spx
            cipher = _get_cipher_suites(get_param)
            if cipher:
                reality_settings["cipherSuites"] = cipher

            outbound["streamSettings"]["realitySettings"] = reality_settings

        # FinalMask
        flat_params = {k: v[0] for k, v in raw_params.items() if v}
        finalmask = _route_fm_params(flat_params)

        fm_json_raw = get_param("fm")
        if fm_json_raw:
            try:
                try:
                    fm_json = json.loads(fm_json_raw)
                except json.JSONDecodeError:
                    fm_json = json.loads(urllib.parse.unquote(fm_json_raw))
                if isinstance(fm_json, dict):
                    for key in ("tcp", "udp", "quicParams"):
                        if key in fm_json:
                            finalmask[key] = fm_json[key]
                    logger.info(f"[FinalMask] Applied JSON fm param: {list(fm_json.keys())}")
            except (json.JSONDecodeError, ValueError) as e:
                logger.warning(f"Failed to parse JSON fm param: {e}")

        if finalmask:
            outbound["streamSettings"]["finalmask"] = finalmask
            logger.info(f"[FinalMask] Configured traffic camouflage: {list(finalmask.keys())}")

        # Transport-specific settings
        host_param = get_param("host")

        if network in ("xhttp", "splithttp"):
            outbound["streamSettings"]["network"] = "xhttp"
            if not host_param:
                if sni and address != sni:
                    host_param = sni
                else:
                    host_param = address

            xhttp_settings: Dict[str, Any] = {
                "path": get_param("path", DEFAULT_PATH),
                "host": host_param,
            }

            xhttp_dynamic = _route_xhttp_params(flat_params)
            xhttp_settings.update(xhttp_dynamic)

            extra_raw = get_param("extra")
            if extra_raw:
                try:
                    try:
                        extra_json = json.loads(extra_raw)
                    except json.JSONDecodeError:
                        extra_json = json.loads(urllib.parse.unquote(extra_raw))
                    if isinstance(extra_json, dict):
                        xhttp_settings["extra"] = extra_json
                        logger.info(f"[XHTTP] Applied extra JSON: {list(extra_json.keys())}")
                except (json.JSONDecodeError, ValueError) as e:
                    logger.warning(f"Failed to parse extra JSON: {e}")

            _nest_xhttp_extra(xhttp_settings)
            outbound["streamSettings"]["xhttpSettings"] = xhttp_settings

        elif network == "ws":
            if not host_param:
                if sni and address != sni:
                    host_param = sni
                else:
                    host_param = address
            outbound["streamSettings"]["wsSettings"] = {
                "path": get_param("path", DEFAULT_PATH),
                "headers": {"Host": host_param},
            }

        elif network == "grpc":
            service_name = get_param("serviceName", "")
            outbound["streamSettings"]["grpcSettings"] = {"serviceName": service_name}

        elif network == "httpupgrade":
            outbound["streamSettings"]["network"] = "httpupgrade"
            if not host_param:
                if sni and address != sni:
                    host_param = sni
                else:
                    host_param = address
            outbound["streamSettings"]["httpupgradeSettings"] = {
                "path": get_param("path", DEFAULT_PATH),
                "host": host_param,
            }

        elif network == "http":
            outbound["streamSettings"]["network"] = "http"
            outbound["streamSettings"]["httpSettings"] = {
                "path": get_param("path", DEFAULT_PATH),
                "host": host_param or address,
            }

        elif network in ("quic", "h3"):
            outbound["streamSettings"]["network"] = "quic"
            quic_settings: Dict[str, Any] = {
                "security": get_param("quicSecurity", "none"),
                "key": get_param("key", ""),
                "type": get_param("headerType", "none"),
            }
            if quic_settings["security"] == "none" and not quic_settings["key"]:
                quic_settings.pop("key", None)
            if quic_settings["type"] == "none":
                quic_settings.pop("type", None)
            outbound["streamSettings"]["quicSettings"] = quic_settings

        extra_outbounds = [ech_outbound_obj] if ech_outbound_obj else []
        return {"name": name, "config": build_minimal_config(outbound, extra_outbounds=extra_outbounds)}

    @staticmethod
    def generate(outbound: dict, name: str, ech_outbound: Optional[dict] = None) -> str:
        """Generate a VLESS share link from outbound config."""
        settings = outbound.get("settings", {})
        stream = outbound.get("streamSettings", {})
        if "vnext" in settings and settings["vnext"]:
            vnext = settings["vnext"][0]
            user = vnext.get("users", [{}])[0]
            uuid = user.get("id", "")
            address = vnext.get("address", "")
            port = vnext.get("port", 443)
            flow = user.get("flow", "")
            encryption = user.get("encryption", "none")
        else:
            uuid = settings.get("id", "")
            address = settings.get("address", "")
            port = settings.get("port", 443)
            flow = settings.get("flow", "")
            encryption = settings.get("encryption", "none")
        security = stream.get("security", "none")
        network = stream.get("network", "tcp")

        params: List[str] = []
        params.append(f"type={network}")
        if security != "none":
            params.append(f"security={security}")
        if flow:
            params.append(f"flow={flow}")
        if encryption and encryption != "none":
            params.append(f"encryption={encryption}")

        if network in ("ws", "xhttp"):
            if network == "ws":
                ws = stream.get("wsSettings", {})
                params.append(f"path={urllib.parse.quote(ws.get('path', '/'))}")
                host = ws.get("headers", {}).get("Host", "")
                if host:
                    params.append(f"host={host}")
            else:  # xhttp
                xh = stream.get("xhttpSettings", {})
                params.append(f"path={urllib.parse.quote(xh.get('path', '/'))}")
                host = xh.get("host", "")
                if host:
                    params.append(f"host={host}")
                mode = xh.get("mode")
                if mode:
                    params.append(f"mode={mode}")
                extra = xh.get("extra")
                if extra:
                    params.append(f"extra={urllib.parse.quote(json.dumps(extra), safe='')}")
        elif network == "grpc":
            grpc = stream.get("grpcSettings", {})
            service = grpc.get("serviceName", "")
            if service:
                params.append(f"serviceName={service}")

        if security == "tls":
            tls = stream.get("tlsSettings", {})
            params.append(f"sni={tls.get('serverName', '')}")
            if tls.get("fingerprint"):
                params.append(f"fp={tls.get('fingerprint')}")
            if tls.get("alpn"):
                params.append(f"alpn={','.join(tls['alpn'])}")
            if tls.get("cipherSuites"):
                params.append(f"cs={tls['cipherSuites']}")
            ech = tls.get("echConfigList") or tls.get("echConfig")
            if ech:
                if isinstance(ech, list):
                    ech = ",".join(ech)
                params.append(f"ech={urllib.parse.quote(str(ech), safe='')}")
            ech_sockopt = tls.get("echSockopt")
            if ech_sockopt and isinstance(ech_sockopt, dict):
                params.append(f"echSockopt={urllib.parse.quote(json.dumps(ech_sockopt), safe='')}")
        elif security == "reality":
            reality = stream.get("realitySettings", {})
            params.append(f"sni={reality.get('serverName', '')}")
            params.append(f"pbk={reality.get('publicKey', '') or reality.get('password', '')}")
            sid = reality.get("shortId")
            if not sid:
                sid_list = reality.get("shortIds", [])
                sid = ",".join(sid_list) if isinstance(sid_list, list) else str(sid_list)
            if sid:
                params.append(f"sid={sid}")
            if reality.get("fingerprint"):
                params.append(f"fp={reality.get('fingerprint')}")
            if reality.get("spiderX"):
                params.append(f"spx={reality.get('spiderX')}")
            if reality.get("cipherSuites"):
                params.append(f"cs={reality['cipherSuites']}")
            pqv = reality.get("mldsa65Verify") or reality.get("pqv", "")
            if pqv:
                params.append(f"pqv={pqv}")

        finalmask = stream.get("finalmask", {})
        flat_fm = _expand_fm_to_params(finalmask)
        if flat_fm:
            test_fm = _route_fm_params({p.split("=", 1)[0]: p.split("=", 1)[1] for p in flat_fm if "=" in p})
            if test_fm == finalmask:
                params.extend(flat_fm)
            else:
                params.append(f"fm={urllib.parse.quote(json.dumps(finalmask), safe='')}")

        if not ech_outbound and "_ech_outbound" in outbound:
            ech_outbound = outbound["_ech_outbound"]

        if ech_outbound and isinstance(ech_outbound, dict):
            params.append(f"echOutbound={urllib.parse.quote(json.dumps(ech_outbound), safe='')}")

        sockopt = stream.get("sockopt", {})
        if isinstance(sockopt, dict) and sockopt.get("dialMode"):
            params.append(f"dialMode={urllib.parse.quote(str(sockopt['dialMode']), safe='')}")

        query = "&".join(params)
        fragment = urllib.parse.quote(name)
        return f"vless://{uuid}@{address}:{port}?{query}#{fragment}"
