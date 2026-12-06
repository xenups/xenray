"""Network, DNS, Routing, LAN, SNI, and Statistics backend commands."""

from __future__ import annotations

from typing import Any

from src.backend.protocol import ERR_VALIDATION, ProtocolError
from src.backend.runtime import BackendRuntime
from src.services.system.lan_service import LanService


def handle_stats_get(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    return {"stats": runtime.network_stats.get_stats()}


def handle_stats_subscribe(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    subscribed = bool(payload.get("subscribed", True))
    runtime.set_stats_subscribed(subscribed)
    return {"subscribed": subscribed}


def handle_dns_get(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    return {"servers": runtime.app_context.dns.load()}


def handle_dns_update(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    servers = payload.get("servers")
    if not isinstance(servers, list):
        raise ProtocolError(ERR_VALIDATION, "servers must be a list")
    runtime.app_context.dns.save(servers)
    return {"servers": runtime.app_context.dns.load()}


def handle_routing_get(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "rules": runtime.app_context.routing.load_rules(),
        "toggles": runtime.app_context.routing.load_toggles(),
        "routing_country": runtime.app_context.settings.get_routing_country(),
        "direct_country": runtime.app_context.settings.get_direct_country(),
    }


def handle_routing_update(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    if "rules" in payload:
        if not isinstance(payload["rules"], dict):
            raise ProtocolError(ERR_VALIDATION, "rules must be an object")
        runtime.app_context.routing.save_rules(payload["rules"])
    if "toggles" in payload and isinstance(payload["toggles"], dict):
        for k, v in payload["toggles"].items():
            runtime.app_context.routing.save_toggle(str(k), bool(v))
    if "routing_country" in payload:
        runtime.app_context.settings.set_routing_country(payload["routing_country"])
    if "direct_country" in payload:
        runtime.app_context.settings.set_direct_country(payload["direct_country"])
    return handle_routing_get(runtime, {})


def handle_lan_get_status(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    enabled = runtime.app_context.settings.get_allow_lan()
    ip = LanService.get_real_physical_lan_ip()
    socks_port = runtime.app_context.settings.get_proxy_port()
    http_port = runtime.app_context.settings.get_http_port()
    proxy_uri = f"socks5://{ip}:{socks_port}" if ip else None
    qr = LanService.generate_qr_base64(proxy_uri) if (enabled and proxy_uri) else None
    return {
        "enabled": enabled,
        "lan_ip": ip,
        "socks_port": socks_port,
        "http_port": http_port,
        "proxy_uri": proxy_uri,
        "qr_base64": qr,
    }


def handle_lan_enable(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    runtime.app_context.settings.set_allow_lan(True)
    return handle_lan_get_status(runtime, {})


def handle_lan_disable(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    runtime.app_context.settings.set_allow_lan(False)
    return handle_lan_get_status(runtime, {})


def _sni_status(runtime: BackendRuntime) -> dict[str, Any]:
    s = runtime.app_context.settings
    return {
        "enabled": s.get_sni_spoof_enabled(),
        "running": runtime.sni_service.running,
        "fake_sni": s.get_sni_fake_sni(),
        "connect_ip": s.get_sni_connect_ip(),
        "connect_port": s.get_sni_connect_port(),
        "listen_host": s.get_sni_listen_host(),
        "listen_port": s.get_sni_listen_port(),
    }


def handle_sni_get_status(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    return _sni_status(runtime)


def handle_sni_update(runtime: BackendRuntime, payload: dict[str, Any]) -> dict[str, Any]:
    s = runtime.app_context.settings
    if "fake_sni" in payload:
        s.set_sni_fake_sni(str(payload["fake_sni"]))
    if "connect_ip" in payload:
        s.set_sni_connect_ip(str(payload["connect_ip"]))
    if "connect_port" in payload:
        s.set_sni_connect_port(int(payload["connect_port"]))
    if "listen_host" in payload:
        s.set_sni_listen_host(str(payload["listen_host"]))
    if "listen_port" in payload:
        s.set_sni_listen_port(int(payload["listen_port"]))
    if "enabled" in payload:
        enabled = bool(payload["enabled"])
        s.set_sni_spoof_enabled(enabled)
        if enabled and not runtime.sni_service.running:
            runtime.sni_service.start()
        elif not enabled and runtime.sni_service.running:
            runtime.sni_service.stop()
    return _sni_status(runtime)


COMMANDS = {
    "statistics.get": handle_stats_get,
    "statistics.subscribe": handle_stats_subscribe,
    "dns.get": handle_dns_get,
    "dns.update": handle_dns_update,
    "routing.get": handle_routing_get,
    "routing.update": handle_routing_update,
    "lan.get_status": handle_lan_get_status,
    "lan.enable": handle_lan_enable,
    "lan.disable": handle_lan_disable,
    "sni.get_status": handle_sni_get_status,
    "sni.update": handle_sni_update,
}
