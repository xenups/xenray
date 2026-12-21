"""
Xray configuration processor service.

Orchestrates Xray configuration processing by delegating
DNS, TUN, and patching responsibilities to specialized classes.
"""

import copy
import json
import os
import socket
from typing import Optional

from loguru import logger

from src.core.app_context import AppContext
from src.core.constants import (
    CONFIG_ADDRESS,
    CONFIG_DEST_OVERRIDE,
    CONFIG_DOMAIN_STRATEGY,
    CONFIG_ENABLED,
    CONFIG_INBOUNDS,
    CONFIG_METADATA_ONLY,
    CONFIG_NETWORK,
    CONFIG_OUTBOUNDS,
    CONFIG_PORT,
    CONFIG_PROTOCOL,
    CONFIG_ROUTING,
    CONFIG_RULES,
    CONFIG_SETTINGS,
    CONFIG_SNIFFING,
    CONFIG_STREAM_SETTINGS,
    CONFIG_TAG,
    DOMAIN_ASIS,
    GEOSITE_PREFIX,
    MODE_PROXY,
    MODE_VPN,
    NETWORK_HTTP3,
    NETWORK_QUIC,
    NETWORK_TCP,
    OUTPUT_CONFIG_PATH,
    PROTOCOL_BLACKHOLE,
    PROTOCOL_FREEDOM,
    PROTOCOL_HTTP,
    PROTOCOL_HYSTERIA2,
    PROTOCOL_MASQUE,
    PROTOCOL_SHADOWSOCKS,
    PROTOCOL_SOCKS,
    PROTOCOL_TROJAN,
    PROTOCOL_VLESS,
    PROTOCOL_VMESS,
    PROTOCOL_WIREGUARD,
    RULE_FIELD,
    SNIFF_DEST_OVERRIDE,
    TAG_BLOCK,
    TAG_DIRECT,
    TAG_PROXY,
    XRAY_LOCATION_ASSET,
)
from src.services.connection.dns_configurator import DnsConfigurator
from src.services.connection.tun_injector import TunInjector, is_ip
from src.services.core_engines.config_patcher import ConfigPatcher
from src.services.core_engines.config_utils import normalize_config_for_xray_26
from src.utils.ip_classification import parse_endpoint
from src.utils.network_utils import NetworkUtils


class XrayConfigProcessor:
    """
    Orchestrates Xray configuration processing.

    Delegates DNS, TUN injection, and stream patching to
    specialized classes (DnsConfigurator, TunInjector, ConfigPatcher).
    """

    @staticmethod
    def save_config(config: dict, path: str = OUTPUT_CONFIG_PATH) -> bool:
        """Serialize and persist the processed Xray JSON configuration to disk."""
        try:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2)
            logger.debug(f"[XrayConfigProcessor] Config saved successfully to {path}")
            return True
        except Exception as e:
            logger.error(f"[XrayConfigProcessor] Failed to save Xray config to {path}: {e}")
            return False

    SUPPORTED_PROTOCOLS = [
        PROTOCOL_VLESS,
        PROTOCOL_VMESS,
        PROTOCOL_TROJAN,
        PROTOCOL_SHADOWSOCKS,
        PROTOCOL_HYSTERIA2,
        PROTOCOL_WIREGUARD,
        PROTOCOL_MASQUE,
    ]
    CHAINABLE_PROTOCOLS = {
        PROTOCOL_VLESS,
        PROTOCOL_VMESS,
        PROTOCOL_TROJAN,
        PROTOCOL_SHADOWSOCKS,
        PROTOCOL_SOCKS,
        PROTOCOL_HTTP,
        PROTOCOL_HYSTERIA2,
        PROTOCOL_MASQUE,
        "tuic",
        "wireguard",
    }
    DNS_TIMEOUT = 5.0

    def __init__(self, app_context: AppContext):
        self._app_context = app_context
        self._dns_configurator = DnsConfigurator(app_context)
        self._tun_injector = TunInjector(app_context)
        self._config_patcher = ConfigPatcher()

    # ------------------------------------------------------------------
    # Public API — preserved from previous interface
    # ------------------------------------------------------------------

    def process_config(self, config: dict, mode: str = MODE_PROXY, tun_plan=None) -> dict:
        """
        Process config for Xray usage.

        Args:
            config: Raw configuration
            mode: "proxy" or "vpn" — when "vpn", a native TUN inbound is injected
            tun_plan: TUN networks allocated once for this connection attempt;
                without one the injector reads host state itself

        Returns:
            Processed configuration
        """
        new_config = copy.deepcopy(config)

        from src.services.sni_spoof.dial_mode import (
            get_decoy_diagnostics_log_path,
            get_outbound_dial_mode,
            is_decoy_diagnostics_enabled,
            summarize_outbound_for_diagnostics,
            validate_config_dial_modes,
        )

        diag_enabled = is_decoy_diagnostics_enabled()
        if diag_enabled:
            diag_log_path = get_decoy_diagnostics_log_path()
            os.makedirs(os.path.dirname(diag_log_path), exist_ok=True)
            new_config["log"] = {"logLevel": "debug", "access": "none", "error": diag_log_path}
        else:
            new_config["log"] = {"loglevel": "warning", "access": "", "error": ""}

        os.environ["XRAY_LOCATION_ASSET"] = XRAY_LOCATION_ASSET

        self._ensure_inbounds(new_config)
        self._ensure_outbounds(new_config)
        normalize_config_for_xray_26(new_config)

        proxy_server_ips = self.get_proxy_server_ip(new_config)

        # Validate any native streamSettings.sockopt.dialMode already present in the
        # imported config (non-mutating: never inject, overwrite, or strip dialMode).
        if diag_enabled:
            for ob in new_config.get(CONFIG_OUTBOUNDS, []):
                if get_outbound_dial_mode(ob) is not None:
                    summary = summarize_outbound_for_diagnostics(
                        ob, bool(self._app_context.settings.get_sni_spoof_enabled())
                    )
                    logger.info(
                        "[DecoyDiagnostics] Imported dialMode detected — "
                        f"tag={summary['tag']} protocol={summary['protocol']} "
                        f"network={summary['network']} dialMode={summary['dial_mode']} "
                        f"serverName={summary['server_name']} "
                        f"legacy_sni_spoof={summary['legacy_sni_spoof_enabled']}"
                    )

        dial_ok, dial_errors = validate_config_dial_modes(new_config)
        if not dial_ok:
            msg = "; ".join(dial_errors)
            logger.error(f"[XrayConfigProcessor] Invalid native Xray dialMode configuration: {msg}")
            raise ValueError(msg)
        if diag_enabled:
            for ob in new_config.get(CONFIG_OUTBOUNDS, []):
                if get_outbound_dial_mode(ob) is not None:
                    logger.info(
                        f"[DecoyDiagnostics] dialMode validated for outbound '{ob.get('tag', '')}'"
                    )

        # Legacy SNI Spoof (transparent relay): rewrite the selected proxy outbound's
        # dial address to 127.0.0.1:LISTEN_PORT so Xray's connection flows through
        # the local relay. Runs AFTER get_proxy_server_ip so DNS/TUN handling still
        # sees real IPs. Errors while reading settings or resolving/validating the
        # target outbound propagate explicitly rather than being silently swallowed.
        if self._app_context.settings.get_sni_spoof_enabled():
            target_outbound, target_entry = self._select_legacy_redirect_target(new_config)
            if target_outbound is None or target_entry is None:
                logger.warning(
                    "[XrayConfigProcessor] Legacy SNI Spoof relay is enabled, but no redirectable proxy outbound "
                    "with a server address was found; leaving outbounds unchanged."
                )
            else:
                existing_dial_mode = get_outbound_dial_mode(target_outbound)
                if existing_dial_mode:
                    msg = (
                        f"Legacy SNI Spoof relay cannot be enabled on outbound "
                        f"'{target_outbound.get('tag', '')}' because it already configures native "
                        f"Xray sockopt.dialMode '{existing_dial_mode}'."
                    )
                    logger.error(f"[XrayConfigProcessor] {msg}")
                    raise ValueError(msg)

                listen_port = self._app_context.settings.get_sni_listen_port()
                self._redirect_proxy_outbounds(new_config, listen_port, target=(target_outbound, target_entry))
        routing_rules = None
        if hasattr(self._app_context, "routing"):
            routing_rules = self._app_context.routing.load_rules()

        self._dns_configurator.configure(
            new_config,
            mode=mode,
            proxy_server_ips=proxy_server_ips,
            routing_rules=routing_rules,
        )

        default_cipher = self._app_context.settings.get_cipher_suites()
        self._config_patcher.safe_patch(new_config, default_cipher_suites=default_cipher)

        if mode == MODE_VPN:
            is_quic = self.is_quic_transport(new_config)
            mtu_mode = "quic_safe" if is_quic else "auto"
            optimal_mtu = NetworkUtils.detect_optimal_mtu(mtu_mode=mtu_mode)
            routing_country = ""
            if hasattr(self._app_context, "settings"):
                routing_country = self._app_context.settings.get_routing_country()
            dns_servers = self._dns_configurator.build_tun_servers()
            self._tun_injector.inject(
                new_config,
                dns_servers=dns_servers,
                mtu=optimal_mtu,
                routing_country=routing_country,
                routing_rules=routing_rules,
                proxy_server_ips=proxy_server_ips,
                plan=tun_plan,
            )
        else:
            # Proxy mode: inject routing rules directly into Xray routing table
            toggles = self._app_context.routing.load_toggles() if hasattr(self._app_context, "routing") else {}
            self._inject_proxy_routing_rules(new_config, routing_rules=routing_rules, toggles=toggles)

        if diag_enabled:
            for ob in new_config.get(CONFIG_OUTBOUNDS, []):
                dm = get_outbound_dial_mode(ob)
                if dm is not None:
                    logger.info(
                        f"[DecoyDiagnostics] Final Xray config preserves dialMode='{dm}' "
                        f"on outbound '{ob.get('tag', '')}'; Xray log={new_config['log']['error']}"
                    )

        new_config["schema_version"] = 2
        return new_config

    def build_chain_config(self, chain_profile: dict) -> tuple[bool, Optional[dict], str]:
        """Build a complete Xray configuration for a chain of servers."""
        try:
            items = chain_profile.get("items", [])
            if not items or len(items) < 2:
                return False, None, "Chain must have at least 2 servers"

            resolved_items = []
            for item in items:
                if isinstance(item, str):
                    profile = self._app_context.get_profile_by_id(item)
                    if profile:
                        resolved_items.append(profile)
                    else:
                        logger.warning(f"Chain item not found: {item}")
                elif isinstance(item, dict):
                    resolved_items.append(item)

            if len(resolved_items) < 2:
                return False, None, "Chain has insufficient valid servers"

            chain_outbounds = []
            for i, node in enumerate(resolved_items):
                node_config = node.get("config", {})
                outbounds = node_config.get(CONFIG_OUTBOUNDS, [])
                proxy_out = next(
                    (o for o in outbounds if o.get(CONFIG_PROTOCOL) in self.CHAINABLE_PROTOCOLS),
                    None,
                )

                if not proxy_out:
                    return (
                        False,
                        None,
                        f"Node {i + 1} ({node.get('name')}) has no valid proxy outbound",
                    )

                outbound = copy.deepcopy(proxy_out)
                outbound[CONFIG_TAG] = f"proxy_{i}"
                chain_outbounds.append(outbound)

            for i in range(1, len(chain_outbounds)):
                current = chain_outbounds[i]
                prev_tag = chain_outbounds[i - 1][CONFIG_TAG]

                if CONFIG_STREAM_SETTINGS not in current:
                    current[CONFIG_STREAM_SETTINGS] = {}

                if "sockopt" not in current[CONFIG_STREAM_SETTINGS]:
                    current[CONFIG_STREAM_SETTINGS]["sockopt"] = {}

                current[CONFIG_STREAM_SETTINGS]["sockopt"]["dialerProxy"] = prev_tag

            config = {
                "log": {"loglevel": "info"},
                CONFIG_INBOUNDS: [],
                CONFIG_OUTBOUNDS: chain_outbounds,
                CONFIG_ROUTING: {CONFIG_DOMAIN_STRATEGY: DOMAIN_ASIS, CONFIG_RULES: []},
            }

            return True, config, ""

        except Exception as e:
            return False, None, str(e)

    def get_socks_port(self, config: dict) -> int:
        """Extract SOCKS port from config and inject sniffing settings."""
        user_port = self._app_context.settings.get_proxy_port()

        for inbound in config.get(CONFIG_INBOUNDS, []):
            if inbound.get(CONFIG_PROTOCOL) == PROTOCOL_SOCKS:
                inbound[CONFIG_PORT] = user_port

                inbound[CONFIG_SNIFFING] = {
                    CONFIG_ENABLED: True,
                    CONFIG_DEST_OVERRIDE: list(SNIFF_DEST_OVERRIDE),
                    CONFIG_METADATA_ONLY: False,
                }
                logger.debug("[XrayConfigProcessor] Injected Sniffing settings into Xray SOCKS inbound.")

        return user_port

    def _select_legacy_redirect_target(self, config: dict) -> tuple[Optional[dict], Optional[dict]]:
        """Select the first proxy outbound that actually has a redirectable server address entry."""
        for outbound in config.get(CONFIG_OUTBOUNDS, []):
            if outbound.get(CONFIG_PROTOCOL) not in (
                PROTOCOL_VLESS,
                PROTOCOL_VMESS,
                PROTOCOL_TROJAN,
                PROTOCOL_SHADOWSOCKS,
            ):
                continue
            servers = outbound.get(CONFIG_SETTINGS, {})
            entry = None
            if "vnext" in servers:
                entry = next((s for s in servers["vnext"] if s.get(CONFIG_ADDRESS)), None)
            elif "servers" in servers:
                entry = next((s for s in servers["servers"] if s.get(CONFIG_ADDRESS)), None)
            elif CONFIG_ADDRESS in servers:
                entry = servers
            if entry is not None:
                return outbound, entry
        return None, None

    def _redirect_proxy_outbounds(
        self,
        config: dict,
        listen_port: int,
        target: Optional[tuple[dict, dict]] = None,
    ) -> None:
        """Point the selected proxy outbound's DIAL address at the local SNI relay.

        Only the dial ``address``/``port`` are rewritten to 127.0.0.1:LISTEN_PORT so
        Xray's connection flows through the relay. The user-configured CONNECT_IP on
        disk is left untouched (the relay dials it and the WinDivert filter targets
        it), and the real server's SNI/serverName in the outbound header stays as-is.
        """
        if target is None:
            outbound, entry = self._select_legacy_redirect_target(config)
        else:
            outbound, entry = target
        if outbound is None or entry is None:
            return
        entry[CONFIG_ADDRESS] = "127.0.0.1"
        entry["port"] = listen_port
        logger.info(f"[XrayConfigProcessor] SNI spoof relay: outbound -> 127.0.0.1:{listen_port}")

    def pin_outbound_server_ip(self, config: dict, use_tun: bool = False) -> None:
        """Rewrite the FIRST proxy outbound's dial address from domain to a
        resolved IP when the TUN engine is active.

        In TUN mode Xray must never issue DNS: its query hits the TUN ->
        sing-box -> remote_proxy (which is Xray itself) -> recursion loop, so
        the server address is pinned to a resolved IPv4. serverName/SNI in the
        outbound header stays as-is (same pattern as the SNI relay rewrite).
        """
        if not use_tun:
            return
        for outbound in config.get(CONFIG_OUTBOUNDS, []):
            if outbound.get(CONFIG_PROTOCOL) not in (
                PROTOCOL_VLESS,
                PROTOCOL_VMESS,
                PROTOCOL_TROJAN,
                PROTOCOL_SHADOWSOCKS,
            ):
                continue
            servers = outbound.get(CONFIG_SETTINGS, {})
            if "vnext" in servers:
                servers_list = servers["vnext"]
            elif "servers" in servers:
                servers_list = servers.get("servers", [])
            elif CONFIG_ADDRESS in servers:
                servers_list = [servers]
            else:
                servers_list = []
            entry = next((s for s in servers_list if s.get(CONFIG_ADDRESS)), None)
            if entry is None:
                continue
            addr = entry.get(CONFIG_ADDRESS)
            if is_ip(addr):
                continue
            try:
                infos = socket.getaddrinfo(addr, None, socket.AF_INET)
                entry[CONFIG_ADDRESS] = infos[0][4][0]
                logger.info(
                    f"[XrayConfigProcessor] TUN mode: outbound '{addr}' -> " f"{entry[CONFIG_ADDRESS]} (no DNS loop)"
                )
            except OSError as exc:
                logger.warning(f"[XrayConfigProcessor] Could not resolve outbound '{addr}' for TUN pinning: {exc}")
            break

    def get_proxy_server_ip(self, config: dict) -> list[str]:
        """Extract proxy server IPs/domains from config."""
        addresses = []
        for outbound in config.get(CONFIG_OUTBOUNDS, []):
            if outbound.get(CONFIG_PROTOCOL) in [
                PROTOCOL_VLESS,
                PROTOCOL_VMESS,
                PROTOCOL_TROJAN,
                PROTOCOL_SHADOWSOCKS,
            ]:
                settings = outbound.get(CONFIG_SETTINGS, {})
                if "vnext" in settings:
                    for server in settings["vnext"]:
                        addr = server.get(CONFIG_ADDRESS, "")
                        if addr:
                            addresses.append(addr)
                elif "servers" in settings:
                    for server in settings["servers"]:
                        addr = server.get(CONFIG_ADDRESS, "")
                        if addr:
                            addresses.append(addr)
                elif CONFIG_ADDRESS in settings:
                    addr = settings.get(CONFIG_ADDRESS, "")
                    if addr:
                        addresses.append(addr)

            # Also extract destination redirect address if this is a repack outbound (e.g. tls-repack-dns)
            elif outbound.get("settings", {}).get("redirect"):
                redirect = outbound["settings"]["redirect"]
                # Unknown shapes keep the whole value: a wrong split would send
                # the bypass route to a truncated address.
                addr = (parse_endpoint(redirect) or (redirect, None))[0]
                if addr:
                    addresses.append(addr)

            # If outbound has ECH config with a resolver host/IP, extract it
            tls_settings = outbound.get(CONFIG_STREAM_SETTINGS, {}).get("tlsSettings", {})
            ech_cfg = tls_settings.get("echConfigList", "")
            if isinstance(ech_cfg, str) and ("://" in ech_cfg or "+" in ech_cfg):
                from src.services.connection.dns_configurator import DnsConfigurator

                resolver_part = ech_cfg.split("+", 1)[1] if "+" in ech_cfg else ech_cfg
                bare = DnsConfigurator._to_bare_address(resolver_part)
                if bare:
                    addresses.append(bare)

        return list(set(addresses))

    def is_quic_transport(self, config: dict) -> bool:
        """Detect if QUIC/HTTP3 transport is used."""
        for outbound in config.get(CONFIG_OUTBOUNDS, []):
            stream_settings = outbound.get(CONFIG_STREAM_SETTINGS, {})
            network = stream_settings.get(CONFIG_NETWORK, "")
            if network in [NETWORK_QUIC, NETWORK_HTTP3]:
                return True
        return False

    def get_transport_type(self, config: dict) -> str:
        """Get the transport network type from config."""
        for outbound in config.get(CONFIG_OUTBOUNDS, []):
            protocol = outbound.get(CONFIG_PROTOCOL)
            if protocol in self.SUPPORTED_PROTOCOLS:
                stream_settings = outbound.get(CONFIG_STREAM_SETTINGS, {})
                return stream_settings.get(CONFIG_NETWORK, NETWORK_TCP)
        return ""

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_inbounds(self, config: dict):
        """Ensure inbounds exist with user's configured ports.

        When LAN proxy sharing is enabled (``allow_lan``), SOCKS/HTTP inbounds
        listen on ``0.0.0.0`` so other LAN devices can reach them; otherwise they
        stay bound to ``127.0.0.1``.
        """
        user_port = self._app_context.settings.get_proxy_port()
        listen = "0.0.0.0" if self._app_context.settings.get_allow_lan() else "127.0.0.1"

        if not config.get(CONFIG_INBOUNDS):
            config[CONFIG_INBOUNDS] = []

        socks_exists = any(ib.get(CONFIG_PROTOCOL) == PROTOCOL_SOCKS for ib in config[CONFIG_INBOUNDS])
        if not socks_exists:
            config[CONFIG_INBOUNDS].append(
                {
                    CONFIG_TAG: PROTOCOL_SOCKS,
                    CONFIG_PORT: user_port,
                    "listen": listen,
                    CONFIG_PROTOCOL: PROTOCOL_SOCKS,
                    CONFIG_SETTINGS: {"udp": True},
                    CONFIG_SNIFFING: {
                        CONFIG_ENABLED: True,
                        CONFIG_DEST_OVERRIDE: list(SNIFF_DEST_OVERRIDE),
                        CONFIG_METADATA_ONLY: False,
                    },
                }
            )
            logger.info(f"[XrayConfigProcessor] Added SOCKS inbound on port {user_port} (listen {listen})")
        else:
            for inbound in config[CONFIG_INBOUNDS]:
                if inbound.get(CONFIG_PROTOCOL) == PROTOCOL_SOCKS:
                    inbound[CONFIG_PORT] = user_port
                    inbound["listen"] = listen
                    inbound[CONFIG_SNIFFING] = {
                        CONFIG_ENABLED: True,
                        CONFIG_DEST_OVERRIDE: list(SNIFF_DEST_OVERRIDE),
                        CONFIG_METADATA_ONLY: False,
                    }

        http_port = self._app_context.settings.get_http_port()
        http_exists = any(ib.get(CONFIG_PROTOCOL) == PROTOCOL_HTTP for ib in config[CONFIG_INBOUNDS])
        if not http_exists:
            config[CONFIG_INBOUNDS].append(
                {
                    CONFIG_TAG: PROTOCOL_HTTP,
                    CONFIG_PORT: http_port,
                    "listen": listen,
                    CONFIG_PROTOCOL: PROTOCOL_HTTP,
                }
            )
            logger.info(f"[XrayConfigProcessor] Added HTTP inbound on port {http_port} (listen {listen})")
        else:
            for inbound in config[CONFIG_INBOUNDS]:
                if inbound.get(CONFIG_PROTOCOL) == PROTOCOL_HTTP:
                    inbound[CONFIG_PORT] = http_port
                    inbound["listen"] = listen

    def _ensure_outbounds(self, config: dict):
        """Ensure direct (freedom) and block (blackhole) outbounds exist in Xray outbounds list."""
        outbounds = config.setdefault(CONFIG_OUTBOUNDS, [])
        if not outbounds:
            return
        existing_tags = {ob.get(CONFIG_TAG) for ob in outbounds if ob.get(CONFIG_TAG)}
        if TAG_DIRECT not in existing_tags:
            outbounds.append({"protocol": PROTOCOL_FREEDOM, "tag": TAG_DIRECT, "settings": {}})
            logger.debug("[XrayConfigProcessor] Injected direct (freedom) outbound")
            existing_tags.add(TAG_DIRECT)
        if TAG_BLOCK not in existing_tags:
            outbounds.append({"protocol": PROTOCOL_BLACKHOLE, "tag": TAG_BLOCK, "settings": {}})
            logger.debug("[XrayConfigProcessor] Injected block (blackhole) outbound")
            existing_tags.add(TAG_BLOCK)

    def _inject_proxy_routing_rules(self, config: dict, routing_rules: Optional[dict], toggles: dict):
        """Inject user routing rules into Xray routing table for proxy mode."""
        if not routing_rules and not toggles:
            return

        routing_section = config.setdefault(CONFIG_ROUTING, {})
        existing_rules = routing_section.setdefault(CONFIG_RULES, [])
        new_rules = []

        if routing_rules:
            user_block = routing_rules.get(TAG_BLOCK, [])
            if user_block:
                block_ips = [t for t in user_block if is_ip(t)]
                block_domains = [t for t in user_block if not is_ip(t)]
                if block_ips:
                    new_rules.append({"type": RULE_FIELD, "ip": block_ips, "outboundTag": TAG_BLOCK})
                if block_domains:
                    new_rules.append({"type": RULE_FIELD, "domain": block_domains, "outboundTag": TAG_BLOCK})

        if toggles.get("block_udp_443", False):
            new_rules.append({"type": RULE_FIELD, "network": "udp", "port": "443", "outboundTag": TAG_BLOCK})
        if toggles.get("block_ads", False):
            new_rules.append(
                {
                    "type": RULE_FIELD,
                    "domain": [GEOSITE_PREFIX + "category-ads-all"],
                    "outboundTag": TAG_BLOCK,
                }
            )

        if routing_rules:
            user_direct = routing_rules.get(TAG_DIRECT, [])
            if user_direct:
                direct_ips = [t for t in user_direct if is_ip(t)]
                direct_domains = [t for t in user_direct if not is_ip(t)]
                if direct_ips:
                    new_rules.append({"type": RULE_FIELD, "ip": direct_ips, "outboundTag": TAG_DIRECT})
                if direct_domains:
                    new_rules.append({"type": RULE_FIELD, "domain": direct_domains, "outboundTag": TAG_DIRECT})

            user_proxy = routing_rules.get(TAG_PROXY, [])
            if user_proxy:
                proxy_ips = [t for t in user_proxy if is_ip(t)]
                proxy_domains = [t for t in user_proxy if not is_ip(t)]
                if proxy_ips:
                    new_rules.append({"type": RULE_FIELD, "ip": proxy_ips, "outboundTag": TAG_PROXY})
                if proxy_domains:
                    new_rules.append({"type": RULE_FIELD, "domain": proxy_domains, "outboundTag": TAG_PROXY})

        routing_section[CONFIG_RULES] = new_rules + existing_rules
