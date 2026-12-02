"""CLI routing for Phase 8/9 operator commands: voice and kb commands must not fall
into the user-email path (regression: voice-purge-transcripts was unreachable)."""

from __future__ import annotations

from typing import Any

import pytest

from app import cli


def test_voice_purge_routes_to_operator_handler(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    from app.services.voice import sessions

    calls: list[int] = []
    monkeypatch.setattr(
        sessions,
        "purge_transcripts",
        lambda db, older_than_days: calls.append(older_than_days) or 3,
    )
    monkeypatch.setattr(cli, "_session_factory", lambda: lambda: _NullSession())
    assert cli.main(["voice-purge-transcripts", "--days", "7"]) == 0
    assert calls == [7] and "Removed 3 transcript turn(s)" in capsys.readouterr().out
    assert cli.main(["voice-purge-transcripts", "--days", "0"]) == 1


def test_kb_worker_command_runs_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import worker

    seen: list[Any] = []
    monkeypatch.setattr(worker, "worker_loop", lambda factory: seen.append(factory))
    monkeypatch.setattr(cli, "_session_factory", lambda: "factory")
    assert cli.main(["kb-worker"]) == 0 and seen == ["factory"]


class _NullSession:
    def __enter__(self) -> _NullSession:
        return self

    def __exit__(self, *a: Any) -> None:
        return None

    def close(self) -> None:
        return None


def test_worker_loop_drains_kb_then_testing_and_purges(monkeypatch: pytest.MonkeyPatch) -> None:
    """Phase 12: one worker runs KB jobs, then Testing Lab cases, and purges expired sessions."""
    import threading

    from app.services import worker
    from app.services.kb import ingest
    from app.services.testing import suites

    calls: list[str] = []
    stop = threading.Event()

    def kb(_: Any) -> str | None:
        calls.append("kb")
        return None

    def testing(_: Any) -> str | None:
        calls.append("testing")
        stop.set()
        return None

    monkeypatch.setattr(ingest, "run_once", kb)
    monkeypatch.setattr(suites, "run_once", testing)
    monkeypatch.setattr(worker, "purge_expired", lambda f: calls.append("purge") or 0)
    worker.worker_loop("factory", idle_sleep_s=0, stop=stop)
    assert calls[:3] == ["kb", "testing", "purge"]
