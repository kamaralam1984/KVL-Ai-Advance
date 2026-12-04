"""Operator CLI (trusted, server-side). Bootstraps the first owner without a UI.

python -m app.cli assign-role --email owner@example.com --role platform_owner
python -m app.cli remove-role --email someone@example.com --role admin
python -m app.cli list-roles --email someone@example.com
python -m app.cli create-user --email owner@example.com --name "Owner Name" --role platform_owner
    # password: $KVL_NEW_USER_PASSWORD if set, otherwise prompted (hidden). Never a CLI arg.
python -m app.cli bootstrap-owner                    # deploy step; reads BOOTSTRAP_OWNER_* env
python -m app.cli telephony-process-pending          # recover stuck/failed webhook events
python -m app.cli telephony-purge-events --days 30   # webhook payload retention
python -m app.cli telephony-reencrypt-secrets        # after adding a new encryption key
python -m app.cli voice-purge-transcripts --days 30  # AI call transcript retention
python -m app.cli kb-worker                          # worker: KB ingestion + Testing Lab suites
"""

from __future__ import annotations

import argparse
import getpass
import logging
import os
import sys

from sqlalchemy import select

from app.core.errors import AppError
from app.db.models import User
from app.db.session import _session_factory
from app.services import authorization
from app.services.auth_service import normalize_email, utcnow

PASSWORD_ENV = "KVL_NEW_USER_PASSWORD"  # noqa: S105 - env var name, not a secret


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("assign-role", "remove-role"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--email", required=True)
        cmd.add_argument("--role", required=True)
    sub.add_parser("list-roles").add_argument("--email", required=True)
    create = sub.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", default=None)
    sub.add_parser("bootstrap-owner")
    sub.add_parser("telephony-process-pending")
    sub.add_parser("telephony-purge-events").add_argument("--days", type=int, default=30)
    sub.add_parser("telephony-reencrypt-secrets")
    sub.add_parser("voice-purge-transcripts").add_argument("--days", type=int, default=30)
    sub.add_parser("kb-worker")
    args = parser.parse_args(argv)

    if args.command.startswith(("telephony-", "voice-")):
        return _telephony(args)
    if args.command == "kb-worker":
        from app.services.worker import worker_loop

        logging.basicConfig(level=logging.INFO)
        worker_loop(_session_factory())  # KB ingestion + Testing Lab suite cases
        return 0

    if args.command == "create-user":
        return _create_user(args)
    if args.command == "bootstrap-owner":
        return _bootstrap_owner()

    with _session_factory()() as db:
        user = db.scalar(select(User).where(User.email == normalize_email(args.email)))
        if user is None:
            print("No user with that email.", file=sys.stderr)
            return 1
        try:
            if args.command == "assign-role":
                changed = authorization.assign_role(
                    db,
                    target_user_id=user.id,
                    role_name=args.role,
                    actor_id=None,
                    actor_perms=None,
                    client=None,
                )
                print("Role assigned." if changed else "User already has that role.")
            elif args.command == "remove-role":
                changed = authorization.remove_role(
                    db,
                    target_user_id=user.id,
                    role_name=args.role,
                    actor_id=None,
                    actor_perms=None,
                    client=None,
                )
                print("Role removed." if changed else "User did not have that role.")
            print("Roles: " + (", ".join(authorization.user_role_names(db, user.id)) or "(none)"))
        except AppError as exc:
            print(exc.message, file=sys.stderr)
            return 1
    return 0


def _read_password() -> str:
    password = os.environ.get(PASSWORD_ENV)
    if password:
        return password
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        raise ValueError("Passwords do not match.")
    return password


def _create_user(args: argparse.Namespace) -> int:
    try:
        password = _read_password()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return _upsert_user(args.email, args.name, password, args.role)


def _bootstrap_owner() -> int:
    """Ensure the platform owner from BOOTSTRAP_OWNER_* env exists (no-op when unset).

    Runs after migrations on every deploy, so it is idempotent: an account whose
    password already matches is left untouched (sessions stay valid).
    """
    email = os.environ.get("BOOTSTRAP_OWNER_EMAIL", "").strip()
    password = os.environ.get("BOOTSTRAP_OWNER_PASSWORD", "")
    if not email and not password:
        print("Owner bootstrap: not configured, skipped.")
        return 0
    if not email or not password:
        print("Set both BOOTSTRAP_OWNER_EMAIL and BOOTSTRAP_OWNER_PASSWORD.", file=sys.stderr)
        return 1
    name = os.environ.get("BOOTSTRAP_OWNER_NAME", "").strip() or "Platform Owner"
    return _upsert_user(email, name, password, PROTECTED_OWNER_ROLE)


PROTECTED_OWNER_ROLE = "platform_owner"


def _upsert_user(raw_email: str, raw_name: str, password: str, role: str | None) -> int:
    """Create (or repair) a verified, active account and optionally grant a role.

    The password is validated with the sign-up policy and stored as an Argon2id
    hash. If an existing account's password differs it is reset and that
    account's sessions are revoked; if it already matches nothing is changed.
    """
    from app.core.config import get_settings
    from app.core.security import hash_password, password_problems, verify_password
    from app.services.auth_service import revoke_user_sessions

    email = normalize_email(raw_email)
    full_name = " ".join(raw_name.split())
    if not email or "@" not in email or not full_name:
        print("A valid --email and --name are required.", file=sys.stderr)
        return 1
    problems = password_problems(
        password,
        min_length=get_settings().password_min_length,
        email=email,
        full_name=full_name,
    )
    if problems:
        print("Password rejected: " + " ".join(problems), file=sys.stderr)
        return 1

    with _session_factory()() as db:
        now = utcnow()
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email,
                full_name=full_name,
                password_hash=hash_password(password),
                password_changed_at=now,
                email_verified_at=now,
            )
            db.add(user)
            db.flush()
            print("User created.")
        else:
            if user.status != "active":
                user.status = "active"
            if user.email_verified_at is None:
                user.email_verified_at = now
            if verify_password(user.password_hash, password):
                print("User exists; password unchanged.")
            else:
                user.password_hash = hash_password(password)
                user.password_changed_at = now
                revoke_user_sessions(db, user.id, reason="password_reset")
                print("User exists; password reset and sessions revoked.")
        try:
            if role and role not in authorization.user_role_names(db, user.id):
                authorization.assign_role(
                    db,
                    target_user_id=user.id,
                    role_name=role,
                    actor_id=None,
                    actor_perms=None,
                    client=None,
                )
            db.commit()
        except AppError as exc:
            db.rollback()
            print(exc.message, file=sys.stderr)
            return 1
        print("Roles: " + (", ".join(authorization.user_role_names(db, user.id)) or "(none)"))
    return 0


def _telephony(args: argparse.Namespace) -> int:
    from app.services.telephony import secrets as vault
    from app.services.telephony import service as telephony

    with _session_factory()() as db:
        if args.command == "telephony-reencrypt-secrets":
            try:
                print(f"Re-encrypted {vault.reencrypt_all(db)} stored credential(s).")
            except AppError as exc:
                print(exc.message, file=sys.stderr)
                return 1
            return 0
        if args.command == "telephony-process-pending":
            counts = telephony.process_pending(db)
            summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items())) or "nothing pending"
            print(f"Webhook events: {summary}.")
            return 1 if counts.get("failed") else 0
        if args.days < 1:
            print("--days must be at least 1.", file=sys.stderr)
            return 1
        if args.command == "voice-purge-transcripts":
            from app.services.voice import sessions as voice_sessions

            removed = voice_sessions.purge_transcripts(db, older_than_days=args.days)
            print(f"Removed {removed} transcript turn(s) older than {args.days} day(s).")
            return 0
        removed = telephony.purge_webhook_events(db, older_than_days=args.days)
        print(f"Removed {removed} webhook event(s) older than {args.days} day(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
