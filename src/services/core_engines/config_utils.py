"""Shared utility functions for Xray configuration processing."""
import ipaddress
from typing import Optional


def is_ip(address: str) -> bool:
    """Check if address is an IP (IPv4 or IPv6)."""
    try:
        ipaddress.ip_address(address)
        return True
    except ValueError:
        return False


def get_server_object(settings: dict) -> Optional[dict]:
    """Extract server object from flat or legacy nested outbound settings."""
    if not isinstance(settings, dict):
        return None
    if "address" in settings:
        return settings
    if "vnext" in settings and settings["vnext"]:
        return settings["vnext"][0]
    if "servers" in settings and settings["servers"]:
        return settings["servers"][0]
    return None


def normalize_outbound_for_xray_26(outbound: dict) -> dict:
    """Normalize an outbound dict to Xray-core v26.12.20 flat ``settings`` schema.

    Idempotent and non-destructive to ``streamSettings``, ``sockopt``, ``dialMode``,
    and ``mux``. Migrates legacy ``settings.vnext`` (VLESS, VMess) and
    ``settings.servers`` (Trojan, Shadowsocks, SOCKS, HTTP) to flat ``settings``.
    Raises ``ValueError`` for malformed or multi-server/multi-user legacy entries
    that cannot be represented without silent data loss in a single flat outbound.
    """
    if not isinstance(outbound, dict):
        return outbound
    settings = outbound.get("settings")
    if not isinstance(settings, dict):
        return outbound

    protocol = str(outbound.get("protocol") or "").lower()

    if protocol in ("vless", "vmess") and "vnext" in settings:
        vnext_list = settings.get("vnext")
        if not isinstance(vnext_list, list) or not vnext_list or not isinstance(vnext_list[0], dict):
            raise ValueError(
                f"Invalid {protocol} outbound: 'settings.vnext' must be a non-empty list of server objects."
            )
        if len(vnext_list) > 1:
            raise ValueError(
                f"Unsupported {protocol} outbound: legacy 'settings.vnext' has {len(vnext_list)} server entries, "
                f"but Xray-core v26.12.20 flat settings support only 1 server per outbound."
            )
        node = vnext_list[0]
        if ("address" in settings and settings["address"] != node.get("address")) or (
            "port" in settings and settings["port"] != node.get("port")
        ):
            raise ValueError(
                f"Ambiguous {protocol} outbound: conflicting top-level 'address'/'port' and 'settings.vnext'."
            )
        users = node.get("users")
        if users is not None:
            if not isinstance(users, list) or not users or not isinstance(users[0], dict):
                raise ValueError(
                    f"Invalid {protocol} outbound: 'settings.vnext[0].users' must be a non-empty list."
                )
            if len(users) > 1:
                raise ValueError(
                    f"Unsupported {protocol} outbound: legacy 'settings.vnext[0].users' has {len(users)} users, "
                    f"but Xray-core v26.12.20 flat settings support only 1 user per outbound."
                )

        flat = {k: v for k, v in settings.items() if k != "vnext"}
        if "address" in node:
            flat["address"] = node["address"]
        if "port" in node:
            flat["port"] = node["port"]
        if isinstance(users, list) and users:
            user = users[0]
            allowed_user_keys = (
                ("id", "encryption", "flow", "level", "email", "reverse", "seed", "testpre", "testseed")
                if protocol == "vless"
                else ("id", "security", "level", "email", "experiments")
            )
            for key in allowed_user_keys:
                if key in user and key not in flat:
                    flat[key] = user[key]
        outbound["settings"] = flat
        return outbound

    if protocol in ("trojan", "shadowsocks", "socks", "http") and "servers" in settings:
        servers_list = settings.get("servers")
        if not isinstance(servers_list, list) or not servers_list or not isinstance(servers_list[0], dict):
            raise ValueError(
                f"Invalid {protocol} outbound: 'settings.servers' must be a non-empty list of server objects."
            )
        if len(servers_list) > 1:
            raise ValueError(
                f"Unsupported {protocol} outbound: legacy 'settings.servers' has {len(servers_list)} server entries, "
                f"but Xray-core v26.12.20 flat settings support only 1 server per outbound."
            )
        srv = servers_list[0]
        if ("address" in settings and settings["address"] != srv.get("address")) or (
            "port" in settings and settings["port"] != srv.get("port")
        ):
            raise ValueError(
                f"Ambiguous {protocol} outbound: conflicting top-level 'address'/'port' and 'settings.servers'."
            )
        flat = {k: v for k, v in settings.items() if k != "servers"}
        for k, v in srv.items():
            if k == "users":
                if not isinstance(v, list) or not v or not isinstance(v[0], dict):
                    raise ValueError(f"Invalid {protocol} outbound: 'servers[0].users' must be a non-empty list.")
                if len(v) > 1:
                    raise ValueError(
                        f"Unsupported {protocol} outbound: 'servers[0].users' has {len(v)} users, "
                        f"but Xray-core v26.12.20 flat settings support only 1 user per outbound."
                    )
                for uk in ("user", "pass"):
                    if uk in v[0] and uk not in flat:
                        flat[uk] = v[0][uk]
            elif k not in flat:
                flat[k] = v
        outbound["settings"] = flat
        return outbound

    return outbound


def normalize_config_for_xray_26(config: dict) -> dict:
    """Normalize all outbounds in a config dict to Xray-core v26.12.20 flat schema."""
    if not isinstance(config, dict):
        return config
    for ob in config.get("outbounds", []):
        normalize_outbound_for_xray_26(ob)
    return config
