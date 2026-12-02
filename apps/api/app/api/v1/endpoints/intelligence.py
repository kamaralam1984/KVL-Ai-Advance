# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/intelligence/* — Phase 16 Call Intelligence (ADR-1601).

Overview, call explorer, call detail (summary, signals, labels, reviews, feedback),
transcript (redacted; unredacted is separately permissioned and audited), processing
(process / reprocess / re-transcribe, jobs, cancel, transcript upload), search, taxonomy,
scorecards, quality reviews, feedback/corrections, coaching, settings and CSV export.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_intelligence import CATEGORY_TYPES, FEEDBACK_TYPES, JOB_STATUSES
from app.services.intelligence import service as svc

router = APIRouter(
    prefix="/tenants/{tenant_id}/intelligence",
    tags=["intelligence"],
    dependencies=[Depends(enforce_trusted_origin)],
)
IdemKey = Annotated[str, Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")]
Code = Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")]


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ overview + explorer


@router.get("/overview")
def overview(
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    ctx: TenantContext = Depends(perm("intelligence.view")),
) -> dict[str, Any]:
    return svc.overview(ctx, days)


def _filters(date_from: datetime | None = None, date_to: datetime | None = None, agent_id: uuid.UUID | None = None, team_id: uuid.UUID | None = None,
             campaign_id: uuid.UUID | None = None, direction: Literal["inbound", "outbound"] | None = None, status: str | None = Query(None, max_length=20),
             channel: str | None = Query(None, max_length=20), min_duration: int | None = Query(None, ge=0), max_duration: int | None = Query(None, ge=0),
             disposition: str | None = Query(None, max_length=40), category_id: uuid.UUID | None = None,
             signal: Literal["positive", "neutral", "negative", "mixed", "insufficient"] | None = None,
             processing: str | None = Query(None, max_length=24), review: Literal["ai_draft", "in_review", "submitted", "reopened"] | None = None,
             score_min: float | None = Query(None, ge=0, le=100), score_max: float | None = Query(None, ge=0, le=100),
             contact: str | None = Query(None, max_length=80)) -> dict[str, Any]:  # fmt: skip
    return {k: v for k, v in locals().items() if v is not None}


@router.get("/calls")
def calls(f: dict[str, Any] = Depends(_filters), offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 25,
          sort: Literal["recent", "duration", "score_low"] = "recent", ctx: TenantContext = Depends(perm("intelligence.view"))) -> dict[str, Any]:  # fmt: skip
    return svc.explorer(ctx, f, offset=offset, limit=limit, sort=sort)


@router.get("/calls/export.csv")
def export(f: dict[str, Any] = Depends(_filters), ctx: TenantContext = Depends(perm("intelligence.export")),
           limiter: RateLimiter = Depends(get_limiter)) -> Response:  # fmt: skip
    limiter.hit("intelligence_export_user", str(ctx.user_id))
    body = svc.export_csv(ctx, f)
    return Response(content=body, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="call-intelligence.csv"',
                                                                  "Cache-Control": "no-store"})  # fmt: skip


@router.get("/calls/{call_id}")
def call_detail(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("intelligence.view"))
) -> dict[str, Any]:
    return svc.detail(ctx, call_id)


@router.get("/calls/{call_id}/transcript")
def transcript(
    call_id: uuid.UUID,
    unredacted: bool = False,
    ctx: TenantContext = Depends(perm("intelligence.transcript.view")),
) -> dict[str, Any]:
    return svc.transcript(ctx, call_id, unredacted=unredacted)


class ProcessIn(_Strict):
    idempotency_key: IdemKey
    retranscribe: bool = False


@router.post("/calls/{call_id}/process", status_code=status.HTTP_202_ACCEPTED)
def process(call_id: uuid.UUID, body: ProcessIn, ctx: TenantContext = Depends(perm("intelligence.process", True)),
            limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_process_user", str(ctx.user_id))
    return svc.process(
        ctx, call_id, reprocess=False, retranscribe=body.retranscribe, key=body.idempotency_key
    )


@router.post("/calls/{call_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
def reprocess(call_id: uuid.UUID, body: ProcessIn, ctx: TenantContext = Depends(perm("intelligence.process", True)),
              limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_process_user", str(ctx.user_id))
    return svc.process(
        ctx, call_id, reprocess=True, retranscribe=body.retranscribe, key=body.idempotency_key
    )


class SegmentIn(_Strict):
    speaker: Annotated[str, Field(max_length=16)] = "unknown"
    text: Annotated[str, Field(min_length=1, max_length=4000)]
    start_ms: Annotated[int, Field(ge=0)] | None = None
    end_ms: Annotated[int, Field(ge=0)] | None = None


class UploadIn(_Strict):
    text: Annotated[str, Field(max_length=200_000)] | None = None
    segments: Annotated[list[SegmentIn], Field(max_length=2000)] | None = None


@router.post("/calls/{call_id}/transcript", status_code=status.HTTP_201_CREATED)
def upload(call_id: uuid.UUID, body: UploadIn, ctx: TenantContext = Depends(perm("intelligence.process", True)),
           limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_process_user", str(ctx.user_id))
    return svc.upload_transcript(
        ctx, call_id, body.text, [s.model_dump() for s in body.segments] if body.segments else None
    )


@router.delete("/calls/{call_id}/data", status_code=status.HTTP_204_NO_CONTENT)
def delete_data(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("intelligence.settings.manage", True))
) -> None:
    svc.delete_call_data(ctx, call_id)


@router.get("/jobs")
def jobs(status_: Annotated[Literal[JOB_STATUSES] | None, Query(alias="status")] = None, offset: Annotated[int, Query(ge=0)] = 0,  # type: ignore[valid-type]
         limit: Annotated[int, Query(ge=1, le=100)] = 50, ctx: TenantContext = Depends(perm("intelligence.process"))) -> dict[str, Any]:  # fmt: skip
    return svc.jobs(ctx, status_, offset, limit)


@router.post("/jobs/{job_id}/cancel")
def cancel(
    job_id: uuid.UUID, ctx: TenantContext = Depends(perm("intelligence.process", True))
) -> dict[str, Any]:
    return svc.cancel_job(ctx, job_id)


# ------------------------------------------------------------------ search


@router.get("/search")
def search(q: Annotated[str, Query(min_length=2, max_length=200)], phrase: bool = False, transcripts: bool = True,
           offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=50)] = 20,
           ctx: TenantContext = Depends(perm("intelligence.view")), limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_search_user", str(ctx.user_id))
    return svc.search(ctx, q, phrase=phrase, in_transcripts=transcripts, offset=offset, limit=limit)


# ------------------------------------------------------------------ taxonomy


class CategoryIn(_Strict):
    category_type: Literal[CATEGORY_TYPES] | None = None  # type: ignore[valid-type]
    code: Code | None = None
    label: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    description: Annotated[str, Field(max_length=300)] | None = None
    keywords: Annotated[list[Annotated[str, Field(max_length=60)]], Field(max_length=40)] | None = (
        None
    )
    enabled: bool | None = None


@router.get("/categories")
def categories(ctx: TenantContext = Depends(perm("intelligence.view"))) -> dict[str, Any]:
    return {"items": svc.categories(ctx)}


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def create_category(body: CategoryIn, ctx: TenantContext = Depends(perm("intelligence.taxonomy.manage", True)),
                    limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_write_user", str(ctx.user_id))
    if not body.category_type or not body.code or not body.label:
        from app.core.errors import AppError

        raise AppError("Type, code and label are required.", code="invalid_category")
    return svc.save_category(ctx, None, body.model_dump())


@router.patch("/categories/{category_id}")
def update_category(category_id: uuid.UUID, body: CategoryIn, ctx: TenantContext = Depends(perm("intelligence.taxonomy.manage", True)),
                    limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_write_user", str(ctx.user_id))
    return svc.save_category(
        ctx, category_id, body.model_dump(exclude={"category_type", "code"}, exclude_none=True)
    )


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: uuid.UUID, ctx: TenantContext = Depends(perm("intelligence.taxonomy.manage", True))
) -> None:
    svc.delete_category(ctx, category_id)


# ------------------------------------------------------------------ scorecards


class CriterionIn(_Strict):
    code: Code
    label: Annotated[str, Field(min_length=1, max_length=80)]
    description: Annotated[str, Field(min_length=5, max_length=500)]
    weight: Annotated[int, Field(ge=1, le=100)] = 10
    score_type: Literal["binary", "scale"] = "binary"
    scale_max: Annotated[int, Field(ge=2, le=10)] = 5
    required: bool = False
    evidence_required: bool = True
    na_allowed: bool = True


class ScopeIn(_Strict):
    directions: list[Literal["inbound", "outbound"]] = []
    channels: list[Literal["inbound", "conference", "phone_bridge", "softphone", "ai_voice"]] = []
    queue_ids: Annotated[list[uuid.UUID], Field(max_length=50)] = []


class ScorecardIn(_Strict):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    description: Annotated[str, Field(max_length=300)] | None = None
    scope: ScopeIn = ScopeIn()
    pass_threshold: Annotated[int, Field(ge=0, le=100)] = 70
    ai_drafts: bool = True
    enabled: bool = True
    criteria: Annotated[list[CriterionIn], Field(min_length=1, max_length=30)]


@router.get("/scorecards")
def scorecards(ctx: TenantContext = Depends(perm("intelligence.view"))) -> dict[str, Any]:
    return {"items": svc.scorecards(ctx)}


@router.post("/scorecards", status_code=status.HTTP_201_CREATED)
def create_scorecard(
    body: ScorecardIn, ctx: TenantContext = Depends(perm("intelligence.scorecards.manage", True))
) -> dict[str, Any]:
    return svc.save_scorecard(ctx, None, body.model_dump(mode="json"))


@router.put("/scorecards/{scorecard_id}")
def update_scorecard(
    scorecard_id: uuid.UUID,
    body: ScorecardIn,
    ctx: TenantContext = Depends(perm("intelligence.scorecards.manage", True)),
) -> dict[str, Any]:
    return svc.save_scorecard(ctx, scorecard_id, body.model_dump(mode="json"))


# ------------------------------------------------------------------ reviews


@router.get("/reviews")
def reviews(status_: Annotated[Literal["ai_draft", "in_review", "submitted", "reopened"] | None, Query(alias="status")] = None,
            offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 25,
            ctx: TenantContext = Depends(perm("intelligence.view"))) -> dict[str, Any]:  # fmt: skip
    return svc.reviews(ctx, status_, offset, limit)


class StartReviewIn(_Strict):
    scorecard_id: uuid.UUID


@router.post("/calls/{call_id}/review", status_code=status.HTTP_201_CREATED)
def start_review(
    call_id: uuid.UUID,
    body: StartReviewIn,
    ctx: TenantContext = Depends(perm("intelligence.review", True)),
) -> dict[str, Any]:
    return svc.start_review(ctx, call_id, body.scorecard_id)


class ItemIn(_Strict):
    code: Code
    applicable: bool = True
    score: Annotated[float, Field(ge=0, le=10)] | None = None
    segment_ids: Annotated[list[uuid.UUID], Field(max_length=20)] = []
    comment: Annotated[str, Field(max_length=1000)] | None = None


class ReviewIn(_Strict):
    items: Annotated[list[ItemIn], Field(max_length=30)]
    comments: Annotated[str, Field(max_length=2000)] | None = None


@router.patch("/reviews/{review_id}")
def save_review(review_id: uuid.UUID, body: ReviewIn, ctx: TenantContext = Depends(perm("intelligence.review", True)),
                limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_write_user", str(ctx.user_id))
    return svc.save_review(
        ctx, review_id, [i.model_dump(mode="json") for i in body.items], body.comments, submit=False
    )


@router.post("/reviews/{review_id}/submit")
def submit_review(review_id: uuid.UUID, body: ReviewIn, ctx: TenantContext = Depends(perm("intelligence.review", True)),
                  limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_write_user", str(ctx.user_id))
    return svc.save_review(
        ctx, review_id, [i.model_dump(mode="json") for i in body.items], body.comments, submit=True
    )


class ReopenIn(_Strict):
    reason: Annotated[str, Field(min_length=3, max_length=300)]


@router.post("/reviews/{review_id}/reopen")
def reopen_review(
    review_id: uuid.UUID,
    body: ReopenIn,
    ctx: TenantContext = Depends(perm("intelligence.review", True)),
) -> dict[str, Any]:
    return svc.reopen_review(ctx, review_id, body.reason)


# ------------------------------------------------------------------ feedback


class FeedbackIn(_Strict):
    feedback_type: Literal[FEEDBACK_TYPES]  # type: ignore[valid-type]
    result_id: uuid.UUID | None = None
    label_id: uuid.UUID | None = None
    verdict: Literal["confirmed", "rejected"] | None = None
    add_category_id: uuid.UUID | None = None
    segment_ids: Annotated[list[uuid.UUID], Field(max_length=20)] = []
    corrected_value: Any = None
    reason: Annotated[str, Field(max_length=500)] | None = None


@router.post("/calls/{call_id}/feedback", status_code=status.HTTP_201_CREATED)
def feedback(call_id: uuid.UUID, body: FeedbackIn, ctx: TenantContext = Depends(perm("intelligence.review", True)),
             limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("intelligence_write_user", str(ctx.user_id))
    return svc.feedback(ctx, call_id, body.model_dump(mode="json"))


# ------------------------------------------------------------------ coaching + settings


@router.get("/coaching")
def coaching(
    days: Annotated[int, Query(ge=7, le=365)] = 30,
    ctx: TenantContext = Depends(perm("intelligence.coaching.view")),
) -> dict[str, Any]:
    return svc.coaching(ctx, days=days)


@router.get("/coaching/agent/{user_id}")
def coaching_agent(user_id: uuid.UUID, days: Annotated[int, Query(ge=7, le=365)] = 30,
                   ctx: TenantContext = Depends(perm("intelligence.coaching.view"))) -> dict[str, Any]:  # fmt: skip
    return svc.coaching(ctx, days=days, agent_id=user_id)


@router.get("/coaching/team/{team_id}")
def coaching_team(team_id: uuid.UUID, days: Annotated[int, Query(ge=7, le=365)] = 30,
                  ctx: TenantContext = Depends(perm("intelligence.coaching.view"))) -> dict[str, Any]:  # fmt: skip
    return svc.coaching(ctx, days=days, team_id=team_id)


class PatternIn(_Strict):
    label: Annotated[str, Field(min_length=1, max_length=20)]
    pattern: Annotated[str, Field(min_length=1, max_length=200)]


class SettingsIn(_Strict):
    version: int
    auto_process: bool | None = None
    ai_enabled: bool | None = None
    ai_model: Literal["claude-opus-5-5", "claude-haiku-5-5"] | None = None
    sentiment_enabled: bool | None = None
    transcription_enabled: bool | None = None
    redact_phone: bool | None = None
    redact_email: bool | None = None
    redact_payment: bool | None = None
    redact_gov_id: bool | None = None
    custom_patterns: Annotated[list[PatternIn], Field(max_length=20)] | None = None
    store_original: bool | None = None
    min_cohort: Annotated[int, Field(ge=1, le=100)] | None = None
    retention_days: Annotated[int, Field(ge=7, le=3650)] | None = None


@router.get("/settings")
def get_settings(ctx: TenantContext = Depends(perm("intelligence.view"))) -> dict[str, Any]:
    return svc.get_settings(ctx)


@router.put("/settings")
def put_settings(
    body: SettingsIn, ctx: TenantContext = Depends(perm("intelligence.settings.manage", True))
) -> dict[str, Any]:
    data = body.model_dump(exclude={"version"}, exclude_none=True)
    return svc.update_settings(ctx, data, body.version)
