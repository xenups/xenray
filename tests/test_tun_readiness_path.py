"""The TUN's own subnet must be routed through the TUN, not the LAN gateway.

``allow_lan`` installs broad bypass routes (``172.16.0.0/12``) that also cover
the allocated ``172.19.0.0/30``. Only longest-prefix match tells them apart, so
readiness checks the effective route instead of trusting the address alone.
"""

from src.platform.interfaces.route import IRouteAdapter
from src.services.connection.route_manager_service import RouteManagerService
from src.services.core_engines.singbox_service import SingboxService

TUN_NAME = "xenray-tun"
HOST_PREFIXES = ["192.168.70.0/24", "172.18.0.0/20", "172.22.96.0/20", "127.0.0.0/8"]


class FakeRouteAdapter(IRouteAdapter):
    def __init__(self, rows):
        self.rows = rows

    def add_host_route(self, ip, gateway):
        return True

    def add_cidr_route(self, network, gateway):
        return True

    def delete_host_route(self, ip):
        return True

    def delete_cidr_route(self, network):
        return True


class FakeNetworkAdapter:
    def __init__(self, rows):
        self._rows = rows

    def get_route_table(self):
        return list(self._rows)


def _service(rows=None):
    service = SingboxService.__new__(SingboxService)
    service._route_manager = RouteManagerService(route_adapter=FakeRouteAdapter(rows or []))
    return service


# ---------------------------------------------------------------------------


def _row(destination, interface, family=4, metric=0):
    return {
        "family": family,
        "destination": destination,
        "interface": interface,
        "ifindex": 11,
        "gateway": None,
        "metric": metric,
    }


def test_tun_subnet_beat_the_broader_lan_route():
    from src.platform.interfaces.network import effective_route

    table = [
        _row("0.0.0.0/0", TUN_NAME),
        _row("172.16.0.0/12", "Ethernet 3"),
        _row("172.19.0.0/30", TUN_NAME),
    ]
    assert effective_route(table, "172.19.0.1")["interface"] == TUN_NAME
    # and a real LAN destination still leaves through the physical NIC
    assert effective_route(table, "172.18.5.5")["interface"] == "Ethernet 3"


def test_effective_route_is_family_aware_and_metric_aware():
    from src.platform.interfaces.network import effective_route

    table = [
        _row("::/0", "Ethernet 3", 6, metric=25),
        _row("::/0", TUN_NAME, 6, metric=5),
        _row("fc00::172:18:0:1/126", TUN_NAME, 6),
    ]
    assert effective_route(table, "fc00::172:18:0:1")["interface"] == TUN_NAME
    assert effective_route(table, "2a01:5ec0::1")["interface"] == TUN_NAME
    assert effective_route(table, "172.19.0.1") is None


def test_readiness_rejects_a_tun_address_routed_through_the_lan():
    rows = [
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
            "destination": "172.16.0.0/12",
            "interface": "Ethernet 3",
            "ifindex": 11,
            "gateway": "192.168.70.1",
            "metric": 0,
        },
    ]
    service = _service(rows)
    adapter = FakeNetworkAdapter(rows)
    assert service._verify_tun_owns_its_subnet(adapter, TUN_NAME, ["172.19.0.1/30"]) is False


def test_readiness_accepts_the_tun_path_or_an_unreadable_table():
    healthy = [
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
            "destination": "172.19.0.0/30",
            "interface": TUN_NAME,
            "ifindex": 15,
            "gateway": None,
            "metric": 0,
        },
    ]
    service = _service(healthy)
    assert service._verify_tun_owns_its_subnet(FakeNetworkAdapter(healthy), TUN_NAME, ["172.19.0.1/30"]) is True

    assert service._verify_tun_owns_its_subnet(FakeNetworkAdapter([]), TUN_NAME, ["172.19.0.1/30"]) is True
