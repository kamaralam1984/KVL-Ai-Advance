"""Central rate-limit rules and a PostgreSQL-backed fixed-window limiter.

Limits are temporary throttles (never permanent lockouts) and are shared across
API instances because counters live in the database. Counters are written on a
separate connection so they persist even when the request transaction rolls back.
Keys contain only SHA-256 fingerprints of identifiers (IP, email, user id).
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import Engine, text

from app.core.config import get_settings
from app.core.errors import RateLimitedError
from app.core.security import fingerprint

logger = logging.getLogger("kvl.security")


@dataclass(frozen=True)
class RateLimitRule:
    name: str
    limit: int
    window_s: int


def _rule(name: str, limit: int, window_s: int) -> RateLimitRule:
    return RateLimitRule(name, limit, window_s)


# Documented in docs/security/rate-limits.md — keep both in sync.
RULES: Final[dict[str, RateLimitRule]] = {
    r.name: r
    for r in (
        _rule("login_ip", 30, 15 * 60),
        _rule("login_account_failures", 10, 15 * 60),
        _rule("register_ip", 10, 60 * 60),
        _rule("verification_resend_ip", 10, 60 * 60),
        _rule("verification_resend_account", 3, 60 * 60),
        _rule("password_reset_request_ip", 10, 60 * 60),
        _rule("password_reset_request_account", 3, 60 * 60),
        _rule("token_redeem_ip", 20, 15 * 60),
        _rule("password_change_user", 5, 15 * 60),
        # Phase 3 — workspaces
        _rule("tenant_create_user", 10, 24 * 60 * 60),
        _rule("slug_check_user", 120, 15 * 60),
        _rule("invite_tenant", 100, 24 * 60 * 60),
        _rule("invite_actor", 30, 60 * 60),
        _rule("invitation_redeem_ip", 30, 15 * 60),
        # Phase 5 — CRM
        _rule("crm_import_user", 30, 60 * 60),
        _rule("crm_export_user", 30, 60 * 60),
        # Phase 6 — telephony
        # Phase 7 raised these for manual dialing (an agent can place ~2 calls/minute).
        _rule("telephony_call_user", 120, 60 * 60),
        _rule("telephony_call_tenant", 2000, 24 * 60 * 60),
        _rule("telephony_test_user", 30, 60 * 60),
        _rule("telephony_webhook_provider", 1200, 5 * 60),
        # Phase 7 — dialer
        _rule("dialer_token_user", 60, 60 * 60),
        # Phase 8 — AI voice test calls (sandbox workflow, spec §21)
        _rule("voice_test_call_user", 10, 60 * 60),
        _rule("voice_test_call_tenant", 50, 24 * 60 * 60),
        _rule("voice_engine_check_user", 20, 60 * 60),
        # Phase 9 — knowledge base
        _rule("kb_upload_user", 200, 60 * 60),
        _rule("kb_search_user", 1200, 60 * 60),
        # Phase 10 — agent builder
        _rule("agent_save_user", 600, 60 * 60),
        _rule("agent_preview_user", 60, 60 * 60),
        # Phase 11 — voice studio (previews also have a per-workspace 24 h quota)
        _rule("voice_preview_user", 30, 60 * 60),
        _rule("voice_sample_user", 240, 60 * 60),
        _rule("voice_catalog_refresh_tenant", 20, 60 * 60),
        _rule("voice_profile_save_user", 600, 60 * 60),
        # Phase 12 — testing lab
        _rule("testing_turn_user", 300, 60 * 60),
        _rule("testing_session_user", 120, 60 * 60),
        _rule("testing_suite_run_tenant", 30, 60 * 60),
        _rule("testing_export_user", 60, 60 * 60),
        # Phase 14 — auto dialer controls (start is also idempotent)
        _rule("execution_start_tenant", 30, 60 * 60),
        _rule("execution_control_user", 120, 60 * 60),
        _rule("execution_preview_user", 120, 60 * 60),
        # Own-voice studio
        _rule("voice_clone_write_user", 60, 60 * 60),
        _rule("voice_clone_upload_user", 900, 60 * 60),
        _rule("voice_clone_export_user", 20, 60 * 60),
        # Phase 15 — call center (heartbeat every ~15 s; events polled every ~2 s)
        _rule("callcenter_heartbeat_user", 600, 60 * 60),
        _rule("callcenter_events_user", 3600, 60 * 60),
        _rule("callcenter_action_user", 600, 60 * 60),
        _rule("callcenter_admin_user", 300, 60 * 60),
        _rule("callcenter_assist_user", 120, 60 * 60),
        # Phase 16 — call intelligence (processing calls the AI provider: bounded)
        _rule("intelligence_process_user", 120, 60 * 60),
        _rule("intelligence_search_user", 600, 60 * 60),
        _rule("intelligence_write_user", 600, 60 * 60),
        _rule("intelligence_export_user", 20, 60 * 60),
        # Phase 17 — workflows (inbound webhooks per token; manual runs and tests per user)
        _rule("workflow_webhook_token", 600, 60 * 60),
        _rule("workflow_run_user", 300, 60 * 60),
        _rule("workflow_write_user", 600, 60 * 60),
        # Phase 18 — analytics (live queries are bounded per user)
        _rule("analytics_query_user", 1200, 60 * 60),
        _rule("analytics_export_user", 60, 60 * 60),
        # Phase 19 — billing (plan changes / checkout per workspace; provider webhooks per IP)
        _rule("billing_change_tenant", 30, 60 * 60),
        _rule("billing_webhook_ip", 600, 60),
        # Phase 20 — second-factor attempts (challenges are also capped at 5 tries each)
        _rule("mfa_verify_ip", 30, 15 * 60),
        _rule("mfa_user", 20, 15 * 60),
        # Customizable shell — layout saves are debounced client-side; this caps abuse.
        _rule("ui_prefs_user", 120, 60 * 60),
    )
}

_UPSERT = text(
    """
    INSERT INTO rate_limit_buckets (key, window_start, count, expires_at)
    VALUES (:key, :window_start, 1, :expires_at)
    ON CONFLICT (key, window_start)
    DO UPDATE SET count = rate_limit_buckets.count + 1
    RETURNING count
    """
)
_PEEK = text(
    "SELECT count FROM rate_limit_buckets WHERE key = :key AND window_start = :window_start"
)
_PURGE = text("DELETE FROM rate_limit_buckets WHERE expires_at < :now")


class RateLimiter:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @staticmethod
    def _window(rule: RateLimitRule, now: datetime) -> tuple[datetime, datetime, int]:
        epoch = int(now.timestamp())
        start_s = epoch - (epoch % rule.window_s)
        start = datetime.fromtimestamp(start_s, tz=UTC)
        retry_after = max(1, start_s + rule.window_s - epoch)
        return start, start + timedelta(seconds=rule.window_s), retry_after

    @staticmethod
    def _key(rule: RateLimitRule, identifier: str) -> str:
        return f"{rule.name}:{fingerprint(identifier)}"

    def hit(self, rule_name: str, identifier: str | None) -> None:
        """Count one attempt; raise RateLimitedError once the window's limit is exceeded."""
        if not get_settings().rate_limit_enabled or not identifier:
            return
        rule = RULES[rule_name]
        now = datetime.now(UTC)
        start, end, retry_after = self._window(rule, now)
        with self.engine.begin() as conn:
            count = conn.execute(
                _UPSERT,
                {"key": self._key(rule, identifier), "window_start": start, "expires_at": end},
            ).scalar_one()
            if secrets.randbelow(100) == 0:
                conn.execute(_PURGE, {"now": now})
        if count > rule.limit:
            logger.warning("rate_limited", extra={"rule": rule.name})
            raise RateLimitedError(retry_after)

    def check(self, rule_name: str, identifier: str | None) -> None:
        """Raise if the window is already exhausted, without counting an attempt."""
        if not get_settings().rate_limit_enabled or not identifier:
            return
        rule = RULES[rule_name]
        start, _, retry_after = self._window(rule, datetime.now(UTC))
        with self.engine.connect() as conn:
            count = conn.execute(
                _PEEK, {"key": self._key(rule, identifier), "window_start": start}
            ).scalar()
        if count is not None and count >= rule.limit:
            logger.warning("rate_limited", extra={"rule": rule.name})
            raise RateLimitedError(retry_after)
