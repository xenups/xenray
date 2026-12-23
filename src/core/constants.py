import os
from pathlib import Path

# Load environment variables from .env file
from dotenv import load_dotenv

from src.utils.platform_utils import PlatformUtils

# Load .env from project root
_project_root = Path(__file__).parent.parent.parent
load_dotenv(_project_root / ".env")

# Application version from single source of truth
from src.__version__ import APP_VERSION, __version__  # noqa: E402

__all__ = ["APP_VERSION", "__version__"]

# Window dimensions
WINDOW_WIDTH = 620
WINDOW_HEIGHT = 480
GITHUB_REPO = os.getenv("GITHUB_REPO", "xenups/xenray")
UPDATE_DOWNLOAD_TIMEOUT = float(os.getenv("UPDATE_DOWNLOAD_TIMEOUT", "60"))
UPDATE_MIN_FILE_SIZE = int(os.getenv("UPDATE_MIN_FILE_SIZE", "1048576"))
XRAY_VERSION = os.getenv("XRAY_VERSION", "26.12.22")
SINGBOX_VERSION = os.getenv("SINGBOX_VERSION", "1.14.0")
# WINTUN_DLL — required for Xray native TUN on Windows
WINTUN_DLL = os.path.join(os.path.join(os.path.join(Path(__file__).parent.parent.parent, "bin"), "wintun.dll"))
WINTUN_DOWNLOAD_URL = os.getenv(
    "WINTUN_DOWNLOAD_URL",
    "https://www.wintun.net/builds/wintun-0.14.1.zip",
)
ARCH = os.getenv("ARCH", "64")

# Application Limits
MAX_RECENT_FILES = int(os.getenv("MAX_RECENT_FILES", "20"))
LOG_MAX_BYTES = int(os.getenv("LOG_MAX_BYTES", "5242880"))  # 5 MB ceiling
LOG_BACKUP_COUNT = int(os.getenv("LOG_BACKUP_COUNT", "3"))

# Placeholder PIDs
PLACEHOLDER_XRAY_PID = int(os.getenv("PLACEHOLDER_XRAY_PID", "-999999"))
PLACEHOLDER_SINGBOX_PID = int(os.getenv("PLACEHOLDER_SINGBOX_PID", "-999997"))

# Temporary directory (cross-platform)
TMPDIR = PlatformUtils.get_temp_dir()

# Log files
EARLY_LOG_FILE = os.path.join(TMPDIR, "xenray_app.log")
XRAY_LOG_FILE = os.path.join(TMPDIR, "xenray_xray.log")
OUTPUT_CONFIG_PATH = os.path.join(TMPDIR, "xenray_config.json")
XRAY_PID_FILE = os.path.join(TMPDIR, "xray.pid")
SINGBOX_PID_FILE = os.path.join(TMPDIR, "singbox.pid")

# Configuration directory
CONFIG_DIR = os.path.expanduser("~/.config/xenray")
LAST_FILE_PATH = os.path.join(CONFIG_DIR, "last_entry.txt")
RECENT_FILES_PATH = os.path.join(CONFIG_DIR, "recent_files.json")

# Socket path for IPC
SOCKET_PATH = os.path.join(TMPDIR, "xenray.sock")

# AppImage directory (Legacy support) / Root directory
APPDIR = PlatformUtils.get_app_dir()  # For bundled assets

# Executable directory for external resources (bin/, scripts/)
EXECDIR = PlatformUtils.get_executable_dir()

# Local directories
ASSETS_DIR = os.path.join(APPDIR, "assets")

# Binary directory - platform specific
# For development: bin/darwin-arm64/, bin/windows-x86_64/, etc.
# For releases: bin/ (flat structure with platform-specific builds)
BIN_DIR_PLATFORM = PlatformUtils.get_platform_bin_dir(os.path.join(EXECDIR, "bin"))
BIN_DIR_FLAT = os.path.join(EXECDIR, "bin")

# Use platform-specific directory if it exists, otherwise use flat structure
if os.path.exists(BIN_DIR_PLATFORM):
    BIN_DIR = BIN_DIR_PLATFORM
else:
    BIN_DIR = BIN_DIR_FLAT

# Executable paths with platform-specific extensions
XRAY_EXECUTABLE = os.path.join(BIN_DIR, f"xray{PlatformUtils.get_binary_suffix()}")
SINGBOX_EXECUTABLE = os.path.join(BIN_DIR, f"sing-box{PlatformUtils.get_binary_suffix()}")
XRAY_PARSER_EXECUTABLE = os.path.join(BIN_DIR, f"xray-parser{PlatformUtils.get_binary_suffix()}")
USE_LIBXRAY_PARSER = os.getenv("USE_LIBXRAY_PARSER", "false").lower() in ("true", "1", "yes")

# Xray geo files directory (geoip.dat, geosite.dat in assets/rules or bin/)
RULES_DIR = os.path.join(ASSETS_DIR, "rules")
if os.path.exists(os.path.join(RULES_DIR, "geosite.dat")):
    XRAY_LOCATION_ASSET = RULES_DIR
else:
    XRAY_LOCATION_ASSET = BIN_DIR

# Temp root for Xray
TEMP_ROOT = TMPDIR

# Sing-box runtime files
SINGBOX_CONFIG_PATH = os.path.join(TMPDIR, "singbox_config.json")
SINGBOX_LOG_FILE = os.path.join(TMPDIR, "xenray_singbox.log")

# ---------------------------------------------------------------------------
# Log rotation limits — strict 5 MB ceiling on every log file, at most 3
# historical rotated backups (e.g. <file>.1, <file>.2, <file>.3).
# ---------------------------------------------------------------------------
LOG_MAX_BYTES = 5 * 1024 * 1024  # exactly 5 MB
LOG_BACKUP_COUNT = 3

# Fonts (from environment)
FONT_URLS = {
    "Roboto": os.getenv(
        "FONT_URL_ROBOTO",
        "https://github.com/google/fonts/raw/main/apache/roboto/Roboto-Regular.ttf",
    ),
    "RobotoBold": os.getenv(
        "FONT_URL_ROBOTO_BOLD",
        "https://github.com/google/fonts/raw/main/apache/roboto/Roboto-Bold.ttf",
    ),
}

# Canonical well-known DNS server IPs (no hardcoded IPs in business logic)
DNS_IP_CLOUDFLARE = "1.1.1.1"
DNS_IP_CLOUDFLARE_ALT = "1.0.0.1"
DNS_IP_GOOGLE = "8.8.8.8"
DNS_IP_GOOGLE_ALT = "8.8.4.4"
DNS_IP_OPENDNS = "208.67.222.222"

# TUN interface networks. Narrow by design: a /30 leaves exactly the room a peer
# address needs while staying small enough that it cannot swallow a real LAN that
# happens to live inside 10/8 (the old 10.0.0.1/16 did). Candidates are tried in
# order against the live route table — see src/services/connection/tun_network_plan.py.
TUN_IPV4_CANDIDATES = (
    "172.18.0.1/30",
    "172.19.0.1/30",
    "172.20.0.1/30",
    "172.21.0.1/30",
    "172.22.0.1/30",
)

# IPv6 TUN networks, used only when the host genuinely routes IPv6 (see
# NetworkUtils.tunnel_ipv6_available). RFC 4193 locally assigned addresses need
# the L bit set, so the prefix comes from fd00::/8; fc00::/8 is undefined for
# local assignment. A random 40-bit global ID per connection means two XenRay
# installations on the same LAN do not collide, and nothing predicts the prefix.
# /126, never /128: the sing-box system stack derives a gateway from the prefix
# and systemd-resolved registers prefix+1 as a DNS upstream.
TUN_ULA_PREFIX = "fd00::/8"
TUN_ULA_GLOBAL_ID_BITS = 40
TUN_ULA_ATTEMPTS = 8
TUN_IPV6_PREFIXLEN = 126

TUN_GATEWAY_IPV4 = TUN_IPV4_CANDIDATES[0]

# TUN system routing table capture — the default route of each captured family.
TUN_ROUTE_IPV4 = "0.0.0.0/0"
TUN_ROUTE_IPV6 = "::/0"

# Windows NCSI probe domains — must always resolve via the direct (local) path
# so Windows network connectivity detection keeps working inside the VPN.
# Shared constant to avoid DRY violations between dns_configurator and tun_injector.
NCSI_BYPASS_DOMAINS: list = [
    "msftconnecttest.com",
    "msftncsi.com",
    "www.msftconnecttest.com",
    "www.msftncsi.com",
    "ipv6.msftconnecttest.com",
    "ipv6.msftncsi.com",
]

# Processes that must always bypass the TUN adapter (e.g. internal OS services)
BASE_BYPASS_PROCESSES = [
    "xray",
    "v2ray",
    "sing-box",
    "python",
    "pythonw",
    "curl",
]

# DNS Providers (from environment)
DNS_PROVIDERS = {
    "local_resolver": {
        "tag": "bootstrap",
        "type": "udp",
        "server": os.getenv("DNS_LOCAL_SERVER", DNS_IP_GOOGLE),
        "detour": "direct",
    },
    "proxy_resolver": {
        "tag": "remote_proxy",
        "type": "udp",
        "server": os.getenv("DNS_REMOTE_SERVER", DNS_IP_CLOUDFLARE),
        "detour": "proxy",
    },
    "bypass_list": os.getenv(
        "DNS_BYPASS_LIST",
        f"{DNS_IP_GOOGLE},{DNS_IP_GOOGLE_ALT},{DNS_IP_CLOUDFLARE},{DNS_IP_CLOUDFLARE_ALT},"
        f"dns.google,cloudflare-dns.com",
    ).split(","),
}

# Sing-box Rule Sets (from environment) — remote .srs bundles used for
# country-based direct routing when the Sing-box TUN engine is selected.
SINGBOX_RULE_SETS: dict = {
    "ir": [
        os.getenv(
            "SINGBOX_RULESET_IR_GEOIP",
            "https://raw.githubusercontent.com/Chocolate4U/Iran-sing-box-rules/rule-set/geoip-ir.srs",  # noqa: E501
        ),
        os.getenv(
            "SINGBOX_RULESET_IR_GEOSITE",
            "https://raw.githubusercontent.com/Chocolate4U/Iran-sing-box-rules/rule-set/geosite-ir.srs",  # noqa: E501
        ),
    ],
    "cn": [
        os.getenv(
            "SINGBOX_RULESET_ADS_GEOSITE",
            "https://raw.githubusercontent.com/SagerNet/sing-geosite/rule-set/geosite-category-ads-all.srs",  # noqa: E501
        ),
        os.getenv(
            "SINGBOX_RULESET_CN_GEOIP",
            "https://raw.githubusercontent.com/SagerNet/sing-geoip/rule-set/geoip-cn.srs",  # noqa: E501
        ),
    ],
    "ru": [
        os.getenv(
            "SINGBOX_RULESET_RU",
            "https://github.com/legiz-ru/sb-rule-sets/raw/main/ru-bundle.srs",
        )
    ],
}

# Xray country geoip/geosite codes used for per-country direct routing
# These map country setting values → Xray geoip/geosite tag names
XRAY_COUNTRY_GEOIP: dict = {
    "ir": ["geoip:ir"],
    "cn": ["geoip:cn"],
    "ru": ["geoip:ru"],
}

# ---------------------------------------------------------------------------
# Protocol / type string constants — NO hardcoded strings in business logic
# ---------------------------------------------------------------------------

# Inbound / Outbound protocols
PROTOCOL_TUN = "tun"
PROTOCOL_SOCKS = "socks"
PROTOCOL_HTTP = "http"
PROTOCOL_VLESS = "vless"
PROTOCOL_VMESS = "vmess"
PROTOCOL_TROJAN = "trojan"
PROTOCOL_SHADOWSOCKS = "shadowsocks"
PROTOCOL_HYSTERIA2 = "hysteria2"
PROTOCOL_FREEDOM = "freedom"
PROTOCOL_BLACKHOLE = "blackhole"
PROTOCOL_DNS = "dns"
PROTOCOL_LOOPBACK = "loopback"
PROTOCOL_MASQUE = "masque"
PROTOCOL_WIREGUARD = "wireguard"
PROTOCOL_WARP = "warp"

# Connection modes
MODE_VPN = "vpn"
MODE_PROXY = "proxy"

# Core / TUN engine identifiers
CORE_XRAY = "xray"
CORE_SINGBOX = "singbox"

# LAN proxy sharing
# -----------------
# Inbound allow rule created in Windows Defender Firewall so LAN devices can
# reach XenRay's SOCKS/HTTP proxy ports.
LAN_FIREWALL_RULE_NAME = "XenRay Inbound LAN Proxy"
# Private LAN ranges given OS static routes (via the physical gateway) when LAN
# sharing is enabled — prevents LAN-device packets from being captured by the
# TUN adapter and looped back through the tunnel.
LAN_PRIVATE_RANGES = ["192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12"]

# Outbound / inbound tags
TAG_DIRECT = "direct"
TAG_PROXY = "proxy"
TAG_BLOCK = "block"

# Transport network types
NETWORK_TCP = "tcp"
NETWORK_WS = "ws"
NETWORK_GRPC = "grpc"
NETWORK_QUIC = "quic"
NETWORK_HTTP3 = "http3"
NETWORK_XHTTP = "xhttp"
NETWORK_HTTPUPGRADE = "httpupgrade"
NETWORK_SPLITHTTP = "splithttp"
NETWORK_H3 = "h3"
NETWORK_H2 = "h2"
NETWORK_MASQUE = "masque"
NETWORK_XDRIVE = "xdrive"

# Security types
SECURITY_TLS = "tls"
SECURITY_REALITY = "reality"
SECURITY_NONE = "none"
TLS_SETTINGS = "tlsSettings"
REALITY_SETTINGS = "realitySettings"

# DNS protocol types
DNS_UDP = "udp"
DNS_TCP = "tcp"
DNS_DOH = "doh"
DNS_DOT = "dot"
DNS_DOQ = "doq"

# DNS query strategies
DNS_USE_IP = "UseIP"
DNS_USE_IPV4 = "UseIPv4"
DNS_USE_IPV6 = "UseIPv6"

# Domain strategy values
DOMAIN_ASIS = "AsIs"
DOMAIN_IP_IF_NON_MATCH = "IPIfNonMatch"
DOMAIN_IP_ON_DEMAND = "IPOnDemand"

# Geo prefix tags
GEOIP_PREFIX = "geoip:"
GEOSITE_PREFIX = "geosite:"

# Sniffing dest-override values
SNIFF_DEST_OVERRIDE = ["http", "tls", "quic"]

# Routing rule type
RULE_FIELD = "field"

# Stream setting keys
STREAM_WS_SETTINGS = "wsSettings"
STREAM_HTTPUPGRADE_SETTINGS = "httpupgradeSettings"
STREAM_XHTTP_SETTINGS = "xhttpSettings"
STREAM_MASQUE_SETTINGS = "masqueSettings"
STREAM_XDRIVE_SETTINGS = "xdriveSettings"
STREAM_HEADERS = "headers"
STREAM_HOST = "host"
HEADER_HOST = "Host"  # HTTP header name (capital H)
STREAM_MODE = "mode"
STREAM_EXTRA = "extra"
STREAM_SERVER_NAME = "serverName"
CIPHER_SUITES = "cipherSuites"

# xhttpSettings advanced fields that belong inside the "extra" dict
XHTTP_EXTRA_KEYS = {
    "noSSEHeader",
    "downloadProxy",
    "uplinkHTTPMethod",
    "downlinkHTTPMethod",
    "xPaddingBytes",
    "scMaxEachGetBytes",
    "scMaxEachPostBytes",
    "scMinPostsIntervalMs",
    "headers",
    "scStreamUpServerSecs",
    "scMaxBufferedPosts",
    "scMaxConcurrentPosts",
    "xmux",
}

# Valid TLS fingerprint values for Xray-core
# "unsafe" disables uTLS client hello mimicry (plain Go TLS)
VALID_FINGERPRINTS = {
    "chrome",
    "firefox",
    "safari",
    "ios",
    "android",
    "edge",
    "360",
    "qq",
    "random",
    "randomized",
    "unsafe",
    "hellochrome_155",
}
STREAM_PATH = "path"

# Config dict keys
CONFIG_DNS = "dns"
CONFIG_ROUTING = "routing"
CONFIG_RULES = "rules"
CONFIG_INBOUNDS = "inbounds"
CONFIG_OUTBOUNDS = "outbounds"
CONFIG_SETTINGS = "settings"
CONFIG_STREAM_SETTINGS = "streamSettings"
CONFIG_DOMAIN_STRATEGY = "domainStrategy"
CONFIG_QUERY_STRATEGY = "queryStrategy"
CONFIG_PROTOCOL = "protocol"
CONFIG_ADDRESS = "address"
CONFIG_PORT = "port"
CONFIG_TAG = "tag"
CONFIG_IP = "ip"
CONFIG_DOMAIN = "domain"
CONFIG_DOMAINS = "domains"  # plural — used in DNS data storage
CONFIG_SERVERS = "servers"
CONFIG_OUTBOUND_TAG = "outboundTag"
CONFIG_NETWORK = "network"
CONFIG_SNIFFING = "sniffing"
CONFIG_ENABLED = "enabled"
CONFIG_DEST_OVERRIDE = "destOverride"
CONFIG_METADATA_ONLY = "metadataOnly"
CONFIG_ROUTE_ONLY = "routeOnly"
