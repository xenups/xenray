"""TUN allocation must read the host as it was, not as this attempt left it.

Production failure (Windows, allow_lan=True):

    172.19.0.1/30 overlaps 172.16.0.0/12
    ...
    TunNetworkExhausted: no free IPv4 TUN network among 5 candidates

SingboxService.start() installed the LAN bypass routes (172.16.0.0/12 etc.)
*before* the config builder allocated, so the allocator saw XenRay's own routes
as pre-existing collisions. The plan is now computed once, before any
application-owned route exists, and handed to every consumer.
"""

from unittest.mock import MagicMock, patch

import pytest

from src.core.config_builders.singbox_config_builder import SingboxConfigBuilder
from src.core.tun_network_plan import TunNetworkExhausted, detect_plan_from_host
from src.platform.interfaces.route import IRouteAdapter
from src.services.connection.route_manager_service import RouteManagerService
from src.services.core_engines.singbox_service import SingboxService

TUN_NAME = "xenray-tun"
LAN_RANGES = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")

# The real host, trimmed to what the allocator looks at.
HOST_PREFIXES = ["192.168.70.0/24", "172.18.0.0/20", "172.22.96.0/20", "127.0.0.0/8"]
HOST_ROUTES = [
    {
        "family": 4,
        "destination": "0.0.0.0/0",
        "interface": "Ethernet 3",
        "ifindex": 11,
        "gateway": "192.168.70.1",
        "metric": 0,
    },
    {
        "family": 4,
        "destination": "172.18.0.0/20",
        "interface": "vEthernet (WSL)",
        "ifindex": 30,
        "gateway": None,
        "metric": 0,
    },
    {
        "family": 4,
        "destination": "172.22.96.0/20",
        "interface": "vEthernet (Default Switch)",
        "ifindex": 69,
        "gateway": None,
        "metric": 0,
    },
]


class FakeRouteAdapter(IRouteAdapter):
    """A route table that behaves like the OS: additions become visible rows."""

    def __init__(self, host_routes=None):
        self.rows = [dict(row) for row in (host_routes if host_routes is not None else HOST_ROUTES)]
        self.added = []
        self.deleted = []
        self.fail_additions = False

    def _add(self, destination, gateway):
        if self.fail_additions:
            return False
        self.rows.append(
            {
                "family": 4,
                "destination": destination,
                "interface": "Ethernet 3",
                "ifindex": 11,
                "gateway": gateway,
                "metric": 5,
            }
        )
        self.added.append(destination)
        return True

    def add_host_route(self, ip, gateway):
        return self._add(f"{ip}/32", gateway)

    def add_cidr_route(self, network, gateway):
        return self._add(str(network), gateway)

    def delete_host_route(self, ip):
        self.deleted.append(f"{ip}/32")
        self.rows = [
            row for row in self.rows if not (row["destination"] == f"{ip}/32" and row["interface"] == "Ethernet 3")
        ]
        return True

    def delete_cidr_route(self, network):
        self.deleted.append(str(network))
        self.rows = [
            row for row in self.rows if not (row["destination"] == str(network) and row["interface"] == "Ethernet 3")
        ]
        return True


class FakeNetworkAdapter:
    def __init__(self, route_adapter, prefixes=None):
        self._routes = route_adapter
        self._prefixes = HOST_PREFIXES if prefixes is None else prefixes

    def get_primary_interface(self):
        return ("Ethernet 3", "192.168.70.106", "192.168.70.0/24", "192.168.70.1")

    def get_system_dns_servers(self):
        return ["1.1.1.1"]

    def get_route_table(self):
        return list(self._routes.rows)

    def is_interface_ready(self, name, ip):
        return True


def _service(route_adapter):
    with patch("src.utils.process_utils.ProcessUtils.is_running", return_value=True):
        service = SingboxService()
    service._proc = MagicMock()
    service._proc.is_running.return_value = True
    service._proc.pid = 4321
    service._route_manager = RouteManagerService(route_adapter=route_adapter)
    return service


def _start(service, route_adapter, allow_lan=True, spawn_ok=True, prefixes=None, **kwargs):
    """Run the real start() path with the OS edges faked; returns the built config."""
    adapter = FakeNetworkAdapter(route_adapter, prefixes)
    built = {}

    def capture(**build_kwargs):
        built.update(build_kwargs)
        return {"inbounds": [], "outbounds": []}

    with (
        # conftest pins the allocation for the suite; this file exercises it for real
        patch(
            "src.services.core_engines.singbox_service.detect_plan_from_host",
            side_effect=lambda capture_ipv6: detect_plan_from_host(capture_ipv6),
        ),
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.platform.factory.get_network_adapter", return_value=adapter),
        patch("src.core.tun_network_plan.interface_network_prefixes", side_effect=lambda: list(adapter._prefixes)),
        patch("src.platform.factory._is_windows", return_value=True),
        patch("src.platform.windows.settings._suppress_smhr"),
        patch.object(service, "_pre_launch_cleanup"),
        patch.object(service, "_wait_for_xray_ready", return_value=True),
        patch.object(service, "_write_config_and_start", return_value=spawn_ok),
        patch.object(service, "_wait_for_tun_ready", return_value=True),
        patch.object(service._config_builder, "build", side_effect=capture),
    ):
        pid = service.start(xray_socks_port=10805, proxy_server_ip=["188.114.99.6"], allow_lan=allow_lan, **kwargs)
    built["pid"] = pid
    return built


# ---------------------------------------------------------------------------
# A. The exact production failure
# ---------------------------------------------------------------------------


def test_own_lan_routes_do_not_contaminate_the_allocation():
    routes = FakeRouteAdapter()
    service = _service(routes)
    built = _start(service, routes, allow_lan=True)

    assert built["pid"] == 4321
    # 172.18.0.1/30 is still rejected by the genuine 172.18.0.0/20 route...
    assert built["plan"].ipv4 == "172.19.0.1/30"
    # ...while the 172.16.0.0/12 bypass this attempt installs is not a collision.
    assert "172.16.0.0/12" in routes.added


def test_the_plan_is_the_one_the_tun_configuration_uses():
    routes = FakeRouteAdapter()
    service = _service(routes)
    built = _start(service, routes, allow_lan=True)
    assert built["plan"].ipv4 == "172.19.0.1/30"
    assert built["plan"].addresses()[0] == "172.19.0.1/30"


# ---------------------------------------------------------------------------
# B. A genuine broad route in the original snapshot still collides
# ---------------------------------------------------------------------------


def test_pre_existing_broad_lan_route_is_still_a_collision():
    """A route that was there before we started is a real collision, not our noise."""
    host_rows = HOST_ROUTES + [
        {
            "family": 4,
            "destination": "172.16.0.0/12",
            "interface": "Ethernet 3",
            "ifindex": 11,
            "gateway": "192.168.70.1",
            "metric": 0,
        },
    ]
    host = FakeRouteAdapter(host_rows)
    before = [dict(row) for row in host.rows]
    service = _service(host)

    built = _start(service, host, allow_lan=True)

    # Allocation runs first, so the attempt aborts before touching the host at all.
    assert built["pid"] is None
    assert host.added == []
    assert host.rows == before


def test_allocator_refuses_when_every_candidate_is_taken():
    from src.core.tun_network_plan import plan_tun_networks

    with pytest.raises(TunNetworkExhausted):
        plan_tun_networks(HOST_PREFIXES + ["172.16.0.0/12"], capture_ipv6=False)


# ---------------------------------------------------------------------------
# C. Ordering: snapshot first, then routes, then config
# ---------------------------------------------------------------------------


def test_host_state_is_read_before_any_route_is_installed():
    routes = FakeRouteAdapter()
    service = _service(routes)
    seen = {}

    def spy(capture_ipv6):
        seen["routes_at_allocation"] = list(routes.added)
        from src.core.tun_network_plan import detect_plan_from_host as real

        return real(capture_ipv6)

    adapter = FakeNetworkAdapter(routes)
    with (
        patch("src.services.core_engines.singbox_service.detect_plan_from_host", side_effect=spy),
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.platform.factory.get_network_adapter", return_value=adapter),
        patch("src.core.tun_network_plan.interface_network_prefixes", side_effect=lambda: list(HOST_PREFIXES)),
        patch("src.platform.factory._is_windows", return_value=True),
        patch("src.platform.windows.settings._suppress_smhr"),
        patch.object(service, "_pre_launch_cleanup"),
        patch.object(service, "_wait_for_xray_ready", return_value=True),
        patch.object(service, "_write_config_and_start", return_value=True),
        patch.object(service, "_wait_for_tun_ready", return_value=True),
    ):
        assert service.start(xray_socks_port=10805, proxy_server_ip=["188.114.99.6"], allow_lan=True) == 4321

    assert seen["routes_at_allocation"] == []  # nothing of ours existed yet
    assert routes.added  # and then the bypass routes were installed


def test_the_builder_does_not_scan_the_host_when_given_a_plan():
    from src.core.tun_network_plan import TunNetworkPlan

    plan = TunNetworkPlan(ipv4="172.19.0.1/30", ipv6=None)
    with patch("src.core.config_builders.singbox_config_builder.detect_plan_from_host") as detect:
        SingboxConfigBuilder().build(socks_port=10805, proxy_server_ip=["188.114.99.6"], plan=plan)
    detect.assert_not_called()


def test_service_allocates_once_per_attempt():
    routes = FakeRouteAdapter()
    service = _service(routes)
    adapter = FakeNetworkAdapter(routes)
    with (
        patch("src.services.core_engines.singbox_service.detect_plan_from_host", wraps=detect_plan_from_host) as spy,
        patch("src.services.core_engines.singbox_service.get_network_adapter", return_value=adapter),
        patch("src.platform.factory.get_network_adapter", return_value=adapter),
        patch("src.core.tun_network_plan.interface_network_prefixes", side_effect=lambda: list(HOST_PREFIXES)),
        patch("src.platform.factory._is_windows", return_value=True),
        patch("src.platform.windows.settings._suppress_smhr"),
        patch.object(service, "_pre_launch_cleanup"),
        patch.object(service, "_wait_for_xray_ready", return_value=True),
        patch.object(service, "_write_config_and_start", return_value=True),
        patch.object(service, "_wait_for_tun_ready", return_value=True),
    ):
        service.start(xray_socks_port=10805, proxy_server_ip=["188.114.99.6"], allow_lan=True)
        service.start(xray_socks_port=10805, proxy_server_ip=["188.114.99.6"], allow_lan=True)
    assert spy.call_count == 2  # one per connection attempt, never more


# ---------------------------------------------------------------------------
# D. allow_lan behaviour
# ---------------------------------------------------------------------------


def test_allow_lan_off_installs_no_lan_routes():
    routes = FakeRouteAdapter()
    service = _service(routes)
    assert _start(service, routes, allow_lan=False)["pid"] == 4321
    assert not set(LAN_RANGES) & set(routes.added)


def test_allow_lan_on_installs_every_lan_range():
    routes = FakeRouteAdapter()
    service = _service(routes)
    assert _start(service, routes, allow_lan=True)["pid"] == 4321
    assert set(LAN_RANGES).issubset(set(routes.added))


def test_failed_start_after_lan_routes_removes_them_and_keeps_host_routes():
    routes = FakeRouteAdapter()
    before = [dict(row) for row in routes.rows]
    service = _service(routes)

    assert _start(service, routes, allow_lan=True, spawn_ok=False)["pid"] is None

    assert routes.added and set(routes.deleted) == set(routes.added)
    assert routes.rows == before  # nothing pre-existing was touched


def test_reconnect_after_cleanup_starts_with_a_clean_ownership_set():
    routes = FakeRouteAdapter()
    first = _service(routes)
    _start(first, routes, allow_lan=True, spawn_ok=False)
    assert first._route_manager._added_lan_routes == []

    second = _service(routes)
    assert _start(second, routes, allow_lan=True)["pid"] == 4321
    assert second._route_manager._added_lan_routes  # the new session owns its own


# ---------------------------------------------------------------------------
# F. Cleanup integrity
# ---------------------------------------------------------------------------


def test_cleanup_removes_only_this_sessions_routes():
    routes = FakeRouteAdapter()
    host_before = {row["destination"] for row in routes.rows}
    service = _service(routes)
    _start(service, routes, allow_lan=True, spawn_ok=False)

    service._route_manager.cleanup_routes()  # a second call must be a no-op
    assert set(routes.deleted) == set(routes.added)
    assert host_before <= {row["destination"] for row in routes.rows}


def test_route_addition_failure_is_not_tracked_as_installed():
    routes = FakeRouteAdapter()
    routes.fail_additions = True
    manager = RouteManagerService(route_adapter=routes)
    manager.add_lan_routes("192.168.70.1")
    assert manager._added_lan_routes == []


# ---------------------------------------------------------------------------
# One plan for the whole attempt: the orchestrator hands the same object down
# ---------------------------------------------------------------------------


def test_orchestrator_passes_one_plan_to_both_engines():
    from src.core.constants import MODE_VPN
    from src.services.connection.connection_orchestrator import ConnectionOrchestrator

    orchestrator = ConnectionOrchestrator(
        app_context=MagicMock(),
        network_validator=MagicMock(),
        xray_processor=MagicMock(),
        xray_service=MagicMock(),
        legacy_config_service=MagicMock(),
        singbox_service=MagicMock(),
    )
    orchestrator._uses_singbox_tun = MagicMock(return_value=True)
    orchestrator._prepare_configuration = MagicMock(return_value=({"inbounds": []}, 10805))
    orchestrator._start_xray = MagicMock(return_value=4321)
    orchestrator._start_singbox = MagicMock(return_value=999)
    orchestrator._verify_connection_health = MagicMock(return_value=True)
    orchestrator._finalize_connection = MagicMock(return_value={"ok": True})
    orchestrator._ensure_lan_firewall_rule = MagicMock()

    from src.core.tun_network_plan import TunNetworkPlan

    plan = TunNetworkPlan(ipv4="172.19.0.1/30", ipv6="fc00::172:19:0:1/126")
    with patch("src.services.connection.connection_orchestrator.detect_plan_from_host", return_value=plan) as detect:
        orchestrator._attempt_single_connection("original", {"inbounds": []}, MODE_VPN, True, "/tmp/x.json", None)

    detect.assert_called_once()  # one decision for the attempt
    assert orchestrator._prepare_configuration.call_args[0][3] is plan
    assert orchestrator._start_singbox.call_args[1]["tun_plan"] is plan
