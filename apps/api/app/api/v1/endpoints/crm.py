"""/api/v1/tenants/{tenant_id}/crm/* — CRM & lead management (Phase 5)."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.errors import AppError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models import TenantMembership, TenantRole, User
from app.db.models_crm import Lead, LeadImportJob, LeadTag
from app.db.session import _session_factory
from app.schemas.crm import (
    ActivityListResponse,
    ActivityOut,
    AssigneeOut,
    BulkRequest,
    BulkResponse,
    ConsentRequest,
    DncRequest,
    ExportRequest,
    FieldOut,
    FieldPatch,
    FieldWrite,
    ImportJobOut,
    ImportListResponse,
    LeadFilterIn,
    LeadListResponse,
    LeadOut,
    LeadWrite,
    MappingRequest,
    NoteOut,
    NoteRequest,
    OverviewOut,
    PreviewDuplicate,
    PreviewResponse,
    PreviewRowError,
    RowErrorOut,
    RunRequest,
    TagIdsRequest,
    TagOut,
    TagPatch,
    TagWithUsage,
    TagWrite,
)
from app.services.crm import imports as imp
from app.services.crm import leads as svc
from app.services.crm import normalize as n
from app.services.crm import settings as crm_settings

router = APIRouter(
    prefix="/tenants/{tenant_id}/crm", tags=["crm"], dependencies=[Depends(enforce_trusted_origin)]
)

READ = require_tenant_permission("crm.leads.read")


def perm(p: str, write: bool = True):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


# ------------------------------------------------------------------ serialisation


def lead_out(
    ctx: TenantContext,
    lead: Lead,
    *,
    names: dict[uuid.UUID, str],
    tags: list[LeadTag],
    custom: dict[str, Any] | None = None,
) -> LeadOut:
    full = ctx.can("crm.leads.contact_details")
    return LeadOut(
        id=lead.id,
        name=svc.display_name(lead) if full else _masked_name(lead),
        first_name=lead.first_name,
        last_name=lead.last_name,
        display_name=lead.display_name,
        phone=lead.phone_e164 if full else n.mask_phone(lead.phone_e164),
        email=lead.email if full else n.mask_email(lead.email),
        contact_masked=not full,
        company_name=lead.company_name,
        job_title=lead.job_title,
        website=lead.website,
        address=lead.address or {},
        source=lead.source,
        source_detail=lead.source_detail,
        preferred_language=lead.preferred_language,
        status=lead.status,
        priority=lead.priority,
        assigned_user_id=lead.assigned_user_id,
        assigned_user_name=names.get(lead.assigned_user_id) if lead.assigned_user_id else None,
        consent_status=lead.consent_status,
        consent_source=lead.consent_source,
        consent_scope=lead.consent_scope,
        consent_at=lead.consent_at,
        do_not_contact=lead.do_not_contact,
        dnc_reason=lead.dnc_reason,
        dnc_at=lead.dnc_at,
        contact_eligibility=lead.contact_eligibility,
        next_action_at=lead.next_action_at,
        next_action_note=lead.next_action_note,
        tags=[TagOut(id=t.id, name=t.name, color_key=t.color_key) for t in tags],
        custom_fields=custom,
        last_activity_at=lead.last_activity_at,
        archived_at=lead.archived_at,
        created_at=lead.created_at,
        updated_at=lead.updated_at,
        can_edit=svc.can_edit(ctx, lead),
    )


def _masked_name(lead: Lead) -> str:
    name = svc.display_name(lead)
    if name == lead.email:
        return n.mask_email(name) or name
    if name == lead.phone_e164:
        return n.mask_phone(name) or name
    return name


def one(ctx: TenantContext, lead: Lead) -> LeadOut:
    ctx.db.refresh(lead)
    return lead_out(
        ctx,
        lead,
        names=svc.user_names(ctx.db, {lead.assigned_user_id}),
        tags=svc.tags_for(ctx.db, ctx.tenant_id, [lead.id])[lead.id],
        custom=svc.custom_values_for(ctx.db, ctx.tenant_id, lead.id),
    )


def to_filters(f: LeadFilterIn | None) -> svc.LeadFilters | None:
    if f is None:
        return None
    return svc.LeadFilters(
        q=f.q,
        status=list(f.status),
        assigned=f.assigned,
        source=list(f.source),
        tag_ids=f.tag_ids,
        language=f.language,
        eligibility=list(f.eligibility),
        dnc=f.dnc,
        archived=f.archived,
    )


# ------------------------------------------------------------------ leads


@router.get("/leads", response_model=LeadListResponse)
def list_leads(
    ctx: TenantContext = Depends(READ),
    q: Annotated[str | None, Query(max_length=100)] = None,
    status_: Annotated[list[str], Query(alias="status")] = [],  # noqa: B006
    assigned: str | None = None,
    source: Annotated[list[str], Query()] = [],  # noqa: B006
    tag: Annotated[list[uuid.UUID], Query()] = [],  # noqa: B006
    language: str | None = None,
    eligibility: Annotated[list[str], Query()] = [],  # noqa: B006
    dnc: bool | None = None,
    archived: Literal["active", "archived", "all"] = "active",
    created_from: date | None = None,
    created_to: date | None = None,
    updated_from: date | None = None,
    updated_to: date | None = None,
    next_action: Literal["overdue", "today", "upcoming", "none"] | None = None,
    custom_key: str | None = None,
    custom_value: str | None = None,
    sort: Literal[
        "created_at", "updated_at", "name", "status", "assignee", "next_action", "last_activity"
    ] = "created_at",
    direction: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=svc.PAGE_SIZE_MAX)] = svc.PAGE_SIZE_DEFAULT,
) -> LeadListResponse:
    from app.db.models_crm import LEAD_SOURCES, LEAD_STATUSES

    if (
        any(s not in LEAD_STATUSES for s in status_)
        or any(s not in LEAD_SOURCES for s in source)
        or any(e not in ("eligible", "restricted", "unknown") for e in eligibility)
    ):
        raise AppError("Invalid filter value.", code="invalid_filter")
    f = svc.LeadFilters(
        q=q,
        status=status_,
        assigned=assigned,
        source=source,
        tag_ids=tag,
        language=language,
        eligibility=eligibility,
        dnc=dnc,
        archived=archived,
        created_from=created_from,
        created_to=created_to,
        updated_from=updated_from,
        updated_to=updated_to,
        next_action=next_action,
        custom_key=custom_key,
        custom_value=custom_value,
    )
    leads, total = svc.list_leads(
        ctx, f, sort=sort, direction=direction, page=page, page_size=page_size
    )
    names = svc.user_names(ctx.db, {lead.assigned_user_id for lead in leads})
    tags = svc.tags_for(ctx.db, ctx.tenant_id, [lead.id for lead in leads])
    return LeadListResponse(
        items=[lead_out(ctx, lead, names=names, tags=tags[lead.id]) for lead in leads],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/leads", response_model=LeadOut, status_code=status.HTTP_201_CREATED)
def create_lead(
    body: LeadWrite,
    allow_duplicate: bool = False,
    ctx: TenantContext = Depends(perm("crm.leads.create")),
) -> LeadOut:
    data = body.model_dump(exclude_unset=True)
    if body.address is not None:
        data["address"] = body.address.model_dump()
    return one(ctx, svc.create_lead(ctx, data, allow_duplicate=allow_duplicate))


@router.get("/leads/{lead_id}", response_model=LeadOut)
def get_lead(lead_id: uuid.UUID, ctx: TenantContext = Depends(READ)) -> LeadOut:
    return one(ctx, svc.get_lead(ctx, lead_id))


@router.patch("/leads/{lead_id}", response_model=LeadOut)
def update_lead(
    lead_id: uuid.UUID,
    body: LeadWrite,
    allow_duplicate: bool = False,
    ctx: TenantContext = Depends(perm("crm.leads.read")),
) -> LeadOut:
    data = body.model_dump(exclude_unset=True)
    if "address" in data and body.address is not None:
        data["address"] = body.address.model_dump()
    data.pop("tag_ids", None)
    return one(ctx, svc.update_lead(ctx, lead_id, data, allow_duplicate=allow_duplicate))


@router.post("/leads/{lead_id}/archive", response_model=LeadOut)
def archive_lead(
    lead_id: uuid.UUID, ctx: TenantContext = Depends(perm("crm.leads.archive"))
) -> LeadOut:
    return one(ctx, svc.update_archived(ctx, lead_id, True))


@router.post("/leads/{lead_id}/restore", response_model=LeadOut)
def restore_lead(
    lead_id: uuid.UUID, ctx: TenantContext = Depends(perm("crm.leads.archive"))
) -> LeadOut:
    return one(ctx, svc.update_archived(ctx, lead_id, False))


@router.delete("/leads/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lead(
    lead_id: uuid.UUID, ctx: TenantContext = Depends(perm("crm.leads.delete"))
) -> Response:
    svc.hard_delete(ctx, lead_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/leads/{lead_id}/dnc", response_model=LeadOut)
def set_dnc(
    lead_id: uuid.UUID, body: DncRequest, ctx: TenantContext = Depends(perm("crm.leads.read"))
) -> LeadOut:
    return one(ctx, svc.set_dnc(ctx, lead_id, body.do_not_contact, body.reason))


@router.post("/leads/{lead_id}/consent", response_model=LeadOut)
def set_consent(
    lead_id: uuid.UUID, body: ConsentRequest, ctx: TenantContext = Depends(perm("crm.dnc.manage"))
) -> LeadOut:
    return one(
        ctx,
        svc.set_consent(
            ctx, lead_id, status=body.status, source=body.source, scope=body.scope, at=body.at
        ),
    )


@router.put("/leads/{lead_id}/tags", response_model=LeadOut)
def set_lead_tags(
    lead_id: uuid.UUID, body: TagIdsRequest, ctx: TenantContext = Depends(perm("crm.leads.read"))
) -> LeadOut:
    lead = svc.get_lead(ctx, lead_id)
    svc.require_edit(ctx, lead)
    svc.set_tags(ctx, lead, body.tag_ids)
    ctx.db.commit()
    return one(ctx, lead)


@router.get("/leads/{lead_id}/notes", response_model=list[NoteOut])
def list_notes(lead_id: uuid.UUID, ctx: TenantContext = Depends(READ)) -> list[NoteOut]:
    notes = svc.list_notes(ctx, lead_id)
    names = svc.user_names(ctx.db, {x.author_user_id for x in notes})
    return [
        NoteOut(
            id=x.id,
            body=x.body,
            author_user_id=x.author_user_id,
            author_name=names.get(x.author_user_id) if x.author_user_id else None,
            created_at=x.created_at,
            can_delete=x.author_user_id == ctx.user_id or ctx.can("crm.leads.edit_all"),
        )
        for x in notes
    ]


@router.post("/leads/{lead_id}/notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def add_note(
    lead_id: uuid.UUID, body: NoteRequest, ctx: TenantContext = Depends(perm("crm.notes.write"))
) -> NoteOut:
    note = svc.add_note(ctx, lead_id, body.body)
    return NoteOut(
        id=note.id,
        body=note.body,
        author_user_id=note.author_user_id,
        author_name=ctx.principal.user.full_name,
        created_at=note.created_at,
        can_delete=True,
    )


@router.delete("/leads/{lead_id}/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(
    lead_id: uuid.UUID, note_id: uuid.UUID, ctx: TenantContext = Depends(perm("crm.notes.write"))
) -> Response:
    svc.delete_note(ctx, lead_id, note_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/leads/{lead_id}/activity", response_model=ActivityListResponse)
def lead_activity(
    lead_id: uuid.UUID,
    ctx: TenantContext = Depends(READ),
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> ActivityListResponse:
    items, nxt = svc.list_activity(ctx, lead_id, before, limit)
    names = svc.user_names(ctx.db, {e.actor_user_id for e in items})
    return ActivityListResponse(
        items=[
            ActivityOut(
                id=e.id,
                event_type=e.event_type,
                details=e.details,
                actor_name=names.get(e.actor_user_id) if e.actor_user_id else None,
                created_at=e.created_at,
            )
            for e in items
        ],
        next_before=nxt,
    )


@router.post("/leads/bulk", response_model=BulkResponse)
def bulk_action(
    body: BulkRequest, ctx: TenantContext = Depends(perm("crm.leads.read"))
) -> BulkResponse:
    r = svc.bulk(
        ctx,
        lead_ids=body.lead_ids,
        filters=to_filters(body.filter),
        action=body.action,
        params=body.params,
    )
    return BulkResponse(matched=r.matched, succeeded=r.succeeded, failed=r.failed)


@router.post("/leads/export")
def export_leads(
    body: ExportRequest,
    ctx: TenantContext = Depends(perm("crm.leads.export")),
    limiter: RateLimiter = Depends(get_limiter),
) -> StreamingResponse:
    limiter.hit("crm_export_user", str(ctx.user_id))
    count, rows = svc.export_rows(ctx, lead_ids=body.lead_ids, filters=to_filters(body.filter))
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return StreamingResponse(
        rows,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="leads-{ctx.tenant.slug}-{stamp}.csv"',
            "X-Export-Rows": str(count),
        },
    )


@router.get("/overview", response_model=OverviewOut)
def crm_overview(ctx: TenantContext = Depends(READ)) -> OverviewOut:
    return OverviewOut(**svc.overview(ctx))


@router.get("/assignees", response_model=list[AssigneeOut])
def assignees(ctx: TenantContext = Depends(READ)) -> list[AssigneeOut]:
    rows = ctx.db.execute(
        select(User.id, User.full_name, TenantRole.key)
        .join(TenantMembership, TenantMembership.user_id == User.id)
        .join(TenantRole, TenantRole.id == TenantMembership.role_id)
        .where(TenantMembership.tenant_id == ctx.tenant_id, TenantMembership.status == "active")
        .order_by(User.full_name)
    ).all()
    return [AssigneeOut(user_id=r[0], name=r[1], role=r[2]) for r in rows]


# ------------------------------------------------------------------ tags & custom fields


@router.get("/tags", response_model=list[TagWithUsage])
def list_tags(ctx: TenantContext = Depends(READ)) -> list[TagWithUsage]:
    return [
        TagWithUsage(id=t.id, name=t.name, color_key=t.color_key, lead_count=c)
        for t, c in crm_settings.list_tags(ctx)
    ]


@router.post("/tags", response_model=TagOut, status_code=status.HTTP_201_CREATED)
def create_tag(body: TagWrite, ctx: TenantContext = Depends(perm("crm.settings.manage"))) -> TagOut:
    t = crm_settings.create_tag(ctx, body.name, body.color_key)
    return TagOut(id=t.id, name=t.name, color_key=t.color_key)


@router.patch("/tags/{tag_id}", response_model=TagOut)
def update_tag(
    tag_id: uuid.UUID, body: TagPatch, ctx: TenantContext = Depends(perm("crm.settings.manage"))
) -> TagOut:
    t = crm_settings.update_tag(ctx, tag_id, body.name, body.color_key)
    return TagOut(id=t.id, name=t.name, color_key=t.color_key)


@router.delete("/tags/{tag_id}")
def delete_tag(
    tag_id: uuid.UUID, ctx: TenantContext = Depends(perm("crm.settings.manage"))
) -> dict[str, int]:
    return {"leads_affected": crm_settings.delete_tag(ctx, tag_id)}


def field_out(f) -> FieldOut:  # type: ignore[no-untyped-def]
    return FieldOut(
        id=f.id,
        field_key=f.field_key,
        label=f.label,
        field_type=f.field_type,
        options=f.options,
        required=f.required,
        position=f.position,
    )


@router.get("/custom-fields", response_model=list[FieldOut])
def list_fields(ctx: TenantContext = Depends(READ)) -> list[FieldOut]:
    return [field_out(f) for f in crm_settings.list_fields(ctx)]


@router.post("/custom-fields", response_model=FieldOut, status_code=status.HTTP_201_CREATED)
def create_field(
    body: FieldWrite, ctx: TenantContext = Depends(perm("crm.settings.manage"))
) -> FieldOut:
    return field_out(
        crm_settings.create_field(
            ctx,
            field_key=body.field_key,
            label=body.label,
            field_type=body.field_type,
            options=body.options,
            required=body.required,
        )
    )


@router.patch("/custom-fields/{field_id}", response_model=FieldOut)
def update_field(
    field_id: uuid.UUID, body: FieldPatch, ctx: TenantContext = Depends(perm("crm.settings.manage"))
) -> FieldOut:
    return field_out(
        crm_settings.update_field(
            ctx,
            field_id,
            label=body.label,
            options=body.options,
            required=body.required,
            position=body.position,
        )
    )


@router.delete("/custom-fields/{field_id}")
def delete_field(
    field_id: uuid.UUID,
    confirm: bool = False,
    ctx: TenantContext = Depends(perm("crm.settings.manage")),
) -> dict[str, int]:
    return {
        "values_deleted": crm_settings.delete_field(ctx, field_id, confirm_values_deleted=confirm)
    }


# ------------------------------------------------------------------ imports


def job_out(ctx: TenantContext, job: LeadImportJob) -> ImportJobOut:
    custom = {f.field_key: f.label for f in crm_settings.list_fields(ctx)}
    return ImportJobOut(
        id=job.id,
        file_name=job.file_name,
        file_type=job.file_type,
        status=job.status,
        headers=job.headers,
        sample=(job.rows or [])[:5],
        suggested_mapping=imp.suggest_mapping(job.headers, custom) if job.rows else {},
        mapping=job.mapping,
        duplicate_policy=job.duplicate_policy,
        total_rows=job.total_rows,
        valid_rows=job.valid_rows,
        invalid_rows=job.invalid_rows,
        duplicate_rows=job.duplicate_rows,
        created_rows=job.created_rows,
        updated_rows=job.updated_rows,
        skipped_rows=job.skipped_rows,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        targets={**imp.TARGETS, **{f"custom:{k}": f"Custom: {v}" for k, v in custom.items()}},
    )


@router.post("/imports", response_model=ImportJobOut, status_code=status.HTTP_201_CREATED)
async def upload_import(
    file: Annotated[UploadFile, File()],
    ctx: TenantContext = Depends(perm("crm.leads.import")),
    limiter: RateLimiter = Depends(get_limiter),
) -> ImportJobOut:
    limiter.hit("crm_import_user", str(ctx.user_id))
    data = await file.read(imp.MAX_BYTES + 1)
    from fastapi.concurrency import run_in_threadpool

    job = await run_in_threadpool(imp.create_job, ctx, file.filename or "upload", data)
    return job_out(ctx, job)


@router.get("/imports", response_model=ImportListResponse)
def list_imports(
    ctx: TenantContext = Depends(perm("crm.leads.import", write=False)),
) -> ImportListResponse:
    return ImportListResponse(imports=[job_out(ctx, j) for j in imp.list_jobs(ctx)])


@router.get("/imports/{job_id}", response_model=ImportJobOut)
def get_import(
    job_id: uuid.UUID, ctx: TenantContext = Depends(perm("crm.leads.import", write=False))
) -> ImportJobOut:
    return job_out(ctx, imp.get_job(ctx, job_id))


@router.post("/imports/{job_id}/preview", response_model=PreviewResponse)
def preview_import(
    job_id: uuid.UUID, body: MappingRequest, ctx: TenantContext = Depends(perm("crm.leads.import"))
) -> PreviewResponse:
    job, plan = imp.preview(ctx, job_id, body.mapping)
    errors = [
        PreviewRowError(row_number=r.row_number, field=f, message=m)
        for r in plan.rows
        for f, m in r.errors
    ][: imp.PREVIEW_ERRORS]
    dups = [
        PreviewDuplicate(
            row_number=r.row_number, matched_lead_id=r.duplicate_of, in_file=r.in_file_duplicate
        )
        for r in plan.rows
        if not r.errors and (r.duplicate_of or r.in_file_duplicate)
    ][:20]
    return PreviewResponse(
        job=job_out(ctx, job),
        valid_rows=plan.valid,
        invalid_rows=plan.invalid,
        duplicate_rows=plan.duplicates,
        new_rows=plan.valid - plan.duplicates,
        errors=errors,
        duplicates=dups,
    )


@router.post(
    "/imports/{job_id}/run", response_model=ImportJobOut, status_code=status.HTTP_202_ACCEPTED
)
def run_import(
    job_id: uuid.UUID,
    body: RunRequest,
    background: BackgroundTasks,
    ctx: TenantContext = Depends(perm("crm.leads.import")),
) -> ImportJobOut:
    job = imp.start(ctx, job_id, body.mapping, body.duplicate_policy)
    background.add_task(imp.run_job, _session_factory(), ctx.tenant_id, job.id, ctx.user_id)
    return job_out(ctx, job)


@router.get("/imports/{job_id}/errors", response_model=list[RowErrorOut])
def import_errors(
    job_id: uuid.UUID, ctx: TenantContext = Depends(perm("crm.leads.import", write=False))
) -> list[RowErrorOut]:
    return [
        RowErrorOut(
            row_number=e.row_number,
            error_code=e.error_code,
            error_message=e.error_message,
            field=e.safe_row_context.get("field"),
        )
        for e in imp.error_rows(ctx, job_id)
    ]


@router.get("/imports/{job_id}/errors.csv")
def import_errors_csv(
    job_id: uuid.UUID, ctx: TenantContext = Depends(perm("crm.leads.import", write=False))
) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["row", "field", "error"])
    for e in imp.error_rows(ctx, job_id, limit=10_000):
        w.writerow(
            [
                e.row_number,
                svc.safe_cell(e.safe_row_context.get("field")),
                svc.safe_cell(e.error_message),
            ]
        )
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="import-errors-{job_id}.csv"'},
    )
