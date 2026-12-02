"""CRM tags and custom-field definitions (crm.settings.manage)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_crm import (
    FIELD_TYPES,
    TAG_COLORS,
    LeadCustomFieldDefinition,
    LeadCustomFieldValue,
    LeadTag,
    LeadTagAssignment,
)
from app.services.tenant_audit import record_tenant_event

MAX_TAGS = 200
MAX_FIELDS = 50
MAX_OPTIONS = 50


# ------------------------------------------------------------------ tags


def list_tags(ctx: TenantContext) -> list[tuple[LeadTag, int]]:
    usage = (
        select(func.count())
        .select_from(LeadTagAssignment)
        .where(LeadTagAssignment.tenant_id == ctx.tenant_id, LeadTagAssignment.tag_id == LeadTag.id)
        .scalar_subquery()
    )
    rows = ctx.db.execute(
        select(LeadTag, usage)
        .where(LeadTag.tenant_id == ctx.tenant_id)
        .order_by(func.lower(LeadTag.name))
    ).all()
    return [(t, int(n)) for t, n in rows]


def _tag(ctx: TenantContext, tag_id: uuid.UUID) -> LeadTag:
    tag = ctx.db.scalar(
        select(LeadTag).where(LeadTag.id == tag_id, LeadTag.tenant_id == ctx.tenant_id)
    )
    if tag is None:
        raise NotFoundError("Tag not found.", code="tag_not_found")
    return tag


def _check_tag(name: str, color: str) -> tuple[str, str]:
    name = " ".join(name.split())
    if not 1 <= len(name) <= 50:
        raise AppError("Tag names must be 1-50 characters.", code="invalid_tag")
    if color not in TAG_COLORS:
        raise AppError("Unknown tag colour.", code="invalid_tag")
    return name, color


def create_tag(ctx: TenantContext, name: str, color: str = "slate") -> LeadTag:
    name, color = _check_tag(name, color)
    count = ctx.db.scalar(
        select(func.count()).select_from(LeadTag).where(LeadTag.tenant_id == ctx.tenant_id)
    )
    if (count or 0) >= MAX_TAGS:
        raise AppError(f"A workspace can have at most {MAX_TAGS} tags.", code="tag_limit")
    tag = LeadTag(tenant_id=ctx.tenant_id, name=name, color_key=color)
    ctx.db.add(tag)
    try:
        ctx.db.commit()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError("A tag with this name already exists.", code="tag_exists") from None
    return tag


def get_or_create_tags(ctx: TenantContext, names: list[str]) -> list[LeadTag]:
    """Used by imports: existing tags by case-insensitive name, missing ones created."""
    wanted = {" ".join(n.split()).lower(): " ".join(n.split()) for n in names if n.strip()}
    if not wanted:
        return []
    existing = {
        t.name.lower(): t
        for t in ctx.db.scalars(
            select(LeadTag).where(
                LeadTag.tenant_id == ctx.tenant_id, func.lower(LeadTag.name).in_(wanted)
            )
        )
    }
    for key, name in wanted.items():
        if key not in existing:
            tag = LeadTag(tenant_id=ctx.tenant_id, name=name[:50], color_key="slate")
            ctx.db.add(tag)
            ctx.db.flush()
            existing[key] = tag
    return [existing[k] for k in wanted]


def update_tag(
    ctx: TenantContext, tag_id: uuid.UUID, name: str | None, color: str | None
) -> LeadTag:
    tag = _tag(ctx, tag_id)
    new_name, new_color = _check_tag(name or tag.name, color or tag.color_key)
    tag.name, tag.color_key = new_name, new_color
    try:
        ctx.db.commit()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError("A tag with this name already exists.", code="tag_exists") from None
    return tag


def delete_tag(ctx: TenantContext, tag_id: uuid.UUID) -> int:
    """Removes the tag from every lead (callers must confirm). Returns leads affected."""
    tag = _tag(ctx, tag_id)
    affected = ctx.db.execute(
        delete(LeadTagAssignment).where(
            LeadTagAssignment.tenant_id == ctx.tenant_id, LeadTagAssignment.tag_id == tag.id
        )
    ).rowcount  # type: ignore[attr-defined]  # DML returns CursorResult
    ctx.db.delete(tag)
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "crm.tag.deleted",
        actor_user_id=ctx.user_id,
        resource_type="lead_tag",
        resource_id=tag.id,
        details={"name": tag.name, "leads_affected": int(affected or 0)},
    )
    ctx.db.commit()
    return int(affected or 0)


# ------------------------------------------------------------------ custom fields


def list_fields(ctx: TenantContext) -> list[LeadCustomFieldDefinition]:
    return list(
        ctx.db.scalars(
            select(LeadCustomFieldDefinition)
            .where(LeadCustomFieldDefinition.tenant_id == ctx.tenant_id)
            .order_by(LeadCustomFieldDefinition.position, LeadCustomFieldDefinition.label)
        )
    )


def _field(ctx: TenantContext, field_id: uuid.UUID) -> LeadCustomFieldDefinition:
    f = ctx.db.scalar(
        select(LeadCustomFieldDefinition).where(
            LeadCustomFieldDefinition.id == field_id,
            LeadCustomFieldDefinition.tenant_id == ctx.tenant_id,
        )
    )
    if f is None:
        raise NotFoundError("Custom field not found.", code="field_not_found")
    return f


def _clean_options(field_type: str, options: list[str] | None) -> list[str]:
    if field_type not in ("select", "multi_select"):
        return []
    cleaned = list(dict.fromkeys(" ".join(o.split()) for o in (options or []) if o and o.strip()))
    if not cleaned:
        raise AppError("Select fields need at least one option.", code="invalid_field_definition")
    if len(cleaned) > MAX_OPTIONS or any(len(o) > 80 for o in cleaned):
        raise AppError(
            f"Use at most {MAX_OPTIONS} options of up to 80 characters.",
            code="invalid_field_definition",
        )
    return cleaned


def create_field(
    ctx: TenantContext,
    *,
    field_key: str,
    label: str,
    field_type: str,
    options: list[str] | None,
    required: bool,
) -> LeadCustomFieldDefinition:
    if field_type not in FIELD_TYPES:
        raise AppError("Unknown field type.", code="invalid_field_definition")
    count = ctx.db.scalar(
        select(func.count())
        .select_from(LeadCustomFieldDefinition)
        .where(LeadCustomFieldDefinition.tenant_id == ctx.tenant_id)
    )
    if (count or 0) >= MAX_FIELDS:
        raise AppError(
            f"A workspace can have at most {MAX_FIELDS} custom fields.", code="field_limit"
        )
    field = LeadCustomFieldDefinition(
        tenant_id=ctx.tenant_id,
        field_key=field_key,
        label=" ".join(label.split()),
        field_type=field_type,
        options=_clean_options(field_type, options),
        required=required,
        position=int(count or 0),
    )
    ctx.db.add(field)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError("A field with this key already exists.", code="field_exists") from None
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "crm.field.created",
        actor_user_id=ctx.user_id,
        resource_type="lead_field",
        resource_id=field.id,
        details={"key": field_key, "type": field_type},
    )
    ctx.db.commit()
    return field


def _value_count(ctx: TenantContext, field_id: uuid.UUID) -> int:
    return int(
        ctx.db.scalar(
            select(func.count())
            .select_from(LeadCustomFieldValue)
            .where(
                LeadCustomFieldValue.tenant_id == ctx.tenant_id,
                LeadCustomFieldValue.field_id == field_id,
            )
        )
        or 0
    )


def update_field(
    ctx: TenantContext,
    field_id: uuid.UUID,
    *,
    label: str | None,
    options: list[str] | None,
    required: bool | None,
    position: int | None,
) -> LeadCustomFieldDefinition:
    """Type and key are immutable; removing select options still used by leads is refused."""
    field = _field(ctx, field_id)
    changed: dict[str, Any] = {}
    if label is not None and label.strip() and label != field.label:
        field.label = " ".join(label.split())[:80]
        changed["label"] = field.label
    if options is not None and field.field_type in ("select", "multi_select"):
        new = _clean_options(field.field_type, options)
        removed = set(field.options) - set(new)
        if removed:
            used = ctx.db.scalars(
                select(LeadCustomFieldValue.value).where(
                    LeadCustomFieldValue.tenant_id == ctx.tenant_id,
                    LeadCustomFieldValue.field_id == field.id,
                )
            ).all()
            in_use = {
                v for val in used for v in (val if isinstance(val, list) else [val])
            } & removed
            if in_use:
                raise AppError(
                    "Some options are still used by leads; change those leads first.",
                    code="option_in_use",
                    details={"options": sorted(in_use)},
                )
        field.options = new
        changed["options"] = new
    if required is not None and required != field.required:
        field.required = required
        changed["required"] = required
    if position is not None:
        field.position = max(0, position)
    if changed:
        record_tenant_event(
            ctx.db,
            ctx.tenant_id,
            "crm.field.updated",
            actor_user_id=ctx.user_id,
            resource_type="lead_field",
            resource_id=field.id,
            details={"key": field.field_key, "changed": sorted(changed)},
        )
    ctx.db.commit()
    return field


def delete_field(ctx: TenantContext, field_id: uuid.UUID, *, confirm_values_deleted: bool) -> int:
    field = _field(ctx, field_id)
    values = _value_count(ctx, field.id)
    if values and not confirm_values_deleted:
        raise AppError(
            f"{values} lead(s) have a value for this field. "
            "Confirm to delete the field and those values.",
            code="confirmation_required",
            details={"values": values},
        )
    ctx.db.execute(
        delete(LeadCustomFieldValue).where(
            LeadCustomFieldValue.tenant_id == ctx.tenant_id,
            LeadCustomFieldValue.field_id == field.id,
        )
    )
    ctx.db.delete(field)
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "crm.field.deleted",
        actor_user_id=ctx.user_id,
        resource_type="lead_field",
        resource_id=field.id,
        details={"key": field.field_key, "values_deleted": values},
    )
    ctx.db.commit()
    return values


def coerce_value(field: LeadCustomFieldDefinition, raw: Any) -> Any:
    """Validate a value for a field type. Returns None for 'clear'."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if field.required:
            raise AppError(
                f"{field.label} is required.",
                code="invalid_field",
                details={"field": field.field_key},
            )
        return None
    err = AppError(
        f"Invalid value for {field.label}.",
        code="invalid_field",
        details={"field": field.field_key},
    )
    t = field.field_type
    if t == "text":
        value = " ".join(str(raw).split())
        if len(value) > 500:
            raise err
        return value
    if t == "number":
        try:
            num = float(str(raw).replace(",", "")) if not isinstance(raw, bool) else None
        except ValueError:
            num = None
        if num is None or num != num or abs(num) > 1e15:
            raise err
        return int(num) if num.is_integer() else num
    if t == "date":
        try:
            return date.fromisoformat(str(raw).strip()[:10]).isoformat()
        except ValueError:
            raise err from None
    if t == "boolean":
        if isinstance(raw, bool):
            return raw
        s = str(raw).strip().lower()
        if s in ("true", "yes", "y", "1"):
            return True
        if s in ("false", "no", "n", "0"):
            return False
        raise err
    if t == "select":
        value = str(raw).strip()
        if value not in field.options:
            raise err
        return value
    items = (
        raw if isinstance(raw, list) else [p.strip() for p in str(raw).replace(";", ",").split(",")]
    )
    items = [str(i) for i in items if str(i).strip()]
    if any(i not in field.options for i in items):
        raise err
    return list(dict.fromkeys(items))
