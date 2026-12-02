# ruff: noqa: E501
"""Campaign audience: selection, import, eligibility, suppression and snapshots (13.4).

A snapshot is immutable (DB trigger). Every person is evaluated server-side:
- archived lead, missing phone, do-not-contact, consent withdrawn/denied, consent
  unknown (never treated as consent), suppression tag, duplicate phone → **excluded**;
- time zone from the phone number (libphonenumber); several or none → policy:
  `review` or `excluded` (never guessed);
- already in another live campaign's audience → excluded when the policy says so.
Imports only *match* existing CRM leads by phone (new people go through CRM import, so
consent and ownership stay in the CRM). Only the fields Phase 14 needs are copied.
"""

from __future__ import annotations

import csv
import hashlib
import io
import uuid
from typing import Any, Final

import phonenumbers
from phonenumbers import timezone as pn_tz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.tenancy import TenantContext
from app.db.models_campaigns import Campaign, CampaignAudienceRecord, CampaignAudienceSnapshot
from app.db.models_crm import Lead, LeadTagAssignment
from app.services.campaigns.schema import MAX_AUDIENCE, AudienceSource, Policy
from app.services.crm.normalize import mask_phone, normalize_phone

EXCLUDING: Final = ("archived", "no_phone", "invalid_phone", "dnc", "consent_withdrawn", "consent_unknown",
                    "suppressed_tag", "duplicate", "not_in_crm", "in_other_campaign", "timezone_unknown_excluded")  # fmt: skip
LIVE_STATUSES: Final = ("pending_approval", "approved", "scheduled", "active", "paused")
REASON_TEXT: Final = {
    "archived": "Lead is archived",
    "no_phone": "No phone number",
    "invalid_phone": "Phone number is not valid",
    "dnc": "Do-not-contact",
    "consent_withdrawn": "Consent denied or withdrawn",
    "consent_unknown": "Consent not recorded (unknown is never treated as consent)",
    "suppressed_tag": "Has a suppression tag",
    "duplicate": "Duplicate phone in this audience",
    "not_in_crm": "Not found in the CRM (import new people through CRM import first)",
    "in_other_campaign": "Already in another live campaign",
    "timezone_unknown": "Time zone could not be determined from the number (needs review)",
    "timezone_unknown_excluded": "Time zone could not be determined from the number",
}


def timezone_for(phone_e164: str | None) -> str | None:
    if not phone_e164:
        return None
    try:
        zones = pn_tz.time_zones_for_number(phonenumbers.parse(phone_e164))
    except phonenumbers.NumberParseException:
        return None
    zones = tuple(z for z in zones if z != "Etc/Unknown")
    return {"Asia/Calcutta": "Asia/Kolkata"}.get(zones[0], zones[0]) if len(zones) == 1 else None


def _region(ctx: TenantContext) -> str | None:
    from app.services.crm.normalize import default_region

    return default_region(ctx.tenant.settings)


def _leads(ctx: TenantContext, src: AudienceSource) -> list[Lead]:
    from app.services.crm.leads import LeadFilters, filtered_query

    if src.type == "crm_filter":
        f = src.filters
        stmt = filtered_query(ctx, LeadFilters(status=list(f.status), source=list(f.source), language=f.language,
                                               assigned=f.assigned, tag_ids=[uuid.UUID(x) for x in f.tag_ids]))  # fmt: skip
        if f.priority:
            stmt = stmt.where(Lead.priority == f.priority)
        rows = list(ctx.db.scalars(stmt.order_by(Lead.created_at).limit(MAX_AUDIENCE + 1)))
    elif src.type == "lead_ids":
        ids = [uuid.UUID(x) for x in dict.fromkeys(src.lead_ids)]
        found = {
            x.id: x
            for x in ctx.db.scalars(
                select(Lead).where(Lead.tenant_id == ctx.tenant_id, Lead.id.in_(ids))
            )
        }
        rows = [found[i] for i in ids if i in found]
    else:
        return []
    if len(rows) > MAX_AUDIENCE:
        raise AppError(
            f"Audiences are limited to {MAX_AUDIENCE:,} people. Narrow the filters.",
            code="audience_too_large",
        )
    return rows


def _overlap_phones(ctx: TenantContext, campaign: Campaign) -> set[str]:
    snap_ids = [c.audience_snapshot_id for c in ctx.db.scalars(select(Campaign).where(
        Campaign.tenant_id == ctx.tenant_id, Campaign.id != campaign.id, Campaign.status.in_(LIVE_STATUSES))) if c.audience_snapshot_id]  # fmt: skip
    if not snap_ids:
        return set()
    return {p for p in ctx.db.scalars(select(CampaignAudienceRecord.phone_e164).where(
        CampaignAudienceRecord.tenant_id == ctx.tenant_id, CampaignAudienceRecord.snapshot_id.in_(snap_ids),
        CampaignAudienceRecord.eligibility == "eligible")) if p}  # fmt: skip


def _suppressed(
    ctx: TenantContext, lead_ids: list[uuid.UUID], tag_ids: list[str]
) -> set[uuid.UUID]:
    if not tag_ids or not lead_ids:
        return set()
    return set(ctx.db.scalars(select(LeadTagAssignment.lead_id).where(
        LeadTagAssignment.tenant_id == ctx.tenant_id, LeadTagAssignment.lead_id.in_(lead_ids),
        LeadTagAssignment.tag_id.in_([uuid.UUID(t) for t in tag_ids]))))  # fmt: skip


def evaluate(lead: Lead | None, *, seen: set[str], suppressed: set[uuid.UUID], overlap: set[str], policy: Policy,
             phone_override: str | None = None, import_problem: str | None = None) -> tuple[str, list[str], str | None]:  # fmt: skip
    """Returns (eligibility, reasons, timezone)."""
    reasons: list[str] = []
    if import_problem:
        return "excluded", [import_problem], None
    if lead is None:
        return "excluded", ["not_in_crm"], None
    phone = phone_override or lead.phone_e164
    if lead.archived_at is not None:
        reasons.append("archived")
    if not phone:
        reasons.append("no_phone")
    if lead.do_not_contact:
        reasons.append("dnc")
    if lead.consent_status in ("denied", "withdrawn"):
        reasons.append("consent_withdrawn")
    elif lead.consent_status != "granted":
        reasons.append("consent_unknown")
    if lead.id in suppressed:
        reasons.append("suppressed_tag")
    if phone and phone in seen:
        reasons.append("duplicate")
    if phone and phone in overlap and policy.exclude_overlap:
        reasons.append("in_other_campaign")
    tz = timezone_for(phone)
    if phone and tz is None:
        reasons.append(
            "timezone_unknown"
            if policy.unknown_timezone == "review"
            else "timezone_unknown_excluded"
        )
    if phone:
        seen.add(phone)
    if any(r in EXCLUDING for r in reasons):
        return "excluded", reasons, tz
    return ("review" if reasons else "eligible"), reasons, tz


def parse_import(
    ctx: TenantContext, file_name: str, data: bytes
) -> tuple[list[tuple[int, str | None, str | None]], dict[str, Any]]:
    """Returns rows of (row_number, e164|None, problem|None) and a parse summary."""
    from app.services.crm.imports import ImportFileError, parse_file

    try:
        _, header, rows = parse_file(file_name, data)
    except ImportFileError as exc:
        raise AppError(str(exc), code="invalid_audience_file") from None
    cols = [h.strip().lower() for h in header]
    idx = next(
        (
            i
            for i, h in enumerate(cols)
            if h in ("phone", "phone_e164", "mobile", "number", "phone number")
        ),
        None,
    )
    if idx is None:
        raise AppError("The file needs a 'phone' column.", code="invalid_audience_file")
    if len(rows) > MAX_AUDIENCE:
        raise AppError(f"Imports are limited to {MAX_AUDIENCE:,} rows.", code="audience_too_large")
    region = _region(ctx)
    out: list[tuple[int, str | None, str | None]] = []
    for n, r in enumerate(rows, start=2):
        raw = r[idx] if idx < len(r) else ""
        try:
            e164 = normalize_phone(raw, region)
        except AppError:  # the CRM normaliser rejects invalid numbers
            e164 = None
        out.append(
            (n, e164, None if e164 else ("no_phone" if not raw.strip() else "invalid_phone"))
        )
    return out, {"rows": len(rows), "column": header[idx]}


def build_snapshot(ctx: TenantContext, campaign: Campaign, src: AudienceSource, policy: Policy, *,
                   imported: list[tuple[int, str | None, str | None]] | None = None, file_info: dict[str, Any] | None = None) -> CampaignAudienceSnapshot:  # fmt: skip
    overlap = _overlap_phones(ctx, campaign)
    seen: set[str] = set()
    items: list[tuple[Lead | None, str | None, str | None]] = []
    if imported is not None:
        phones = [p for _, p, _ in imported if p]
        by_phone = {x.phone_e164: x for x in ctx.db.scalars(select(Lead).where(
            Lead.tenant_id == ctx.tenant_id, Lead.phone_e164.in_(phones)).order_by(Lead.created_at))} if phones else {}  # fmt: skip
        for _, phone, problem in imported:
            lead = by_phone.get(phone) if phone else None
            items.append((lead, phone, problem or (None if lead else "not_in_crm")))
    else:
        items = [(x, None, None) for x in _leads(ctx, src)]
    suppressed = _suppressed(ctx, [x.id for x, _, _ in items if x], src.exclude_tag_ids)
    last = ctx.db.scalar(select(CampaignAudienceSnapshot.version_number).where(
        CampaignAudienceSnapshot.tenant_id == ctx.tenant_id, CampaignAudienceSnapshot.campaign_id == campaign.id)
        .order_by(CampaignAudienceSnapshot.version_number.desc()).limit(1))  # fmt: skip
    snap_id = uuid.uuid4()
    counts: dict[str, int] = {}
    reasons_count: dict[str, int] = {}
    by_tz: dict[str, int] = {}
    digest = hashlib.sha256()
    recs: list[CampaignAudienceRecord] = []
    for pos, (lead, phone, problem) in enumerate(items):
        elig, reasons, tz = evaluate(lead, seen=seen, suppressed=suppressed, overlap=overlap, policy=policy,
                                     phone_override=phone, import_problem=problem)  # fmt: skip
        counts[elig] = counts.get(elig, 0) + 1
        for r in reasons:
            reasons_count[r] = reasons_count.get(r, 0) + 1
        if elig == "eligible" and tz:
            by_tz[tz] = by_tz.get(tz, 0) + 1
        ph = phone or (lead.phone_e164 if lead else None)
        recs.append(CampaignAudienceRecord(tenant_id=ctx.tenant_id, snapshot_id=snap_id, lead_id=lead.id if lead else None,
                                           position=pos, eligibility=elig, reasons=reasons, phone_e164=ph if lead else None,
                                           first_name=(lead.first_name if lead else None), timezone=tz,
                                           consent_status=lead.consent_status if lead else None, priority=lead.priority if lead else None))  # fmt: skip
        digest.update(f"{lead.id if lead else None}|{elig}|{ph}|{','.join(reasons)}\n".encode())
    summary = {
        "total": len(items), "eligible": counts.get("eligible", 0), "excluded": counts.get("excluded", 0),
        "review": counts.get("review", 0), "duplicates": reasons_count.get("duplicate", 0),
        "invalid": reasons_count.get("invalid_phone", 0) + reasons_count.get("no_phone", 0),
        "suppressed": sum(reasons_count.get(k, 0) for k in ("dnc", "consent_withdrawn", "suppressed_tag")),
        "consent_unknown": reasons_count.get("consent_unknown", 0), "not_in_crm": reasons_count.get("not_in_crm", 0),
        "by_reason": reasons_count, "by_timezone": by_tz, "policy": policy.model_dump(),
    }  # fmt: skip
    snap = CampaignAudienceSnapshot(id=snap_id, tenant_id=ctx.tenant_id, campaign_id=campaign.id, version_number=(last or 0) + 1,
                                    source_config={**src.model_dump(), **({"file": file_info} if file_info else {})},
                                    summary=summary, snapshot_hash=digest.hexdigest(), created_by=ctx.user_id)  # fmt: skip
    ctx.db.add(snap)
    ctx.db.flush()
    ctx.db.add_all(recs)
    ctx.db.flush()
    return snap


def records(db: Session, tenant_id: uuid.UUID, snapshot_id: uuid.UUID, *, eligibility: str | None = None,
            limit: int = 100, offset: int = 0) -> list[CampaignAudienceRecord]:  # fmt: skip
    stmt = select(CampaignAudienceRecord).where(
        CampaignAudienceRecord.tenant_id == tenant_id,
        CampaignAudienceRecord.snapshot_id == snapshot_id,
    )
    if eligibility:
        stmt = stmt.where(CampaignAudienceRecord.eligibility == eligibility)
    return list(
        db.scalars(stmt.order_by(CampaignAudienceRecord.position).offset(offset).limit(limit))
    )


def _safe(v: str) -> str:
    """CSV formula-injection guard."""
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def report_csv(ctx: TenantContext, snap: CampaignAudienceSnapshot, full_numbers: bool) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "# Campaign audience snapshot",
            f"v{snap.version_number}",
            snap.created_at.isoformat(),
            "no calls have been placed",
        ]
    )
    w.writerow(
        [
            "position",
            "lead_id",
            "first_name",
            "phone",
            "timezone",
            "consent",
            "eligibility",
            "reasons",
        ]
    )
    for r in records(ctx.db, ctx.tenant_id, snap.id, limit=MAX_AUDIENCE):
        phone = (r.phone_e164 or "") if full_numbers else (mask_phone(r.phone_e164) or "")
        w.writerow([r.position + 1, str(r.lead_id or ""), _safe(r.first_name or ""), _safe(phone), r.timezone or "",
                    r.consent_status or "", r.eligibility, "; ".join(REASON_TEXT.get(x, x) for x in r.reasons)])  # fmt: skip
    return buf.getvalue()
