# ruff: noqa: E501
"""Platform security & operations (Phase 20, ADR-2001).

Every health check reports what was actually measured, when, and one of
passed / failed / needs_review / not_tested — never a green light without evidence.
Platform staff only (platform permissions + MFA-verified session); no workspace content.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.client_info import ClientInfo
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.models import Role, SecurityEvent, User, UserRole, UserSession
from app.db.models_ops import (
    BackupRun,
    DeploymentRecord,
    Incident,
    LaunchChecklistItem,
    OpsHeartbeat,
    ReleaseApproval,
    RestoreTest,
    SecurityFinding,
    UserMfa,
)
from app.services.security_events import record_event

WORKER_STALE = timedelta(minutes=5)
APPROVER_ROLES = ("engineering", "security", "product", "operations", "privacy", "executive")


def now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _audit(
    db: Session, actor: uuid.UUID, client: ClientInfo | None, action: str, **details: Any
) -> None:
    record_event(
        db,
        "platform_security_action",
        "success",
        actor_user_id=actor,
        client=client,
        details={"action": action, **details},
    )


def heartbeat(db: Session, component: str, **details: Any) -> None:
    db.execute(
        text("""INSERT INTO ops_heartbeats (component, last_seen_at, details) VALUES (:c, now(), CAST(:d AS jsonb))
                ON CONFLICT (component) DO UPDATE SET last_seen_at = now(), details = EXCLUDED.details"""),
        {"c": component, "d": __import__("json").dumps(details)},
    )


# ------------------------------------------------------------------ health


def _check(key: str, label: str, status: str, detail: str, owner: str) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "status": status,
        "detail": detail,
        "owner": owner,
        "checked_at": now().isoformat(),
    }


def mfa_coverage(db: Session) -> dict[str, int]:
    staff = db.scalars(
        select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).distinct()
    ).all()
    enabled = (
        db.scalar(
            select(func.count())
            .select_from(UserMfa)
            .where(UserMfa.user_id.in_(staff), UserMfa.enabled_at.is_not(None))
        )
        or 0
        if staff
        else 0
    )
    return {"platform_users": len(staff), "with_mfa": int(enabled)}


def health(db: Session) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    t0 = time.perf_counter()
    db.execute(text("SELECT 1"))
    db_ms = round((time.perf_counter() - t0) * 1000, 1)
    head = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    checks.append(
        _check(
            "database",
            "Database",
            "passed" if db_ms < 500 else "needs_review",
            f"Responded in {db_ms} ms · schema {head}",
            "Operations owner",
        )
    )
    m: dict[str, int] = db.execute(text("SELECT kvl_ops_metrics()")).scalar() or {}
    hb = {h.component: h for h in db.scalars(select(OpsHeartbeat))}
    w = hb.get("worker")
    if w is None:
        checks.append(
            _check(
                "worker",
                "Background worker",
                "not_tested",
                "No heartbeat recorded yet.",
                "Operations owner",
            )
        )
    else:
        age = now() - w.last_seen_at
        checks.append(_check("worker", "Background worker", "passed" if age < WORKER_STALE else "failed",
                             f"Last tick {int(age.total_seconds())} s ago", "Operations owner"))  # fmt: skip
    last_backup = db.scalar(
        select(BackupRun)
        .where(BackupRun.status == "succeeded")
        .order_by(BackupRun.finished_at.desc())
        .limit(1)
    )
    max_age = timedelta(hours=get_settings().backup_max_age_hours)
    if last_backup is None:
        checks.append(
            _check(
                "backup",
                "Database backup",
                "not_tested",
                "No successful backup recorded. Run scripts/ops/backup.sh.",
                "Operations owner",
            )
        )
    else:
        age = now() - (last_backup.finished_at or last_backup.started_at)
        enc = "encrypted" if last_backup.encrypted else "NOT encrypted"
        checks.append(_check("backup", "Database backup", "passed" if age < max_age and last_backup.encrypted else "needs_review",
                             f"Last success {int(age.total_seconds() // 3600)} h ago · {enc} · sha256 {(last_backup.sha256 or '')[:12]}…", "Operations owner"))  # fmt: skip
    last_restore = db.scalar(select(RestoreTest).order_by(RestoreTest.finished_at.desc()).limit(1))
    checks.append(_check("restore", "Restore test", "not_tested" if last_restore is None else last_restore.status,
                         "No restore test recorded. Run scripts/ops/restore-test.sh." if last_restore is None else
                         f"{last_restore.finished_at:%Y-%m-%d %H:%M} UTC · took {last_restore.duration_s} s · backup age {last_restore.data_loss_window_s or 0} s",
                         "Operations owner"))  # fmt: skip
    cov = mfa_coverage(db)
    checks.append(_check("mfa", "Platform staff MFA", "passed" if cov["platform_users"] and cov["with_mfa"] == cov["platform_users"] else "failed" if cov["platform_users"] else "not_tested",
                         f"{cov['with_mfa']} of {cov['platform_users']} platform users have two-step sign-in · enforcement {'on' if get_settings().mfa_required_for_platform else 'OFF (development)'}",
                         "Security owner"))  # fmt: skip
    open_crit = (
        db.scalar(
            select(func.count())
            .select_from(SecurityFinding)
            .where(
                SecurityFinding.status.in_(("open", "in_progress")),
                SecurityFinding.severity == "critical",
            )
        )
        or 0
    )
    open_high = (
        db.scalar(
            select(func.count())
            .select_from(SecurityFinding)
            .where(
                SecurityFinding.status.in_(("open", "in_progress")),
                SecurityFinding.severity == "high",
            )
        )
        or 0
    )
    checks.append(_check("findings", "Security findings", "failed" if open_crit else "needs_review" if open_high else "passed",
                         f"{open_crit} critical and {open_high} high open", "Security owner"))  # fmt: skip
    queue_issues = (
        int(m.get("workflow_dead_letter", 0))
        + int(m.get("billing_events_failed", 0))
        + int(m.get("calls_unknown_stuck", 0))
    )
    checks.append(_check("queues", "Queues & dead letters", "passed" if queue_issues == 0 else "needs_review",
                         f"{m.get('workflow_dead_letter', 0)} workflow runs need attention · {m.get('billing_events_failed', 0)} payment events failed · "
                         f"{m.get('calls_unknown_stuck', 0)} calls stuck in unknown state", "Operations owner"))  # fmt: skip
    checks.append(_check("deletion", "Privacy deletion jobs", "passed" if not m.get("deletion_failures_7d") else "failed",
                         f"{m.get('deletion_failures_7d', 0)} failed purges in 7 days · {m.get('data_requests_pending', 0)} requests awaiting approval", "Privacy owner"))  # fmt: skip
    since = now() - timedelta(hours=24)
    sec = dict(db.execute(select(SecurityEvent.event_type, func.count()).where(SecurityEvent.created_at >= since, SecurityEvent.outcome == "failure")
                          .group_by(SecurityEvent.event_type)).all())  # fmt: skip
    fails = int(sec.get("login", 0)) + int(sec.get("mfa_verify", 0))
    checks.append(_check("auth", "Sign-in failures (24 h)", "passed" if fails < 50 else "needs_review",
                         f"{sec.get('login', 0)} password failures · {sec.get('mfa_verify', 0)} code failures", "Security owner"))  # fmt: skip
    order = {"failed": 3, "needs_review": 2, "not_tested": 1, "passed": 0}
    worst = max((order[c["status"]] for c in checks), default=0)
    return {"overall": {3: "failed", 2: "needs_review", 1: "not_tested", 0: "passed"}[worst], "checks": checks, "metrics": m,
            "mfa": cov, "checked_at": now().isoformat()}  # fmt: skip


# ------------------------------------------------------------------ findings


def _finding_out(f: SecurityFinding) -> dict[str, Any]:
    return {"id": str(f.id), "key": f.key, "title": f.title, "area": f.area, "severity": f.severity, "status": f.status, "description": f.description,
            "mitigation": f.mitigation, "evidence": f.evidence, "owner": f.owner, "due_date": _iso(f.due_date),
            "acceptance_reason": f.acceptance_reason, "acceptance_expires_at": _iso(f.acceptance_expires_at), "updated_at": _iso(f.updated_at)}  # fmt: skip


def findings(db: Session) -> list[dict[str, Any]]:
    sev = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    rows = list(db.scalars(select(SecurityFinding)))
    rows.sort(key=lambda f: (f.status not in ("open", "in_progress"), sev[f.severity], f.title))
    return [_finding_out(f) for f in rows]


def create_finding(
    db: Session, actor: uuid.UUID, client: ClientInfo | None, data: dict[str, Any]
) -> dict[str, Any]:
    f = SecurityFinding(title=data["title"], area=data["area"], severity=data["severity"], status="open", description=data["description"],
                        mitigation=data.get("mitigation"), owner=data.get("owner"), due_date=data.get("due_date"), updated_by=actor)  # fmt: skip
    db.add(f)
    db.flush()
    _audit(db, actor, client, "finding_created", finding=str(f.id), severity=f.severity)
    db.commit()
    return _finding_out(f)


def update_finding(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    finding_id: uuid.UUID,
    data: dict[str, Any],
) -> dict[str, Any]:
    f = db.get(SecurityFinding, finding_id)
    if f is None:
        raise NotFoundError("Finding not found.", code="finding_not_found")
    status = data.get("status", f.status)
    if status == "risk_accepted":
        if not data.get("acceptance_reason") or not data.get("acceptance_expires_at"):
            raise AppError(
                "Risk acceptance needs a reason and an expiry date.", code="acceptance_incomplete"
            )
        if f.severity == "critical" and len(str(data.get("compensating_controls") or "")) < 10:
            raise AppError(
                "A critical risk can only be accepted with documented compensating controls.",
                code="compensating_controls_required",
            )
        f.accepted_by, f.acceptance_reason, f.acceptance_expires_at = (
            actor,
            str(data["acceptance_reason"])[:500],
            data["acceptance_expires_at"],
        )
        if data.get("compensating_controls"):
            f.mitigation = f"{f.mitigation or ''}\nCompensating controls: {data['compensating_controls']}".strip()
    if status == "fixed" and not (data.get("evidence") or f.evidence):
        raise AppError(
            "Marking a finding fixed needs evidence (test, commit or report).",
            code="evidence_required",
        )
    before = f.status
    f.status = status
    for k in ("evidence", "mitigation", "owner", "due_date"):
        if k in data and data[k] is not None:
            setattr(f, k, data[k])
    f.updated_by = actor
    _audit(
        db,
        actor,
        client,
        "finding_updated",
        finding=str(f.id),
        status_from=before,
        status_to=status,
    )
    db.commit()
    return _finding_out(f)


# ------------------------------------------------------------------ incidents


def _incident_out(i: Incident) -> dict[str, Any]:
    return {"id": str(i.id), "title": i.title, "severity": i.severity, "status": i.status, "category": i.category, "commander": i.commander,
            "detected_at": _iso(i.detected_at), "resolved_at": _iso(i.resolved_at), "summary": i.summary, "timeline": i.timeline, "postmortem": i.postmortem}  # fmt: skip


def incidents(db: Session) -> list[dict[str, Any]]:
    return [
        _incident_out(i)
        for i in db.scalars(select(Incident).order_by(Incident.detected_at.desc()).limit(100))
    ]


def create_incident(
    db: Session, actor: uuid.UUID, client: ClientInfo | None, data: dict[str, Any]
) -> dict[str, Any]:
    i = Incident(title=data["title"], severity=data["severity"], category=data["category"], commander=data.get("commander"),
                 detected_at=data.get("detected_at") or now(), summary=data["summary"], created_by=actor,
                 timeline=[{"at": now().isoformat(), "note": "Incident opened", "by": str(actor)}])  # fmt: skip
    db.add(i)
    db.flush()
    _audit(db, actor, client, "incident_opened", incident=str(i.id), severity=i.severity)
    db.commit()
    return _incident_out(i)


def update_incident(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    incident_id: uuid.UUID,
    data: dict[str, Any],
) -> dict[str, Any]:
    i = db.get(Incident, incident_id)
    if i is None:
        raise NotFoundError("Incident not found.", code="incident_not_found")
    notes = list(i.timeline)
    if data.get("note"):
        notes.append({"at": now().isoformat(), "note": str(data["note"])[:500], "by": str(actor)})
    if data.get("status") and data["status"] != i.status:
        if (
            data["status"] == "closed"
            and not (data.get("postmortem") or i.postmortem)
            and i.severity in ("sev1", "sev2")
        ):
            raise AppError(
                "Sev1/Sev2 incidents need a post-incident review before closing.",
                code="postmortem_required",
            )
        notes.append(
            {
                "at": now().isoformat(),
                "note": f"Status {i.status} → {data['status']}",
                "by": str(actor),
            }
        )
        i.status = data["status"]
        if i.status in ("resolved", "closed") and i.resolved_at is None:
            i.resolved_at = now()
    if data.get("postmortem"):
        i.postmortem = data["postmortem"]
    i.timeline = notes
    _audit(db, actor, client, "incident_updated", incident=str(i.id), status=i.status)
    db.commit()
    return _incident_out(i)


# ------------------------------------------------------------------ backups / restore / releases / checklist


def backups(db: Session) -> dict[str, Any]:
    runs = db.scalars(select(BackupRun).order_by(BackupRun.started_at.desc()).limit(30))
    tests = db.scalars(select(RestoreTest).order_by(RestoreTest.finished_at.desc()).limit(30))
    return {
        "runs": [{"id": str(b.id), "kind": b.kind, "status": b.status, "started_at": _iso(b.started_at), "finished_at": _iso(b.finished_at),
                  "size_bytes": b.size_bytes, "sha256": b.sha256, "location": b.location, "encrypted": b.encrypted, "error": b.error} for b in runs],
        "restore_tests": [{"id": str(r.id), "backup_run_id": str(r.backup_run_id) if r.backup_run_id else None, "status": r.status,
                           "finished_at": _iso(r.finished_at), "duration_s": r.duration_s, "data_loss_window_s": r.data_loss_window_s,
                           "target": r.target, "checks": r.checks, "notes": r.notes} for r in tests],
        "objectives": {"rpo": None, "rto": None, "note": "RPO/RTO are not approved yet. Restore tests record measured values as evidence."},
    }  # fmt: skip


def _deployment_out(db: Session, d: DeploymentRecord) -> dict[str, Any]:
    appr = db.scalars(
        select(ReleaseApproval)
        .where(ReleaseApproval.deployment_id == d.id)
        .order_by(ReleaseApproval.created_at)
    )
    approvals = [{"role": a.role, "decision": a.decision, "approver_user_id": str(a.approver_user_id) if a.approver_user_id else None,
                  "note": a.note, "at": _iso(a.created_at)} for a in appr]  # fmt: skip
    approved = {a["role"] for a in approvals if a["decision"] == "approved"}
    return {"id": str(d.id), "version": d.version, "commit_sha": d.commit_sha, "environment": d.environment, "artifacts": d.artifacts,
            "migration_head": d.migration_head, "status": d.status, "deployed_at": _iso(d.deployed_at), "notes": d.notes,
            "approvals": approvals, "missing_approvals": [r for r in APPROVER_ROLES if r not in approved],
            "go": all(r in approved for r in APPROVER_ROLES) and not any(a["decision"] == "rejected" for a in approvals)}  # fmt: skip


def deployments(db: Session) -> list[dict[str, Any]]:
    return [
        _deployment_out(db, d)
        for d in db.scalars(
            select(DeploymentRecord).order_by(DeploymentRecord.created_at.desc()).limit(50)
        )
    ]


def create_deployment(
    db: Session, actor: uuid.UUID, client: ClientInfo | None, data: dict[str, Any]
) -> dict[str, Any]:
    head = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    d = DeploymentRecord(version=data["version"], commit_sha=data["commit_sha"].lower(), environment=data["environment"], artifacts=data.get("artifacts") or {},
                         migration_head=head, status="planned", notes=data.get("notes"), created_by=actor)  # fmt: skip
    db.add(d)
    try:
        db.flush()
    except Exception:
        db.rollback()
        raise ConflictError(
            "This version is already recorded for that environment.", code="deployment_exists"
        ) from None
    _audit(
        db,
        actor,
        client,
        "deployment_recorded",
        version=d.version,
        environment=d.environment,
        commit=d.commit_sha[:12],
    )
    db.commit()
    return _deployment_out(db, d)


def set_deployment_status(
    db: Session, actor: uuid.UUID, client: ClientInfo | None, deployment_id: uuid.UUID, status: str
) -> dict[str, Any]:
    d = db.get(DeploymentRecord, deployment_id)
    if d is None:
        raise NotFoundError("Deployment not found.", code="deployment_not_found")
    out = _deployment_out(db, d)
    if status == "deployed" and d.environment == "production" and not out["go"]:
        raise ConflictError(f"Production go-live needs every approval first. Missing: {', '.join(out['missing_approvals']) or 'none (a rejection is recorded)'}.",
                            code="approvals_missing")  # fmt: skip
    d.status = status
    if status == "deployed":
        d.deployed_at = now()
    _audit(db, actor, client, "deployment_status", version=d.version, status=status)
    db.commit()
    return _deployment_out(db, d)


def approve(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    deployment_id: uuid.UUID,
    role: str,
    decision: str,
    note: str,
) -> dict[str, Any]:
    d = db.get(DeploymentRecord, deployment_id)
    if d is None:
        raise NotFoundError("Deployment not found.", code="deployment_not_found")
    if db.scalar(
        select(ReleaseApproval).where(
            ReleaseApproval.deployment_id == d.id, ReleaseApproval.role == role
        )
    ):
        raise ConflictError(
            f"The {role} decision is already recorded for this release.", code="approval_exists"
        )
    db.add(
        ReleaseApproval(
            deployment_id=d.id,
            role=role,
            decision=decision,
            approver_user_id=actor,
            note=note[:500],
        )
    )
    _audit(db, actor, client, "release_decision", version=d.version, role=role, decision=decision)
    db.commit()
    return _deployment_out(db, d)


def checklist(db: Session) -> list[dict[str, Any]]:
    return [{"key": c.key, "section": c.section, "label": c.label, "status": c.status, "evidence": c.evidence, "updated_at": _iso(c.updated_at)}
            for c in db.scalars(select(LaunchChecklistItem).order_by(LaunchChecklistItem.position))]  # fmt: skip


def update_checklist(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    key: str,
    status: str,
    evidence: str | None,
) -> dict[str, Any]:
    c = db.get(LaunchChecklistItem, key)
    if c is None:
        raise NotFoundError("Checklist item not found.", code="checklist_item_not_found")
    if status in ("passed", "risk_accepted") and len((evidence or "").strip()) < 10:
        raise AppError(
            "Passing or risk-accepting an item needs evidence (link, test run, report).",
            code="evidence_required",
        )
    c.status, c.evidence, c.updated_by, c.updated_at = (
        status,
        (evidence or "").strip() or None,
        actor,
        now(),
    )
    _audit(db, actor, client, "checklist_updated", item=key, status=status)
    db.commit()
    return {
        "key": c.key,
        "status": c.status,
        "evidence": c.evidence,
        "updated_at": _iso(c.updated_at),
    }


# ------------------------------------------------------------------ audit search & session revocation


def audit_search(
    db: Session,
    *,
    event_type: str | None,
    outcome: str | None,
    email: str | None,
    days: int,
    limit: int,
) -> list[dict[str, Any]]:
    stmt = (
        select(SecurityEvent, User.email)
        .outerjoin(User, User.id == SecurityEvent.user_id)
        .where(SecurityEvent.created_at >= now() - timedelta(days=days))
    )
    if event_type:
        stmt = stmt.where(SecurityEvent.event_type == event_type)
    if outcome:
        stmt = stmt.where(SecurityEvent.outcome == outcome)
    if email:
        stmt = stmt.where(User.email == email.strip().lower())
    rows = db.execute(stmt.order_by(SecurityEvent.created_at.desc()).limit(limit)).all()
    return [{"id": str(e.id), "event_type": e.event_type, "outcome": e.outcome, "user": em, "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
             "ip": e.ip_address, "request_id": e.request_id, "details": e.details, "at": e.created_at.isoformat()} for e, em in rows]  # fmt: skip


def revoke_tenant_sessions(
    db: Session, actor: uuid.UUID, client: ClientInfo | None, tenant_id: uuid.UUID, reason: str
) -> int:
    """Incident response: sign every member of one workspace out everywhere (actor excluded)."""
    members = (
        db.execute(text("SELECT user_id FROM kvl_tenant_member_ids(:t)"), {"t": tenant_id})
        .scalars()
        .all()
    )
    n = 0
    for s in db.scalars(
        select(UserSession).where(
            UserSession.user_id.in_(members),
            UserSession.user_id != actor,
            UserSession.revoked_at.is_(None),
        )
    ):
        s.revoked_at, s.revoke_reason = now(), "admin_incident"
        n += 1
    _audit(
        db,
        actor,
        client,
        "tenant_sessions_revoked",
        tenant=str(tenant_id),
        sessions=n,
        reason=reason[:200],
    )
    db.commit()
    return n
