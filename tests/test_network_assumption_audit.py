"""Guard against hardcoded network assumptions creeping back in.

Every one of these patterns was a real defect: a prefix check that missed most of
FE80::/10, adapter-name lists that rejected working virtual uplinks, and family
detection by counting colons.
"""

import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"


# The classifier documents the anti-pattern it replaced; its docstring names it.
_DOCUMENTING_ALLOWED = {SRC / "utils/ip_classification.py"}


def _python_files():
    return [p for p in SRC.rglob("*.py") if "__pycache__" not in p.parts and p not in _DOCUMENTING_ALLOWED]


@pytest.mark.parametrize("pattern", [r'startswith\(\s*["\']fe80', r'startswith\(\s*["\']FE80'])
def test_no_link_local_prefix_checks(pattern):
    offenders = [p for p in _python_files() if re.search(pattern, p.read_text(encoding="utf-8", errors="ignore"))]
    assert not offenders, f"address classification by string prefix: {offenders}"


def test_no_interface_name_marker_list():
    """Interface names are localized, renameable and version-dependent."""
    offenders = [
        p for p in _python_files() if "NON_ROUTING_INTERFACE_MARKERS" in p.read_text(encoding="utf-8", errors="ignore")
    ]
    assert not offenders


def test_route_builder_and_tun_dns_use_the_parser():
    """The two places that used to answer "is this IPv6?" with a colon check."""
    builder = (SRC / "core/singbox/builders/route_config_builder.py").read_text(encoding="utf-8")
    assert "host_prefix(" in builder
    assert '":" in ip' not in builder
    tun_dns = (SRC / "platform/windows/tun_dns.py").read_text(encoding="utf-8")
    assert "is_ipv6(" in tun_dns
    assert '":" in s for s in servers' not in tun_dns


def test_ipv6_eligibility_reads_routing_state():
    network_utils = (SRC / "utils/network_utils.py").read_text(encoding="utf-8")
    assert "get_route_table()" in network_utils
    assert "Ipv6State" in network_utils
    assert "is_host_capable_ipv6" in network_utils


def test_tun_networks_are_allocated_not_hardcoded():
    """The TUN prefix must come from the allocator, not from a constant alone."""
    injector = (SRC / "services/connection/tun_injector.py").read_text(encoding="utf-8")
    assert "detect_plan_from_host" in injector
    assert '"gateway": [TUN_GATEWAY_IPV4]' not in injector
    builder = (SRC / "core/config_builders/singbox_config_builder.py").read_text(encoding="utf-8")
    assert "detect_plan_from_host" in builder
