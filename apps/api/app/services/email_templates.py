"""Security email templates. Plain, professional, no secrets beyond the one-time link.

Links put the token in the URL fragment (`#token=...`): fragments are never sent
to servers, so tokens stay out of web/proxy access logs and Referer headers.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from app.services.email import OutgoingEmail

_PRODUCT = "KVL AI CALL"
_FOOTER = (
    f"This is an automated security message from {_PRODUCT}. "
    "We will never ask for your password by email."
)


def _wrap_html(heading: str, paragraphs: list[str], link: tuple[str, str] | None = None) -> str:
    body = "".join(f"<p style='margin:0 0 14px'>{p}</p>" for p in paragraphs)
    button = ""
    if link:
        label, url = link
        button = (
            f"<p style='margin:20px 0'><a href='{escape(url, quote=True)}' "
            "style='background:#1d4ed8;color:#ffffff;padding:10px 18px;border-radius:6px;"
            f"text-decoration:none;font-weight:600'>{escape(label)}</a></p>"
            f"<p style='margin:0 0 14px;font-size:12px;color:#475569'>Or paste this link into "
            f"your browser:<br>{escape(url)}</p>"
        )
    return (
        "<!doctype html><html><body style='font-family:Arial,sans-serif;color:#0f172a;"
        "background:#f1f5f9;padding:24px'><div style='max-width:560px;margin:auto;"
        "background:#ffffff;border:1px solid #cbd5e1;border-radius:8px;padding:28px'>"
        f"<p style='margin:0 0 6px;font-size:12px;letter-spacing:.08em;color:#1d4ed8'>"
        f"{_PRODUCT}</p><h1 style='font-size:20px;margin:0 0 16px'>{escape(heading)}</h1>"
        f"{body}{button}<hr style='border:none;border-top:1px solid #e2e8f0;margin:20px 0'>"
        f"<p style='font-size:12px;color:#64748b;margin:0'>{escape(_FOOTER)}</p>"
        "</div></body></html>"
    )


def _greeting(name: str) -> str:
    return f"Hello {name},"


def verification_email(to: str, name: str, url: str, ttl_hours: int) -> OutgoingEmail:
    text = (
        f"{_greeting(name)}\n\nConfirm your email address to activate your {_PRODUCT} account:\n"
        f"{url}\n\nThis link expires in {ttl_hours} hour(s) and can be used once.\n"
        "If you did not create an account, you can ignore this email.\n\n" + _FOOTER
    )
    html = _wrap_html(
        "Confirm your email address",
        [
            escape(_greeting(name)),
            f"Confirm your email address to activate your {_PRODUCT} account.",
            f"This link expires in {ttl_hours} hour(s) and can be used once. If you did not "
            "create an account, you can ignore this email.",
        ],
        ("Confirm email", url),
    )
    return OutgoingEmail(to, f"Confirm your {_PRODUCT} email", text, html, "email_verification")


def account_exists_email(to: str, name: str, login_url: str, reset_url: str) -> OutgoingEmail:
    text = (
        f"{_greeting(name)}\n\nSomeone tried to create a {_PRODUCT} account with this email "
        f"address, but an account already exists.\n\nSign in: {login_url}\n"
        f"Forgot your password? {reset_url}\n\nIf this wasn't you, no action is needed.\n\n"
        + _FOOTER
    )
    html = _wrap_html(
        "You already have an account",
        [
            escape(_greeting(name)),
            f"Someone tried to create a {_PRODUCT} account with this email address, but an "
            "account already exists. If this wasn't you, no action is needed.",
            f"Forgot your password? <a href='{escape(reset_url, quote=True)}'>Reset it</a>.",
        ],
        ("Sign in", login_url),
    )
    return OutgoingEmail(to, f"Your {_PRODUCT} account", text, html, "account_exists")


def password_reset_email(to: str, name: str, url: str, ttl_minutes: int) -> OutgoingEmail:
    text = (
        f"{_greeting(name)}\n\nWe received a request to reset your {_PRODUCT} password:\n{url}\n\n"
        f"This link expires in {ttl_minutes} minutes and can be used once. Resetting your "
        "password signs you out of all devices.\nIf you did not request this, ignore this email; "
        "your password will not change.\n\n" + _FOOTER
    )
    html = _wrap_html(
        "Reset your password",
        [
            escape(_greeting(name)),
            f"We received a request to reset your {_PRODUCT} password.",
            f"This link expires in {ttl_minutes} minutes and can be used once. Resetting your "
            "password signs you out of all devices. If you did not request this, ignore this "
            "email; your password will not change.",
        ],
        ("Choose a new password", url),
    )
    return OutgoingEmail(to, f"Reset your {_PRODUCT} password", text, html, "password_reset")


def password_changed_email(to: str, name: str, when: datetime, reset_url: str) -> OutgoingEmail:
    stamp = when.strftime("%Y-%m-%d %H:%M UTC")
    text = (
        f"{_greeting(name)}\n\nYour {_PRODUCT} password was changed on {stamp}. Other sessions "
        f"were signed out.\n\nIf you did not do this, reset your password now: {reset_url}\n\n"
        + _FOOTER
    )
    html = _wrap_html(
        "Your password was changed",
        [
            escape(_greeting(name)),
            f"Your {_PRODUCT} password was changed on {escape(stamp)}. Other sessions were "
            "signed out.",
            "If you did not do this, reset your password immediately.",
        ],
        ("Reset password", reset_url),
    )
    return OutgoingEmail(
        to, f"Your {_PRODUCT} password was changed", text, html, "password_changed"
    )


def new_sign_in_email(
    to: str, name: str, when: datetime, ip: str | None, device: str, sessions_url: str
) -> OutgoingEmail:
    stamp = when.strftime("%Y-%m-%d %H:%M UTC")
    where = ip or "unknown address"
    text = (
        f"{_greeting(name)}\n\nNew sign-in to your {_PRODUCT} account:\n"
        f"Time: {stamp}\nDevice: {device}\nIP address: {where}\n\n"
        f"If this wasn't you, change your password and sign out other sessions: {sessions_url}\n\n"
        + _FOOTER
    )
    html = _wrap_html(
        "New sign-in to your account",
        [
            escape(_greeting(name)),
            f"Time: {escape(stamp)}<br>Device: {escape(device)}<br>IP address: {escape(where)}",
            "If this wasn't you, change your password and sign out other sessions.",
        ],
        ("Review sessions", sessions_url),
    )
    return OutgoingEmail(to, f"New sign-in to {_PRODUCT}", text, html, "new_sign_in")


def invitation_email(
    to: str, inviter: str, workspace: str, role: str, url: str, ttl_days: int
) -> OutgoingEmail:
    text = (
        f"Hello,\n\n{inviter} invited you to join the {workspace} workspace on {_PRODUCT} "
        f"as {role}.\n\nAccept the invitation: {url}\n\nSign in (or create an account) with "
        f"this email address ({to}) to accept. The link expires in {ttl_days} day(s).\n"
        "If you weren't expecting this, you can ignore this email.\n\n" + _FOOTER
    )
    html = _wrap_html(
        f"Join {workspace} on {_PRODUCT}",
        [
            f"{escape(inviter)} invited you to join the <strong>{escape(workspace)}</strong> "
            f"workspace as <strong>{escape(role)}</strong>.",
            f"Sign in (or create an account) with this email address ({escape(to)}) to accept. "
            f"The link expires in {ttl_days} day(s). "
            "If you weren't expecting this, ignore this email.",
        ],
        ("Accept invitation", url),
    )
    return OutgoingEmail(
        to, f"You're invited to {workspace} on {_PRODUCT}", text, html, "tenant_invitation"
    )
