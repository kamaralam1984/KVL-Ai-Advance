"""CSV/XLSX lead import (spec §8, ADR-502).

Flow: upload (parse + store rows on the job, nothing on disk) → preview (validate
with a mapping and duplicate policy; no writes) → run (background job that
re-validates its tenant context, writes in batches, records row errors).

Safety limits: 5 MB, 10,000 rows, 50 columns, 500 chars per cell; XLSX must be a
real OOXML package (macro-enabled .xlsm and legacy .xls rejected), uncompressed
size capped to stop zip bombs. Imports never grant consent and never clear
do-not-contact; they may only *set* DNC on new or existing leads.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.core.tenant_resources import TenantJobContext, enter_job_context
from app.db.models import TenantMembership, User
from app.db.models_crm import (
    LEAD_STATUSES,
    Lead,
    LeadCustomFieldDefinition,
    LeadImportJob,
    LeadImportRowError,
    LeadTag,
    LeadTagAssignment,
)
from app.services.crm import normalize as n
from app.services.crm.leads import record_activity
from app.services.crm.settings import coerce_value
from app.services.tenant_audit import record_tenant_event

logger = logging.getLogger("kvl.crm.import")

MAX_BYTES: Final = 5 * 1024 * 1024
MAX_UNCOMPRESSED: Final = 60 * 1024 * 1024
MAX_ROWS: Final = 10_000
MAX_COLS: Final = 50
MAX_CELL: Final = 500
BATCH: Final = 500
PREVIEW_ERRORS: Final = 20
JOB_TTL: Final = timedelta(hours=24)

DuplicatePolicy = Literal["skip", "update", "create"]
TARGETS: Final[dict[str, str]] = {
    "full_name": "Full name (split into first/last)",
    "first_name": "First name",
    "last_name": "Last name",
    "phone": "Phone",
    "email": "Email",
    "company_name": "Company",
    "job_title": "Job title",
    "website": "Website",
    "source_detail": "Source detail",
    "preferred_language": "Preferred language",
    "status": "Status",
    "assignee_email": "Assigned member (email)",
    "tags": "Tags (comma or semicolon separated)",
    "do_not_contact": "Do not contact (yes/no — only 'yes' is applied)",
}
SYNONYMS: Final[dict[str, tuple[str, ...]]] = {
    "full_name": ("name", "fullname", "full name", "contact name", "lead name", "customer name"),
    "first_name": ("first name", "firstname", "first", "given name"),
    "last_name": ("last name", "lastname", "surname", "family name", "last"),
    "phone": (
        "phone",
        "phone number",
        "mobile",
        "mobile number",
        "contact number",
        "cell",
        "telephone",
        "whatsapp",
    ),
    "email": ("email", "e-mail", "email address", "mail"),
    "company_name": ("company", "company name", "business", "organization", "organisation", "firm"),
    "job_title": ("title", "job title", "designation", "position", "role"),
    "website": ("website", "url", "web", "site"),
    "source_detail": ("source", "lead source", "campaign", "source detail"),
    "preferred_language": ("language", "preferred language", "lang"),
    "status": ("status", "stage", "lead status"),
    "assignee_email": ("owner", "assigned to", "assignee", "agent email", "owner email"),
    "tags": ("tags", "labels", "tag"),
    "do_not_contact": ("dnc", "do not contact", "do not call", "opt out", "optout", "unsubscribed"),
}
UPDATABLE: Final = (
    "first_name",
    "last_name",
    "company_name",
    "job_title",
    "website",
    "source_detail",
    "preferred_language",
)


class ImportFileError(AppError):
    code = "import_invalid"


# ------------------------------------------------------------------ parsing


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)  # e.g. phone numbers stored as numbers in Excel
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == datetime.min.time() else v.isoformat()
    return str(v).strip()


def _parse_csv(data: bytes) -> list[list[str]]:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - cp1252 decodes almost anything
        raise ImportFileError("Could not read the file's text encoding. Save it as UTF-8 CSV.")
    if "\x00" in text:
        raise ImportFileError("This does not look like a text CSV file.")
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = []
    for row in reader:
        rows.append(row)
        if len(rows) > MAX_ROWS + 1:
            break
    return rows


def _parse_xlsx(data: bytes) -> list[list[str]]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportFileError("This is not a valid .xlsx file.") from None
    names = set(zf.namelist())
    if "[Content_Types].xml" not in names or not any(x.startswith("xl/") for x in names):
        raise ImportFileError("This is not a valid .xlsx file.")
    if any(x.lower().endswith("vbaproject.bin") for x in names):
        raise ImportFileError("Macro-enabled workbooks are not accepted. Save as a plain .xlsx.")
    if sum(i.file_size for i in zf.infolist()) > MAX_UNCOMPRESSED:
        raise ImportFileError("The workbook expands to an unsafe size.")
    from openpyxl import load_workbook  # type: ignore[import-untyped]  # only loaded for XLSX

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # openpyxl raises a variety of errors for damaged files
        raise ImportFileError("The workbook could not be read. Re-save it as .xlsx.") from None
    try:
        ws = wb.worksheets[0]
        rows: list[list[str]] = []
        for raw in ws.iter_rows(values_only=True, max_col=MAX_COLS + 1):
            cells = [_cell(v) for v in raw]
            while cells and not cells[-1]:
                cells.pop()  # read-only mode pads rows to max_col
            rows.append(cells)
            if len(rows) > MAX_ROWS + 1:
                break
        return rows
    finally:
        wb.close()


def parse_file(file_name: str, data: bytes) -> tuple[str, list[str], list[list[str]]]:
    if len(data) == 0:
        raise ImportFileError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ImportFileError(
            f"Files are limited to {MAX_BYTES // (1024 * 1024)} MB.", code="file_too_large"
        )
    ext = file_name.lower().rsplit(".", 1)[-1] if "." in file_name else ""
    if ext == "csv":
        rows = _parse_csv(data)
    elif ext == "xlsx":
        rows = _parse_xlsx(data)
    else:
        raise ImportFileError("Upload a .csv or .xlsx file.", code="unsupported_file")
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ImportFileError("The file needs a header row and at least one data row.")
    if len(rows) - 1 > MAX_ROWS:
        raise ImportFileError(
            f"Imports are limited to {MAX_ROWS:,} rows per file.", code="too_many_rows"
        )
    header = list(rows[0])
    while header and not header[-1].strip():
        header.pop()
    if len(header) > MAX_COLS:
        raise ImportFileError(f"Use at most {MAX_COLS} columns.")
    headers: list[str] = []
    for i, h in enumerate(header):
        name = " ".join(h.split())[:80] or f"Column {i + 1}"
        while name in headers:
            name = f"{name} ({i + 1})"
        headers.append(name)
    width = len(headers)
    body = [[c[:MAX_CELL] for c in (r + [""] * width)[:width]] for r in rows[1:]]
    return ext, headers, body


def suggest_mapping(headers: list[str], custom_keys: dict[str, str]) -> dict[str, str]:
    """header -> target. Each target suggested at most once."""

    def norm(value: str) -> str:
        return " ".join(re.sub(r"[^a-z0-9]", " ", value.lower()).split())

    out: dict[str, str] = {}
    used: set[str] = set()
    for h in headers:
        key = norm(h)
        for target, words in SYNONYMS.items():
            if target not in used and key in {norm(w) for w in words}:
                out[h] = target
                used.add(target)
                break
        else:
            for ck, label in custom_keys.items():
                if f"custom:{ck}" not in used and key in (norm(ck), norm(label)):
                    out[h] = f"custom:{ck}"
                    used.add(f"custom:{ck}")
                    break
    if "full_name" in used and {"first_name", "last_name"} & used:
        out = {h: t for h, t in out.items() if t != "full_name"}
    return out


# ------------------------------------------------------------------ jobs


def _purge_expired(db: Session, tenant_id: uuid.UUID) -> None:
    db.execute(
        update(LeadImportJob)
        .where(
            LeadImportJob.tenant_id == tenant_id,
            LeadImportJob.status == "uploaded",
            LeadImportJob.expires_at < datetime.now(UTC),
        )
        .values(status="failed", rows=None, error_message="Upload expired before it was imported.")
    )


def create_job(ctx: TenantContext, file_name: str, data: bytes) -> LeadImportJob:
    _purge_expired(ctx.db, ctx.tenant_id)
    ext, headers, rows = parse_file(file_name, data)
    safe_name = re.sub(r"[^\w.\- ]", "_", file_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1])[:200]
    job = LeadImportJob(
        tenant_id=ctx.tenant_id,
        created_by_user_id=ctx.user_id,
        file_name=safe_name,
        file_type=ext,
        headers=headers,
        rows=rows,
        total_rows=len(rows),
        expires_at=datetime.now(UTC) + JOB_TTL,
    )
    ctx.db.add(job)
    ctx.db.commit()
    return job


def get_job(ctx: TenantContext, job_id: uuid.UUID) -> LeadImportJob:
    job = ctx.db.scalar(
        select(LeadImportJob).where(
            LeadImportJob.id == job_id, LeadImportJob.tenant_id == ctx.tenant_id
        )
    )
    if job is None:
        raise NotFoundError("Import not found.", code="import_not_found")
    return job


def list_jobs(ctx: TenantContext, limit: int = 25) -> list[LeadImportJob]:
    return list(
        ctx.db.scalars(
            select(LeadImportJob)
            .where(LeadImportJob.tenant_id == ctx.tenant_id)
            .order_by(LeadImportJob.created_at.desc())
            .limit(limit)
        )
    )


# ------------------------------------------------------------------ validation


@dataclass
class RowResult:
    row_number: int  # 1-based data row (header excluded) + 1 => spreadsheet row
    data: dict[str, Any] = field(default_factory=dict)
    custom: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)
    duplicate_of: uuid.UUID | None = None
    in_file_duplicate: bool = False


@dataclass
class Plan:
    rows: list[RowResult]
    valid: int
    invalid: int
    duplicates: int


def _validate_mapping(
    mapping: dict[str, str], headers: list[str], custom_defs: dict[str, LeadCustomFieldDefinition]
) -> None:
    if not mapping:
        raise ImportFileError("Map at least one column.", code="invalid_mapping")
    targets = list(mapping.values())
    for h, t in mapping.items():
        if h not in headers:
            raise ImportFileError(f"Unknown column '{h}'.", code="invalid_mapping")
        if t not in TARGETS and not (t.startswith("custom:") and t[7:] in custom_defs):
            raise ImportFileError(f"Unknown target field '{t}'.", code="invalid_mapping")
    dup = {t for t in targets if targets.count(t) > 1}
    if dup:
        raise ImportFileError(
            f"'{sorted(dup)[0]}' is mapped more than once.", code="invalid_mapping"
        )
    identity = {"full_name", "first_name", "last_name", "phone", "email", "company_name"}
    if not identity & set(targets):
        raise ImportFileError(
            "Map at least one of name, phone, email or company.", code="invalid_mapping"
        )


def build_plan(ctx: TenantContext, job: LeadImportJob, mapping: dict[str, str]) -> Plan:
    custom_defs = {
        f.field_key: f
        for f in ctx.db.scalars(
            select(LeadCustomFieldDefinition).where(
                LeadCustomFieldDefinition.tenant_id == ctx.tenant_id
            )
        )
    }
    _validate_mapping(mapping, job.headers, custom_defs)
    idx = {h: i for i, h in enumerate(job.headers)}
    region = n.default_region(ctx.tenant.settings)
    members = {
        e: uid
        for e, uid in ctx.db.execute(
            select(User.email, User.id)
            .join(TenantMembership, TenantMembership.user_id == User.id)
            .where(TenantMembership.tenant_id == ctx.tenant_id, TenantMembership.status == "active")
        ).all()
    }
    results: list[RowResult] = []
    for i, row in enumerate(job.rows or []):
        r = RowResult(row_number=i + 2)
        for header, target in mapping.items():
            raw = row[idx[header]]
            try:
                if target == "full_name":
                    parts = " ".join(raw.split()).split(" ", 1)
                    if parts[0]:
                        r.data["first_name"] = n.clean_text(parts[0], "first_name", 100)
                        r.data["last_name"] = (
                            n.clean_text(parts[1], "last_name", 100) if len(parts) > 1 else None
                        )
                elif target == "phone":
                    r.data["phone_e164"] = n.normalize_phone(raw, region)
                elif target == "email":
                    r.data["email"] = n.normalize_email(raw)
                elif target == "website":
                    r.data["website"] = n.normalize_website(raw)
                elif target == "preferred_language":
                    r.data["preferred_language"] = n.normalize_language(raw)
                elif target == "status":
                    if raw.strip():
                        status = raw.strip().lower().replace(" ", "_").replace("-", "_")
                        if status not in LEAD_STATUSES:
                            raise n.FieldError("status", f"Unknown status '{raw[:30]}'.")
                        r.data["status"] = status
                elif target == "assignee_email":
                    if raw.strip():
                        uid = members.get(raw.strip().lower())
                        if uid is None:
                            raise n.FieldError(
                                "assignee_email", "Not an active member of this workspace."
                            )
                        r.data["assigned_user_id"] = uid
                elif target == "tags":
                    r.tags = [t for t in re.split(r"[;,]", raw) if t.strip()][:20]
                elif target == "do_not_contact":
                    if raw.strip().lower() in (
                        "yes",
                        "y",
                        "true",
                        "1",
                        "dnc",
                        "opt out",
                        "opted out",
                    ):
                        r.data["do_not_contact"] = True
                elif target.startswith("custom:"):
                    value = coerce_value(custom_defs[target[7:]], raw) if raw.strip() else None
                    if value is not None:
                        r.custom[target[7:]] = value
                else:
                    limits = {
                        "first_name": 100,
                        "last_name": 100,
                        "company_name": 200,
                        "job_title": 150,
                        "source_detail": 200,
                    }
                    r.data[target] = n.clean_text(raw, target, limits[target])
            except AppError as exc:
                r.errors.append((str((exc.details or {}).get("field", target)), exc.message))
        if not r.errors and not any(
            r.data.get(k)
            for k in ("first_name", "last_name", "phone_e164", "email", "company_name")
        ):
            r.errors.append(("row", "Row has no name, phone, email or company."))
        results.append(r)

    # Duplicates: inside the file, then against this tenant's existing leads.
    seen: dict[str, int] = {}
    for r in results:
        if r.errors:
            continue
        keys = [f"p:{r.data['phone_e164']}" for _ in [0] if r.data.get("phone_e164")] + [
            f"e:{r.data['email']}" for _ in [0] if r.data.get("email")
        ]
        if any(k in seen for k in keys):
            r.in_file_duplicate = True
        for k in keys:
            seen.setdefault(k, r.row_number)
    phones = {r.data["phone_e164"] for r in results if not r.errors and r.data.get("phone_e164")}
    emails = {r.data["email"] for r in results if not r.errors and r.data.get("email")}
    existing: dict[str, uuid.UUID] = {}
    if phones or emails:
        for lead_id, phone, email in ctx.db.execute(
            select(Lead.id, Lead.phone_e164, Lead.email).where(
                Lead.tenant_id == ctx.tenant_id,
                or_(Lead.phone_e164.in_(phones or {""}), Lead.email.in_(emails or {""})),
            )
        ).all():
            if phone:
                existing.setdefault(f"p:{phone}", lead_id)
            if email:
                existing.setdefault(f"e:{email}", lead_id)
    for r in results:
        if r.errors:
            continue
        for k in (f"p:{r.data.get('phone_e164')}", f"e:{r.data.get('email')}"):
            if k in existing:
                r.duplicate_of = existing[k]
                break
    invalid = sum(1 for r in results if r.errors)
    dups = sum(1 for r in results if not r.errors and (r.duplicate_of or r.in_file_duplicate))
    return Plan(results, valid=len(results) - invalid, invalid=invalid, duplicates=dups)


def preview(
    ctx: TenantContext, job_id: uuid.UUID, mapping: dict[str, str]
) -> tuple[LeadImportJob, Plan]:
    job = get_job(ctx, job_id)
    if job.status != "uploaded" or job.rows is None:
        raise ImportFileError("This import has already run or expired.", code="import_not_ready")
    plan = build_plan(ctx, job, mapping)
    job.mapping = mapping
    job.valid_rows, job.invalid_rows, job.duplicate_rows = plan.valid, plan.invalid, plan.duplicates
    ctx.db.commit()
    return job, plan


def start(
    ctx: TenantContext, job_id: uuid.UUID, mapping: dict[str, str], policy: DuplicatePolicy
) -> LeadImportJob:
    """Idempotent start: only one caller can flip uploaded → running."""
    get_job(ctx, job_id)
    build_plan(ctx, get_job(ctx, job_id), mapping)  # validate mapping before committing to run
    claimed = ctx.db.execute(
        update(LeadImportJob)
        .where(
            LeadImportJob.id == job_id,
            LeadImportJob.tenant_id == ctx.tenant_id,
            LeadImportJob.status == "uploaded",
            LeadImportJob.rows.is_not(None),
        )
        .values(
            status="running", mapping=mapping, duplicate_policy=policy, started_at=datetime.now(UTC)
        )
    ).rowcount  # type: ignore[attr-defined]  # DML returns CursorResult
    ctx.db.commit()
    if not claimed:
        raise ImportFileError(
            "This import is already running or finished.",
            code="import_not_ready",
        )
    return get_job(ctx, job_id)


# ------------------------------------------------------------------ execution (background)


class _JobCtx:
    """Minimal TenantContext stand-in for background execution (validated via enter_job_context)."""

    def __init__(self, db: Session, tenant: Any, user_id: uuid.UUID) -> None:
        self.db, self.tenant, self.tenant_id, self.user_id = db, tenant, tenant.id, user_id

    def can(self, permission: str) -> bool:  # pragma: no cover - imports never need extra checks
        return False


def run_job(
    session_factory: Any, tenant_id: uuid.UUID, job_id: uuid.UUID, actor_id: uuid.UUID
) -> None:
    """Executed after the HTTP response. Never trusts its arguments alone:
    the tenant and the actor's membership are re-validated first."""
    db: Session = session_factory()
    try:
        tenant = enter_job_context(
            db, TenantJobContext(tenant_id, actor_id, "crm.import", (job_id,))
        )
        ctx = _JobCtx(db, tenant, actor_id)
        job = db.scalar(
            select(LeadImportJob).where(
                LeadImportJob.id == job_id, LeadImportJob.tenant_id == tenant_id
            )
        )
        if job is None or job.status != "running":
            return
        plan = build_plan(ctx, job, job.mapping or {})  # type: ignore[arg-type]
        policy = job.duplicate_policy or "skip"
        created = updated = skipped = 0
        tag_cache: dict[str, LeadTag] = {}
        for i, r in enumerate(plan.rows, start=1):
            if r.errors:
                for fld, msg in r.errors[:3]:
                    db.add(
                        LeadImportRowError(
                            tenant_id=tenant_id,
                            import_job_id=job.id,
                            row_number=r.row_number,
                            error_code="invalid_value",
                            error_message=msg[:300],
                            safe_row_context={"field": fld},
                        )
                    )
                continue
            is_dup = bool(r.duplicate_of or r.in_file_duplicate)
            if is_dup and policy == "skip":
                skipped += 1
                continue
            if r.duplicate_of and policy == "update":
                lead = db.get(Lead, r.duplicate_of)
                if lead is None or lead.tenant_id != tenant_id:
                    skipped += 1
                    continue
                filled = [k for k in UPDATABLE if r.data.get(k) and not getattr(lead, k)]
                for k in filled:
                    setattr(lead, k, r.data[k])
                if r.data.get("do_not_contact") and not lead.do_not_contact:
                    lead.do_not_contact, lead.dnc_at, lead.dnc_reason = (
                        True,
                        datetime.now(UTC),
                        "Import opt-out",
                    )
                    filled.append("do_not_contact")
                _attach_tags(db, tenant_id, lead, r.tags, tag_cache)
                if filled:
                    record_activity(
                        db,
                        tenant_id,
                        lead,
                        "lead.updated",
                        actor_id,
                        {"fields": filled, "import_job_id": str(job.id)},
                    )
                updated += 1
            elif is_dup and policy == "update":
                skipped += 1  # in-file duplicate of a row already handled
                continue
            else:
                lead = Lead(
                    tenant_id=tenant_id,
                    source="import",
                    created_by_user_id=actor_id,
                    import_job_id=job.id,
                    source_detail=r.data.get("source_detail") or f"Import: {job.file_name}"[:200],
                    **{
                        k: v
                        for k, v in r.data.items()
                        if k not in ("do_not_contact", "source_detail")
                    },
                )
                if r.data.get("do_not_contact"):
                    lead.do_not_contact, lead.dnc_at, lead.dnc_reason = (
                        True,
                        datetime.now(UTC),
                        "Import opt-out",
                    )
                from app.services.privacy.service import apply_suppression

                apply_suppression(db, tenant_id, lead)
                db.add(lead)
                db.flush()
                for key, value in r.custom.items():
                    from app.db.models_crm import LeadCustomFieldValue

                    fdef = db.scalar(
                        select(LeadCustomFieldDefinition).where(
                            LeadCustomFieldDefinition.tenant_id == tenant_id,
                            LeadCustomFieldDefinition.field_key == key,
                        )
                    )
                    if fdef:
                        db.add(
                            LeadCustomFieldValue(
                                tenant_id=tenant_id, lead_id=lead.id, field_id=fdef.id, value=value
                            )
                        )
                _attach_tags(db, tenant_id, lead, r.tags, tag_cache)
                record_activity(
                    db,
                    tenant_id,
                    lead,
                    "lead.imported",
                    actor_id,
                    {"import_job_id": str(job.id), "row": r.row_number},
                )
                created += 1
            if i % BATCH == 0:
                db.commit()
        job.status, job.rows = "completed", None
        job.created_rows, job.updated_rows, job.skipped_rows = created, updated, skipped
        job.valid_rows, job.invalid_rows, job.duplicate_rows = (
            plan.valid,
            plan.invalid,
            plan.duplicates,
        )
        job.completed_at = datetime.now(UTC)
        record_tenant_event(
            db,
            tenant_id,
            "crm.import.completed",
            actor_user_id=actor_id,
            resource_type="lead_import",
            resource_id=job.id,
            details={
                "created": created,
                "updated": updated,
                "skipped": skipped,
                "invalid": plan.invalid,
                "policy": policy,
            },
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error(
            "import_failed", extra={"job_id": str(job_id), "error_type": type(exc).__name__}
        )
        try:
            enter_job_context(db, TenantJobContext(tenant_id, actor_id, "crm.import", (job_id,)))
            db.execute(
                update(LeadImportJob)
                .where(LeadImportJob.id == job_id, LeadImportJob.tenant_id == tenant_id)
                .values(
                    status="failed",
                    rows=None,
                    completed_at=datetime.now(UTC),
                    error_message="The import stopped unexpectedly. No further rows were written.",
                )
            )
            db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


def _attach_tags(
    db: Session, tenant_id: uuid.UUID, lead: Lead, names: list[str], cache: dict[str, LeadTag]
) -> None:
    for raw in names:
        name = " ".join(raw.split())[:50]
        key = name.lower()
        if not key:
            continue
        tag = cache.get(key) or db.scalar(
            select(LeadTag).where(LeadTag.tenant_id == tenant_id, func.lower(LeadTag.name) == key)
        )
        if tag is None:
            tag = LeadTag(tenant_id=tenant_id, name=name, color_key="slate")
            db.add(tag)
            db.flush()
        cache[key] = tag
        if db.get(LeadTagAssignment, (lead.id, tag.id)) is None:
            db.add(LeadTagAssignment(tenant_id=tenant_id, lead_id=lead.id, tag_id=tag.id))
            db.flush()


def error_rows(
    ctx: TenantContext, job_id: uuid.UUID, limit: int = 1000
) -> list[LeadImportRowError]:
    get_job(ctx, job_id)
    return list(
        ctx.db.scalars(
            select(LeadImportRowError)
            .where(
                LeadImportRowError.tenant_id == ctx.tenant_id,
                LeadImportRowError.import_job_id == job_id,
            )
            .order_by(LeadImportRowError.row_number)
            .limit(limit)
        )
    )
