"""Operator CLI (trusted, server-side). Bootstraps the first owner without a UI.

python -m app.cli assign-role --email owner@example.com --role platform_owner
python -m app.cli remove-role --email someone@example.com --role admin
python -m app.cli list-roles --email someone@example.com
python -m app.cli telephony-process-pending          # recover stuck/failed webhook events
python -m app.cli telephony-purge-events --days 30   # webhook payload retention
python -m app.cli telephony-reencrypt-secrets        # after adding a new encryption key
python -m app.cli voice-purge-transcripts --days 30  # AI call transcript retention
python -m app.cli kb-worker                          # worker: KB ingestion + Testing Lab suites
"""

from __future__ import annotations

import argparse
import logging
import sys

from sqlalchemy import select

from app.core.errors import AppError
from app.db.models import User
from app.db.session import _session_factory
from app.services import authorization
from app.services.auth_service import normalize_email


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("assign-role", "remove-role"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--email", required=True)
        cmd.add_argument("--role", required=True)
    sub.add_parser("list-roles").add_argument("--email", required=True)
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
