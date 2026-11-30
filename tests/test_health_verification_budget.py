"""The verification retries share one deadline instead of multiplying it.

Three attempts over two endpoints at five seconds each is half a minute of
startup when the upstream is black-holed; each attempt now gets its share of a
single budget, and a slow attempt cannot push the total past it.
"""

from __future__ import annotations

import time

import pytest

from src.services.connection import connection_orchestrator as mod
from src.services.connection.connection_orchestrator import ConnectionOrchestrator


class _Tester:
    def __init__(self, succeed_on: int | None = None, sleep: float = 0.0):
        self.calls: list[float | None] = []
        self.succeed_on = succeed_on
        self.sleep = sleep

    def __call__(self, config, fetch_country=False, socks_port=0, timeout=None):
        self.calls.append(timeout)
        if self.sleep:
            time.sleep(self.sleep)
        ok = self.succeed_on is not None and len(self.calls) == self.succeed_on
        return ok, "42ms" if ok else "0ms", None


@pytest.fixture
def orchestrator(monkeypatch):
    def run(tester: _Tester, deadline: float = 20.0, port: int = 10805) -> bool:
        monkeypatch.setattr(mod, "HEALTH_DEADLINE_SECONDS", deadline, raising=False)
        monkeypatch.setattr(mod.ConnectionTester, "test_connection_sync", staticmethod(tester), raising=False)
        return ConnectionOrchestrator._verify_connection_health(
            object.__new__(ConnectionOrchestrator), {}, None, health_socks_port=port
        )

    return run


def test_a_healthy_first_attempt_passes_its_whole_budget(orchestrator):
    tester = _Tester(succeed_on=1)
    assert orchestrator(tester) is True
    assert len(tester.calls) == 1
    assert tester.calls[0] == pytest.approx(20.0 / 3, abs=0.1)


def test_every_attempt_failing_is_a_failure_after_three(orchestrator):
    tester = _Tester()
    assert orchestrator(tester) is False
    assert len(tester.calls) == 3
    # No attempt may be handed more than the whole budget, and none is left
    # without a usable timeout.
    assert all(3.0 <= t <= 20.0 for t in tester.calls)


def test_the_whole_verification_respects_its_deadline(orchestrator):
    tester = _Tester(sleep=0.6)
    started = time.monotonic()
    assert orchestrator(tester, deadline=1.0) is False
    assert time.monotonic() - started < 4.0
    assert len(tester.calls) < 3  # the deadline, not the retry count, ended it


def test_the_timeout_reaches_the_tester_instead_of_being_dropped(orchestrator):
    tester = _Tester(succeed_on=2)
    assert orchestrator(tester) is True
    assert all(t is not None and t >= 3.0 for t in tester.calls)


def test_the_final_message_counts_the_attempts_that_ran(orchestrator, monkeypatch):
    logged: list[str] = []
    monkeypatch.setattr(mod.logger, "warning", lambda msg, *a, **k: logged.append(str(msg)))
    tester = _Tester(sleep=1.0)
    assert orchestrator(tester, deadline=2.5) is False
    assert not any("failed after 3 attempts" in line for line in logged)
    assert any("Verification deadline reached after 1 attempts" in line for line in logged)
