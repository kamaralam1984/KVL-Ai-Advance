"""Operator `create-user` command: input validation that needs no database."""

from __future__ import annotations

import pytest

from app import cli


def _fail_db() -> None:
    raise AssertionError("database must not be touched")


def test_weak_password_is_rejected_before_db(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(cli.PASSWORD_ENV, "short")
    monkeypatch.setattr(cli, "_session_factory", _fail_db)
    assert cli.main(["create-user", "--email", "a@example.com", "--name", "Ann Lee"]) == 1
    assert "Password rejected" in capsys.readouterr().err


def test_mismatched_prompt_is_rejected(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(cli.PASSWORD_ENV, raising=False)
    answers = iter(["Correct-Horse-91!", "Different-Horse-91!"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(answers))
    monkeypatch.setattr(cli, "_session_factory", _fail_db)
    assert cli.main(["create-user", "--email", "a@example.com", "--name", "Ann Lee"]) == 1
    assert "do not match" in capsys.readouterr().err


def test_invalid_email_is_rejected(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(cli.PASSWORD_ENV, "Correct-Horse-91!")
    monkeypatch.setattr(cli, "_session_factory", _fail_db)
    assert cli.main(["create-user", "--email", "nope", "--name", "Ann Lee"]) == 1
    assert "valid --email" in capsys.readouterr().err


def test_bootstrap_owner_is_noop_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("BOOTSTRAP_OWNER_EMAIL", "BOOTSTRAP_OWNER_PASSWORD", "BOOTSTRAP_OWNER_NAME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cli, "_session_factory", _fail_db)
    assert cli.main(["bootstrap-owner"]) == 0
    assert "skipped" in capsys.readouterr().out


def test_bootstrap_owner_needs_both_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BOOTSTRAP_OWNER_EMAIL", "owner@example.com")
    monkeypatch.delenv("BOOTSTRAP_OWNER_PASSWORD", raising=False)
    monkeypatch.setattr(cli, "_session_factory", _fail_db)
    assert cli.main(["bootstrap-owner"]) == 1
    assert "BOOTSTRAP_OWNER_PASSWORD" in capsys.readouterr().err
