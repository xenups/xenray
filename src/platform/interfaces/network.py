"""Network interface and NIC discovery abstraction contract."""

from __future__ import annotations

import subprocess
from abc import ABC, abstractmethod
from typing import Optional


class INetworkAdapter(ABC):
    """Physical-NIC discovery: IP + DNS, no name blacklists or IP heuristics."""

    @abstractmethod
    def get_physical_nic_candidates(self) -> list[dict]:
        """Physical, up, gateway-bearing adapters: [{"name","ip","iftype",
        "operstatus","gateway"}]. Empty when none/unavailable."""

    @abstractmethod
    def get_physical_lan_ip(self) -> Optional[str]:
        """Primary physical LAN IPv4, or None if unavailable (never fabricated)."""

    @abstractmethod
    def get_system_dns_servers(self) -> list[str]:
        """System DNS servers (physical adapters only)."""

    @abstractmethod
    def get_primary_interface(self):
        """(name, ip, subnet, gateway) of the default-route interface."""

    @abstractmethod
    def ping_mtu(self, host: str, payload_size: int, timeout: int) -> bool:
        """Ping host with Don't Fragment (DF) flag set for the given payload size."""

    def is_interface_ready(self, interface_name: str, expected_ip: Optional[str] = None) -> bool:
        """Check if a network interface is created, up, and bound to the expected IP."""
        return False

    def get_route_table(self) -> list[dict]:
        """Rows of ``{"family", "destination", "interface", "ifindex", "gateway", "metric"}``.

        Only what the OS actually routes decides whether the host has IPv6 worth
        capturing and which prefixes a TUN network must avoid; adapter names and
        their order say nothing about either. Implementations that cannot
        enumerate routes return an empty list, which callers read as "unknown".
        """
        return _read_posix_route_table()

    def get_ipv6_default_route(self) -> Optional[dict]:
        """The lowest-metric ``::/0`` route, or None when the host has no IPv6 path."""
        candidates = [r for r in self.get_route_table() if r.get("family") == 6 and r.get("destination") == "::/0"]
        if not candidates:
            return None
        return min(candidates, key=lambda row: row.get("metric") or 0)

    def start_interface_watcher(self, on_change_callback) -> None:
        """Start listening for network interface changes (link flap, gateway change)."""
        pass

    def stop_interface_watcher(self) -> None:
        """Stop listening for network interface changes."""
        pass


def _run(command: list[str]) -> str:
    """Run a route-inspection command; failure is silence, never an exception."""
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout


def _read_posix_route_table() -> list[dict]:
    """iproute2 (Linux) or BSD ``netstat -rn`` (macOS) route rows."""
    rows: list[dict] = []
    for family, flag in ((4, "-4"), (6, "-6")):
        output = _run(["ip", flag, "route", "show"])
        if output:
            rows.extend(_parse_ip_route(output, family))
    if rows:
        return rows
    for family, flag in ((4, "inet"), (6, "inet6")):
        rows.extend(_parse_netstat(_run(["netstat", "-rn", "-f", flag]), family))
    return rows


def _parse_ip_route(output: str, family: int) -> list[dict]:
    rows = []
    for line in output.splitlines():
        tokens = line.split()
        if not tokens:
            continue
        if tokens[0] == "default":
            destination = "::/0" if family == 6 else "0.0.0.0/0"
        else:
            destination = tokens[0]
        row = {
            "family": family,
            "destination": destination,
            "interface": None,
            "ifindex": None,
            "gateway": None,
            "metric": 0,
        }
        for index, token in enumerate(tokens):
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if token == "dev":
                row["interface"] = following
            elif token == "via":
                row["gateway"] = following
            elif token == "metric" and following:
                try:
                    row["metric"] = int(following)
                except ValueError:
                    pass
        rows.append(row)
    return rows


def _parse_netstat(output: str, family: int) -> list[dict]:
    rows = []
    for line in output.splitlines():
        tokens = line.split()
        if len(tokens) < 4 or tokens[0] in {"Routing", "Internet", "Destination"}:
            continue
        destination = tokens[0]
        if destination == "default":
            destination = "::/0" if family == 6 else "0.0.0.0/0"
        rows.append(
            {
                "family": family,
                "destination": destination,
                "interface": tokens[-1],
                "ifindex": None,
                "gateway": tokens[1],
                "metric": 0,
            }
        )
    return rows
