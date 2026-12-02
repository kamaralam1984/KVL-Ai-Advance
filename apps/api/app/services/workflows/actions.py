# ruff: noqa: E501
"""Action adapters (spec §9). Actions run with the authority of the person who published
the workflow version, re-checked every time (left the workspace or lost the permission
→ the step fails with a clear reason). Module rules are never bypassed: CRM, dialer,
campaign and intelligence actions go through those modules' own services.

Results: a dict (stored redacted) or ActionError(retryable, ambiguous). An ambiguous
external result (e.g. a timeout after the request was sent) is never retried blindly:
the execution goes to "needs attention" for an operator.
"""

from __future__ import annotations

import contextvars
import hashlib
import hmac
import html
import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final, cast

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.tenancy import TenantContext, tenant_role_permissions
from app.db.models import Tenant, TenantMembership, TenantRole, User
from app.db.models_crm import LEAD_STATUSES, Lead, LeadTag, LeadTagAssignment
from app.db.models_dialer import CallFollowUp
from app.db.models_telephony import TelephonyCall
from app.db.models_workflows import UserNotification, WorkflowEndpoint
from app.services.workflows import ssrf
from app.services.workflows.catalog import ACTIONS
from app.services.workflows.conditions import _MISSING, lookup

# Depth of workflow-caused events (loop protection, see events.emit / engine).
DEPTH: contextvars.ContextVar[int] = contextvars.ContextVar("workflow_depth", default=0)
_TEST_TRANSPORT: dict[str, httpx.BaseTransport | None] = {"http": None}
MAX_RECIPIENTS: Final = 50
_TPL: Final = re.compile(r"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}")


class ActionError(Exception):
    def __init__(
        self, code: str, message: str, *, retryable: bool = False, ambiguous: bool = False
    ) -> None:
        super().__init__(message)
        self.code, self.message, self.retryable, self.ambiguous = (
            code,
            message,
            retryable,
            ambiguous,
        )


def render(tpl: str, ctx: dict[str, Any], limit: int = 1000) -> str:
    """{{record.status}} placeholders from the execution context only (no code)."""

    def rep(m: re.Match[str]) -> str:
        v = lookup(ctx, m.group(1))
        if v is _MISSING or v is None:
            return ""
        return ", ".join(map(str, v)) if isinstance(v, list) else str(v)[:200]

    return _TPL.sub(rep, tpl or "")[:limit]


def acting_context(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None) -> TenantContext:
    from app.core.auth import Principal

    if user_id is None:
        raise ActionError("no_actor", "This workflow version has no publisher to act for.")
    row = db.execute(select(TenantMembership, TenantRole, Tenant, User).join(TenantRole, TenantRole.id == TenantMembership.role_id)
                     .join(Tenant, Tenant.id == TenantMembership.tenant_id).join(User, User.id == TenantMembership.user_id)
                     .where(TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == user_id, TenantMembership.status == "active")).first()  # fmt: skip
    if row is None:
        raise ActionError(
            "actor_inactive",
            "The person who published this workflow is no longer an active member. Re-publish it.",
        )
    m, role, tenant, user = row
    principal = Principal(user=user, session=cast(Any, None), db=db)
    return TenantContext(
        tenant=tenant,
        membership=m,
        role=role,
        permissions=tenant_role_permissions(db, role.id),
        principal=principal,
    )


def _lead(ctx: TenantContext, data: dict[str, Any]) -> Lead:
    lid = data.get("lead_id")
    lead = (
        ctx.db.scalar(
            select(Lead).where(Lead.tenant_id == ctx.tenant_id, Lead.id == uuid.UUID(str(lid)))
        )
        if lid
        else None
    )
    if lead is None or lead.archived_at is not None:
        raise ActionError("lead_not_found", "The lead no longer exists or is archived.")
    return lead


def _call(ctx: TenantContext, data: dict[str, Any]) -> TelephonyCall:
    cid = data.get("call_id")
    call = (
        ctx.db.scalar(
            select(TelephonyCall).where(
                TelephonyCall.tenant_id == ctx.tenant_id, TelephonyCall.id == uuid.UUID(str(cid))
            )
        )
        if cid
        else None
    )
    if call is None:
        raise ActionError("call_not_found", "The call no longer exists.")
    return call


def _recipients(ctx: TenantContext, spec: dict[str, Any], data: dict[str, Any]) -> list[User]:
    q = (
        select(User)
        .join(TenantMembership, TenantMembership.user_id == User.id)
        .where(TenantMembership.tenant_id == ctx.tenant_id, TenantMembership.status == "active")
    )
    if spec.get("type") == "user":
        users = list(ctx.db.scalars(q.where(User.id == uuid.UUID(str(spec.get("user_id"))))))
    elif spec.get("type") == "lead_owner":
        owner = data.get("assigned_user_id")
        users = list(ctx.db.scalars(q.where(User.id == uuid.UUID(str(owner))))) if owner else []
    else:
        perm = str(spec.get("permission") or "")
        users = []
        for u, rid in ctx.db.execute(q.add_columns(TenantMembership.role_id).limit(500)).all():
            if perm in tenant_role_permissions(ctx.db, rid):
                users.append(u)
    if not users:
        raise ActionError("no_recipient", "Nobody matched the recipient rule.")
    return users[:MAX_RECIPIENTS]


def run(db: Session, tenant_id: uuid.UUID, publisher: uuid.UUID | None, node: dict[str, Any], ctx_data: dict[str, Any], *,
        step_key: str, dry_run: bool) -> dict[str, Any]:  # fmt: skip
    key = str(node.get("action"))
    meta = ACTIONS.get(key)
    if meta is None:
        raise ActionError("unknown_action", "This action is not in the catalog.")
    cfg = node.get("config") or {}
    data = ctx_data.get("record") or {}
    if meta.get("needs") and not data.get(meta["needs"]):
        raise ActionError(
            "missing_context", f"The trigger did not provide a {meta['needs'].replace('_', ' ')}."
        )
    if dry_run:  # test mode: describe, never act
        return {
            "dry_run": True,
            "would": meta["label"],
            "config": {k: render(v, ctx_data) if isinstance(v, str) else v for k, v in cfg.items()},
        }
    ctx = acting_context(db, tenant_id, publisher)
    if meta.get("permission") and meta["permission"] not in ctx.permissions:
        raise ActionError(
            "actor_forbidden", f"The publisher no longer has permission “{meta['permission']}”."
        )
    token = DEPTH.set(int(ctx_data.get("depth") or 0) + 1)
    try:
        return _dispatch(ctx, key, cfg, data, ctx_data, step_key)
    except AppError as exc:
        raise ActionError(exc.code or "action_failed", exc.message) from None
    finally:
        DEPTH.reset(token)


def _dispatch(
    ctx: TenantContext,
    key: str,
    cfg: dict[str, Any],
    data: dict[str, Any],
    ctx_data: dict[str, Any],
    step_key: str,
) -> dict[str, Any]:
    from app.services.crm import leads as crm

    db = ctx.db
    if key in ("crm.add_tag", "crm.remove_tag"):
        lead = _lead(ctx, data)
        tag = db.scalar(
            select(LeadTag).where(
                LeadTag.tenant_id == ctx.tenant_id,
                func.lower(LeadTag.name) == str(cfg["tag"]).strip().lower(),
            )
        )
        if tag is None:
            raise ActionError(
                "tag_not_found",
                f"There is no tag named “{cfg['tag']}”. Create it in the CRM first.",
            )
        current = set(
            db.scalars(
                select(LeadTagAssignment.tag_id).where(
                    LeadTagAssignment.tenant_id == ctx.tenant_id,
                    LeadTagAssignment.lead_id == lead.id,
                )
            )
        )
        wanted = current | {tag.id} if key == "crm.add_tag" else current - {tag.id}
        if wanted == current:
            return {"changed": False, "tag": tag.name}
        crm.set_tags(ctx, lead, list(wanted))
        db.commit()
        return {"changed": True, "tag": tag.name}
    if key == "crm.set_status":
        if cfg["status"] not in LEAD_STATUSES:
            raise ActionError("invalid_status", "Unknown lead status.")
        lead = _lead(ctx, data)
        if lead.status == cfg["status"]:
            return {"changed": False}
        crm.update_lead(ctx, lead.id, {"status": cfg["status"]}, allow_duplicate=True)
        return {"changed": True, "status": cfg["status"]}
    if key == "crm.assign":
        lead = _lead(ctx, data)
        uid = uuid.UUID(str(cfg["user_id"]))
        if lead.assigned_user_id == uid:
            return {"changed": False}
        crm.update_lead(ctx, lead.id, {"assigned_user_id": uid}, allow_duplicate=True)
        return {"changed": True}
    if key == "crm.add_note":
        lead = _lead(ctx, data)
        note = crm.add_note(ctx, lead.id, render(cfg["text"], ctx_data, 2000) or "(empty)")
        return {"note_id": str(note.id)}
    if key == "crm.set_next_action":
        lead = _lead(ctx, data)
        lead.next_action_at = datetime.now(UTC) + timedelta(hours=float(cfg["in_hours"]))
        lead.next_action_note = (render(cfg.get("note", ""), ctx_data, 200) or "Follow up")[:200]
        crm.record_activity(
            db,
            ctx.tenant_id,
            lead,
            "lead.updated",
            ctx.user_id,
            {"fields": ["next_action_at"], "via": "workflow"},
        )
        db.commit()
        return {"next_action_at": lead.next_action_at.isoformat()}
    if key == "callcenter.create_follow_up":
        call = _call(ctx, data)
        assignee = (
            call.initiated_by_user_id
            if cfg.get("assignee", "agent") == "agent"
            else uuid.UUID(str(cfg["assignee"]))
        )
        fu = CallFollowUp(tenant_id=ctx.tenant_id, call_id=call.id, lead_id=call.contact_id, created_by=ctx.user_id,
                          follow_up_at=datetime.now(UTC) + timedelta(hours=float(cfg["in_hours"])), timezone="UTC",
                          note=render(cfg.get("note", ""), ctx_data, 500) or None, status="pending", assigned_user_id=assignee)  # fmt: skip
        db.add(fu)
        db.commit()
        return {"follow_up_id": str(fu.id)}
    if key == "intelligence.request_analysis":
        from app.services.intelligence import pipeline

        call = _call(ctx, data)
        why = pipeline.ineligible(call)
        if why:
            raise ActionError("not_eligible", why)
        job, created = pipeline.enqueue(
            db, call, job_type="reprocess", key=f"wf:{step_key}"[:100], requested_by=ctx.user_id
        )
        db.commit()
        return {"job_id": str(job.id), "created": created}
    if key in ("notify.in_app", "notify.email"):
        users = _recipients(ctx, cfg.get("recipient") or {}, data)
        title, body = (
            render(cfg["title"], ctx_data, 200),
            render(cfg.get("body", ""), ctx_data, 1000),
        )
        link = (
            f"/crm/leads/{data['lead_id']}"
            if data.get("lead_id")
            else f"/intelligence/calls/{data['call_id']}"
            if data.get("call_id")
            else None
        )
        if key == "notify.in_app":
            for u in users:
                db.add(
                    UserNotification(
                        tenant_id=ctx.tenant_id,
                        user_id=u.id,
                        title=title,
                        body=body or None,
                        link=link,
                        source="workflow",
                    )
                )
            db.commit()
            return {"notified": len(users)}
        from app.services.email import OutgoingEmail, send_email

        sent = sum(1 for u in users if send_email(OutgoingEmail(to=u.email, subject=f"[KVL] {title}", text=f"{body}\n\n(Automated by a workflow.)",
                                                               html=f"<p>{html.escape(body)}</p><p><small>Automated by a workflow.</small></p>",
                                                               template="workflow_notification"), str(u.id)))  # fmt: skip
        if not sent:
            raise ActionError("email_failed", "The email could not be sent.", retryable=True)
        return {"emailed": sent}
    if key == "http.post":
        return _post(ctx, cfg, ctx_data, step_key)
    if key == "campaign.pause":
        from app.services.execution import service as execution

        try:
            run_ = execution.control(
                ctx,
                uuid.UUID(str(cfg["campaign_id"])),
                "pause",
                reason="Paused by a workflow",
                active_calls="let_finish",
            )
        except AppError as exc:
            if exc.code == "execution_not_live":
                return {"changed": False, "reason": exc.message}
            raise
        return {"changed": True, "run_status": run_.status}
    raise ActionError("unknown_action", "This action is not implemented.")


def _post(
    ctx: TenantContext, cfg: dict[str, Any], ctx_data: dict[str, Any], step_key: str
) -> dict[str, Any]:
    from app.services.telephony import secrets as vault

    ep = ctx.db.scalar(
        select(WorkflowEndpoint).where(
            WorkflowEndpoint.tenant_id == ctx.tenant_id,
            WorkflowEndpoint.id == uuid.UUID(str(cfg["endpoint_id"])),
        )
    )
    if ep is None or not ep.enabled:
        raise ActionError("endpoint_unavailable", "The endpoint was removed or disabled.")
    err = ssrf.check(ep.url)
    if err:
        raise ActionError("endpoint_blocked", err)
    fields = [
        f
        for f in (cfg.get("fields") or [])
        if isinstance(f, str) and f.startswith(("record.", "event."))
    ][:30]
    body = json.dumps({"event": ctx_data.get("event"), "data": {f: (None if (v := lookup(ctx_data, f)) is _MISSING else v) for f in fields},
                       "idempotency_key": step_key}, default=str, separators=(",", ":")).encode()  # fmt: skip
    ts = str(int(time.time()))
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": step_key,
        "X-KVL-Timestamp": ts,
        "User-Agent": "kvl-ai-call-workflows",
    }
    if ep.secret_reference:
        secret = vault.load_secret(ctx.db, ctx.tenant_id, ep.secret_reference)["secret"]
        headers["X-KVL-Signature"] = (
            "sha256="
            + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
        )
    try:
        with httpx.Client(
            timeout=10.0, follow_redirects=False, transport=_TEST_TRANSPORT["http"]
        ) as c:
            res = c.post(ep.url, content=body, headers=headers)
    except httpx.ConnectError:
        raise ActionError(
            "endpoint_unreachable", "The endpoint could not be reached.", retryable=True
        ) from None
    except httpx.TimeoutException:
        # The request may have arrived: never re-sent automatically.
        raise ActionError(
            "endpoint_timeout",
            "The endpoint did not answer in time; it may have received the request.",
            ambiguous=True,
        ) from None
    if res.status_code < 300:
        return {"status_code": res.status_code}
    retry = res.status_code in (408, 429) or res.status_code >= 500
    raise ActionError(
        "endpoint_error", f"The endpoint answered HTTP {res.status_code}.", retryable=retry
    )
