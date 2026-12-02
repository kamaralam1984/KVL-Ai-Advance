"""Application-managed authentication flows (ADR-201).

Functions return the emails to send so the HTTP layer can dispatch them after
the response (see app.services.email). All responses that could reveal whether
an account exists are generic, and the work done is equalised where practical.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.client_info import ClientInfo
from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, UnauthorizedError
from app.core.rate_limit import RateLimiter
from app.core.security import (
    dummy_password_hash,
    fingerprint,
    hash_password,
    hash_token,
    new_token,
    password_needs_rehash,
    password_problems,
    verify_password,
)
from app.db.models import AuthToken, User, UserSession
from app.services import email_templates as tpl
from app.services.email import OutgoingEmail
from app.services.security_events import record_event
from app.services.user_agent import describe_user_agent

INVALID_CREDENTIALS = "Incorrect email or password."
LAST_SEEN_RESOLUTION = timedelta(seconds=60)
NEW_DEVICE_LOOKBACK = timedelta(days=90)


class WeakPasswordError(AppError):
    status_code = 422
    code = "weak_password"


class InvalidTokenError(AppError):
    code = "token_invalid"


@dataclass(frozen=True)
class IssuedSession:
    session: UserSession
    token: str
    csrf_token: str


@dataclass
class Outbox:
    """Emails produced by a flow, keyed by the user they concern (for logs)."""

    items: list[tuple[OutgoingEmail, uuid.UUID]] = field(default_factory=list)

    def add(self, msg: OutgoingEmail, user_id: uuid.UUID) -> None:
        self.items.append((msg, user_id))


def utcnow() -> datetime:
    return datetime.now(UTC)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _links() -> tuple[str, str]:
    base = get_settings().web_base_url
    return f"{base}/login", f"{base}/forgot-password"


def _check_password(password: str, *, email: str | None, full_name: str | None) -> None:
    problems = password_problems(
        password, min_length=get_settings().password_min_length, email=email, full_name=full_name
    )
    if problems:
        raise WeakPasswordError("Choose a stronger password.", details={"problems": problems})


# ---------------------------------------------------------------------------
# One-time email tokens
# ---------------------------------------------------------------------------


def _issue_token(db: Session, user_id: uuid.UUID, purpose: str, ttl: timedelta) -> str:
    now = utcnow()
    # Superseding: only the most recent token of a purpose is redeemable.
    db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user_id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None)
        )
        .values(used_at=now)
    )
    raw = new_token()
    db.add(
        AuthToken(
            user_id=user_id, purpose=purpose, token_hash=hash_token(raw), expires_at=now + ttl
        )
    )
    return raw


def _redeem_token(db: Session, raw: str, purpose: str) -> AuthToken:
    token = db.scalar(
        select(AuthToken)
        .where(AuthToken.token_hash == hash_token(raw), AuthToken.purpose == purpose)
        .with_for_update()
    )
    if token is None or token.used_at is not None:
        raise InvalidTokenError("This link is invalid or has already been used.")
    if token.expires_at <= utcnow():
        raise InvalidTokenError("This link has expired. Request a new one.", code="token_expired")
    token.used_at = utcnow()
    return token


def _verification_email(db: Session, user: User) -> OutgoingEmail:
    s = get_settings()
    raw = _issue_token(
        db, user.id, "email_verification", timedelta(minutes=s.verification_token_ttl_minutes)
    )
    return tpl.verification_email(
        user.email,
        user.full_name,
        f"{s.web_base_url}/verify-email#token={raw}",
        max(1, s.verification_token_ttl_minutes // 60),
    )


# ---------------------------------------------------------------------------
# Registration & verification
# ---------------------------------------------------------------------------


def register(
    db: Session,
    limiter: RateLimiter,
    *,
    email: str,
    full_name: str,
    password: str,
    client: ClientInfo,
) -> Outbox:
    settings = get_settings()
    if not settings.registration_enabled:
        raise ForbiddenError("Registration is currently closed.", code="registration_disabled")
    limiter.hit("register_ip", client.ip)
    email = normalize_email(email)
    full_name = " ".join(full_name.split())
    _check_password(password, email=email, full_name=full_name)
    password_hash = hash_password(password)  # always hash: equal work for new/existing emails

    outbox = Outbox()
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        if existing.email_verified_at is None and existing.status == "active":
            outbox.add(_verification_email(db, existing), existing.id)
        else:
            login_url, reset_url = _links()
            outbox.add(
                tpl.account_exists_email(existing.email, existing.full_name, login_url, reset_url),
                existing.id,
            )
        record_event(
            db,
            "registration",
            "failure",
            user_id=existing.id,
            client=client,
            details={"reason": "email_in_use"},
        )
        db.commit()
        return outbox

    user = User(
        email=email, full_name=full_name, password_hash=password_hash, password_changed_at=utcnow()
    )
    db.add(user)
    db.flush()
    # No roles are granted at registration: platform roles are operator-only, and
    # workspace roles come from creating or joining a workspace (ADR-303).
    outbox.add(_verification_email(db, user), user.id)
    record_event(db, "registration", "success", user_id=user.id, client=client)
    db.commit()
    return outbox


def verify_email(db: Session, limiter: RateLimiter, *, token: str, client: ClientInfo) -> None:
    limiter.hit("token_redeem_ip", client.ip)
    try:
        record = _redeem_token(db, token, "email_verification")
    except InvalidTokenError as exc:
        db.rollback()
        record_event(
            db, "email_verification", "failure", client=client, details={"reason": exc.code}
        )
        db.commit()
        raise
    user = db.get(User, record.user_id)
    if user is not None and user.email_verified_at is None:
        user.email_verified_at = utcnow()
    record_event(db, "email_verification", "success", user_id=record.user_id, client=client)
    db.commit()


def resend_verification(
    db: Session, limiter: RateLimiter, *, email: str, client: ClientInfo
) -> Outbox:
    email = normalize_email(email)
    limiter.hit("verification_resend_ip", client.ip)
    limiter.hit("verification_resend_account", email)
    outbox = Outbox()
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and user.email_verified_at is None and user.status == "active":
        outbox.add(_verification_email(db, user), user.id)
        record_event(db, "verification_resend", "success", user_id=user.id, client=client)
        db.commit()
    return outbox


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


def _idle_timeout() -> timedelta:
    return timedelta(minutes=get_settings().session_idle_timeout_minutes)


def idle_expires_at(session: UserSession) -> datetime:
    return min(session.last_seen_at + _idle_timeout(), session.expires_at)


def _is_active(session: UserSession, now: datetime) -> bool:
    return session.revoked_at is None and idle_expires_at(session) > now


def issue_session(db: Session, user: User, client: ClientInfo) -> IssuedSession:
    now = utcnow()
    token, csrf = new_token(), new_token()
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        csrf_token_hash=hash_token(csrf),
        last_seen_at=now,
        expires_at=now + timedelta(hours=get_settings().session_absolute_lifetime_hours),
        ip_address=client.ip,
        user_agent=client.user_agent,
    )
    db.add(session)
    db.flush()
    return IssuedSession(session=session, token=token, csrf_token=csrf)


def validate_session(db: Session, token: str) -> tuple[UserSession, User] | None:
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == hash_token(token))
    ).first()
    if row is None:
        return None
    session, user = row[0], row[1]
    now = utcnow()
    if not _is_active(session, now) or user.status != "active":
        return None
    if now - session.last_seen_at > LAST_SEEN_RESOLUTION:
        session.last_seen_at = now
        db.commit()
    return session, user


def revoke_session(db: Session, session: UserSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        session.revoke_reason = reason


def revoke_user_sessions(
    db: Session, user_id: uuid.UUID, reason: str, *, keep_session_id: uuid.UUID | None = None
) -> int:
    stmt = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if keep_session_id is not None:
        stmt = stmt.where(UserSession.id != keep_session_id)
    result = db.execute(stmt.values(revoked_at=utcnow(), revoke_reason=reason))
    return int(getattr(result, "rowcount", 0) or 0)


def active_sessions(db: Session, user_id: uuid.UUID) -> list[UserSession]:
    now = utcnow()
    rows = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.last_seen_at.desc())
    ).all()
    return [s for s in rows if _is_active(s, now)]


# ---------------------------------------------------------------------------
# Login / logout
# ---------------------------------------------------------------------------


def _is_new_device(db: Session, user: User, client: ClientInfo) -> bool:
    since = utcnow() - NEW_DEVICE_LOOKBACK
    previous = db.execute(
        select(UserSession.ip_address, UserSession.user_agent).where(
            UserSession.user_id == user.id, UserSession.created_at >= since
        )
    ).all()
    if not previous:
        return False  # first sign-in after verification: nothing to compare against
    return all((ip, ua) != (client.ip, client.user_agent) for ip, ua in previous)


def login(
    db: Session,
    limiter: RateLimiter,
    *,
    email: str,
    password: str,
    client: ClientInfo,
    replaced_session: UserSession | None,
) -> tuple[User, IssuedSession, Outbox]:
    email = normalize_email(email)
    limiter.hit("login_ip", client.ip)
    limiter.check("login_account_failures", email)

    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        verify_password(dummy_password_hash(), password)
        limiter.hit("login_account_failures", email)
        record_event(
            db,
            "login",
            "failure",
            client=client,
            details={"reason": "unknown_account", "identifier": fingerprint(email)},
        )
        db.commit()
        raise UnauthorizedError(INVALID_CREDENTIALS, code="invalid_credentials")

    if not verify_password(user.password_hash, password):
        limiter.hit("login_account_failures", email)
        record_event(
            db,
            "login",
            "failure",
            user_id=user.id,
            client=client,
            details={"reason": "bad_password"},
        )
        db.commit()
        raise UnauthorizedError(INVALID_CREDENTIALS, code="invalid_credentials")

    # Below here the caller has proven knowledge of the password.
    if user.status != "active":
        record_event(
            db,
            "login",
            "failure",
            user_id=user.id,
            client=client,
            details={"reason": "account_disabled"},
        )
        db.commit()
        raise ForbiddenError(
            "This account is disabled. Contact your administrator.", code="account_disabled"
        )
    if user.email_verified_at is None:
        record_event(
            db,
            "login",
            "failure",
            user_id=user.id,
            client=client,
            details={"reason": "email_not_verified"},
        )
        db.commit()
        raise ForbiddenError(
            "Confirm your email address before signing in. Check your inbox or request a new link.",
            code="email_not_verified",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    from app.services import mfa as mfa_service  # local: avoids import cycle

    if mfa_service.is_enabled(db, user.id):
        # Phase 20: no session until the second factor is proven (single-use challenge).
        challenge = mfa_service.create_challenge(db, user, client)
        record_event(
            db,
            "login",
            "success",
            user_id=user.id,
            client=client,
            details={"stage": "password", "mfa": "pending"},
        )
        db.commit()
        raise MfaRequiredError(
            "Enter the code from your authenticator app.", details={"challenge": challenge}
        )
    return _finish_login(db, user, client, replaced_session, mfa_verified=False)


class MfaRequiredError(AppError):
    status_code = 401
    code = "mfa_required"


def complete_mfa_login(
    db: Session,
    limiter: RateLimiter,
    *,
    challenge: str,
    code: str,
    client: ClientInfo,
    replaced_session: UserSession | None,
) -> tuple[User, IssuedSession, Outbox]:
    from app.services import mfa as mfa_service

    limiter.hit("mfa_verify_ip", client.ip)
    user, _method = mfa_service.resolve_challenge(db, challenge, code, client)
    return _finish_login(db, user, client, replaced_session, mfa_verified=True)


def _finish_login(
    db: Session,
    user: User,
    client: ClientInfo,
    replaced_session: UserSession | None,
    *,
    mfa_verified: bool,
) -> tuple[User, IssuedSession, Outbox]:
    outbox = Outbox()
    if _is_new_device(db, user, client):
        outbox.add(
            tpl.new_sign_in_email(
                user.email,
                user.full_name,
                utcnow(),
                client.ip,
                describe_user_agent(client.user_agent),
                f"{get_settings().web_base_url}/account/security",
            ),
            user.id,
        )
    # Session fixation defence: never reuse a pre-existing session on sign-in.
    if replaced_session is not None:
        revoke_session(db, replaced_session, "replaced")
    issued = issue_session(db, user, client)
    if mfa_verified:
        issued.session.mfa_verified_at = utcnow()
    from app.services.tenant_service import choose_initial_tenant  # local: avoids import cycle

    choose_initial_tenant(db, issued.session)
    user.last_login_at = utcnow()
    record_event(
        db,
        "login",
        "success",
        user_id=user.id,
        client=client,
        details={
            "session_id": str(issued.session.id),
            "new_device": bool(outbox.items),
            "mfa": mfa_verified,
        },
    )
    db.commit()
    return user, issued, outbox


def logout(db: Session, session: UserSession, client: ClientInfo) -> None:
    revoke_session(db, session, "logout")
    record_event(
        db,
        "logout",
        "success",
        user_id=session.user_id,
        client=client,
        details={"session_id": str(session.id)},
    )
    db.commit()


# ---------------------------------------------------------------------------
# Password recovery & change
# ---------------------------------------------------------------------------


def request_password_reset(
    db: Session, limiter: RateLimiter, *, email: str, client: ClientInfo
) -> Outbox:
    email = normalize_email(email)
    limiter.hit("password_reset_request_ip", client.ip)
    limiter.hit("password_reset_request_account", email)
    outbox = Outbox()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or user.status != "active":
        record_event(
            db,
            "password_reset_request",
            "failure",
            user_id=user.id if user else None,
            client=client,
            details={"reason": "ineligible", "identifier": fingerprint(email)},
        )
        db.commit()
        return outbox
    s = get_settings()
    raw = _issue_token(
        db, user.id, "password_reset", timedelta(minutes=s.password_reset_token_ttl_minutes)
    )
    outbox.add(
        tpl.password_reset_email(
            user.email,
            user.full_name,
            f"{s.web_base_url}/reset-password#token={raw}",
            s.password_reset_token_ttl_minutes,
        ),
        user.id,
    )
    record_event(db, "password_reset_request", "success", user_id=user.id, client=client)
    db.commit()
    return outbox


def complete_password_reset(
    db: Session, limiter: RateLimiter, *, token: str, new_password: str, client: ClientInfo
) -> Outbox:
    limiter.hit("token_redeem_ip", client.ip)
    try:
        record = _redeem_token(db, token, "password_reset")
    except InvalidTokenError as exc:
        db.rollback()
        record_event(
            db, "password_reset_complete", "failure", client=client, details={"reason": exc.code}
        )
        db.commit()
        raise
    user = db.get(User, record.user_id)
    if user is None or user.status != "active":
        db.rollback()
        raise InvalidTokenError("This link is invalid or has already been used.")
    try:
        _check_password(new_password, email=user.email, full_name=user.full_name)
    except WeakPasswordError:
        db.rollback()  # keep the token usable so the user can retry with a stronger password
        raise
    now = utcnow()
    user.password_hash = hash_password(new_password)
    user.password_changed_at = now
    if user.email_verified_at is None:
        user.email_verified_at = now  # the reset link proves control of the inbox
    revoked = revoke_user_sessions(db, user.id, "password_reset")
    record_event(
        db,
        "password_reset_complete",
        "success",
        user_id=user.id,
        client=client,
        details={"sessions_revoked": revoked},
    )
    db.commit()
    outbox = Outbox()
    outbox.add(tpl.password_changed_email(user.email, user.full_name, now, _links()[1]), user.id)
    return outbox


def change_password(
    db: Session,
    limiter: RateLimiter,
    *,
    user: User,
    session: UserSession,
    current_password: str,
    new_password: str,
    client: ClientInfo,
) -> tuple[IssuedSession, Outbox]:
    limiter.hit("password_change_user", str(user.id))
    if not verify_password(user.password_hash, current_password):
        record_event(
            db,
            "password_change",
            "failure",
            user_id=user.id,
            client=client,
            details={"reason": "bad_current_password"},
        )
        db.commit()
        raise ForbiddenError("Your current password is incorrect.", code="invalid_current_password")
    if verify_password(user.password_hash, new_password):
        raise WeakPasswordError(
            "Choose a password you are not currently using.",
            details={"problems": ["New password must be different."]},
        )
    _check_password(new_password, email=user.email, full_name=user.full_name)
    now = utcnow()
    user.password_hash = hash_password(new_password)
    user.password_changed_at = now
    # Other devices are signed out; this device gets a fresh session (rotation).
    revoked = revoke_user_sessions(db, user.id, "password_change", keep_session_id=session.id)
    revoke_session(db, session, "rotated")
    issued = issue_session(db, user, client)
    record_event(
        db,
        "password_change",
        "success",
        user_id=user.id,
        client=client,
        details={"sessions_revoked": revoked},
    )
    db.commit()
    outbox = Outbox()
    outbox.add(tpl.password_changed_email(user.email, user.full_name, now, _links()[1]), user.id)
    return issued, outbox
