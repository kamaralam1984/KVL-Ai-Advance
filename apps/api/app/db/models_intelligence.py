# ruff: noqa: E501
"""Phase 16 — Call Intelligence (ADR-1601). Tenant-owned, RLS on every table.

Calls stay in `telephony_calls` (Phase 6). This module adds the processing jobs, the
versioned transcript (segments keep the redacted text separate from the original),
versioned AI results with evidence references, a configurable taxonomy, labels (AI,
keyword rule or human), quality scorecards and reviews (AI draft and human score stored
separately) and feedback/corrections that never overwrite the original AI output.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

__all__ = ["CallIntelligenceCategory", "CallIntelligenceFeedback", "CallIntelligenceJob", "CallIntelligenceLabel",
           "CallIntelligenceResult", "CallQualityReview", "CallQualityReviewItem", "CallTranscript", "IntelligenceSettings",
           "QualityScorecard", "QualityScorecardCriterion", "TranscriptSegment"]  # fmt: skip

JOB_STATUSES = ("pending", "queued", "processing", "transcription_pending", "transcribing", "analysis_pending", "analyzing",
                "review_required", "completed", "partial", "failed", "cancelled")  # fmt: skip
ACTIVE_JOB = ("pending", "queued", "processing", "transcribing", "analyzing")
JOB_STAGES = ("transcript", "redaction", "analysis", "quality", "done")
TRANSCRIPT_SOURCES = ("voice_session", "recording_stt", "upload")
RESULT_TYPES = ("summary", "classification", "signals", "quality")
CATEGORY_TYPES = (
    "topic",
    "intent",
    "objection",
    "issue",
    "product",
    "resolution",
    "follow_up_reason",
)
LABEL_SOURCES = ("ai", "rule", "human")
REVIEW_STATES = ("unreviewed", "confirmed", "rejected")
SCORE_TYPES = ("binary", "scale")
FEEDBACK_TYPES = ("summary_correction", "label_correction", "signal_review", "evidence_incorrect", "transcript_correction", "general")  # fmt: skip


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )


def _user() -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


def _tfk(
    cols: list[str], target: str, name: str, ondelete: str = "CASCADE"
) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        cols, [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete, name=name
    )


def _uq(table: str) -> UniqueConstraint:
    return UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id_id")


class IntelligenceSettings(TimestampMixin, Base):
    __tablename__ = "intelligence_settings"
    __table_args__ = (CheckConstraint("retention_days BETWEEN 7 AND 3650", name="retention_valid"),
                      CheckConstraint("min_cohort BETWEEN 1 AND 100", name="cohort_valid"),
                      CheckConstraint("ai_model IN ('claude-opus-5-5', 'claude-haiku-5-5')", name="model_valid"))  # fmt: skip
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    # Analyse completed calls automatically (otherwise only on request).
    auto_process: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    # AI features (summary, classification, signals, AI scorecards). Off = keyword rules only.
    ai_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    ai_model: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default="claude-opus-5-5"
    )
    sentiment_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    # Speech-to-text of call-center recordings (provider cost; needs recording on).
    transcription_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Redaction rules (applied before storage of the searchable text and before AI).
    redact_phone: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    redact_email: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    redact_payment: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    redact_gov_id: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    custom_patterns: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    # Keep the original (unredacted) text, readable only with intelligence.transcript.unredacted.
    store_original: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Aggregates for fewer reviewed calls than this are not shown per agent.
    min_cohort: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("5"))
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("365"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    updated_by: Mapped[uuid.UUID | None] = _user()


class CallIntelligenceJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_intelligence_jobs"
    __table_args__ = (
        _uq("call_intelligence_jobs"),
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_intel_jobs_call"),
        CheckConstraint(_in("status", JOB_STATUSES), name="status_valid"),
        CheckConstraint(_in("stage", JOB_STAGES), name="stage_valid"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_intel_jobs_idem"),
        # One active job per call: reprocessing never runs twice at once.
        Index(
            "uq_intel_jobs_active",
            "tenant_id",
            "call_id",
            unique=True,
            postgresql_where=text(
                "status IN ('pending', 'queued', 'processing', 'transcribing', 'analyzing')"
            ),
        ),
        Index("ix_intel_jobs_due", "status", "next_attempt_at"),
        Index("ix_intel_jobs_call", "tenant_id", "call_id", "created_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    job_type: Mapped[str] = mapped_column(String(12), nullable=False, server_default="process")
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
    stage: Mapped[str] = mapped_column(String(12), nullable=False, server_default="transcript")
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("3"))
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message_safe: Mapped[str | None] = mapped_column(String(300))
    # What each stage did: {"transcript": "voice_session", "analysis": "skipped: AI not configured", ...}
    stage_log: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    processing_version: Mapped[str] = mapped_column(String(20), nullable=False)
    requested_by: Mapped[uuid.UUID | None] = _user()


class CallTranscript(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_transcripts"
    __table_args__ = (
        _uq("call_transcripts"),
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_call_transcripts_call"),
        CheckConstraint(_in("source", TRANSCRIPT_SOURCES), name="source_valid"),
        CheckConstraint(_in("status", ("completed", "partial", "failed")), name="status_valid"),
        UniqueConstraint("tenant_id", "call_id", "version", name="uq_call_transcripts_version"),
        Index(
            "uq_call_transcripts_current",
            "tenant_id",
            "call_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    language: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="completed")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    provider: Mapped[str | None] = mapped_column(String(40))
    provider_reference: Mapped[str | None] = mapped_column(String(100))
    # Only what the source actually provides (confidence, diarization, missing segments).
    transcript_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    redaction_version: Mapped[str | None] = mapped_column(String(20))
    created_by: Mapped[uuid.UUID | None] = _user()


class TranscriptSegment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        _tfk(
            ["tenant_id", "transcript_id"], "call_transcripts", "fk_transcript_segments_transcript"
        ),
        UniqueConstraint("transcript_id", "segment_index", name="uq_transcript_segments_index"),
        Index("ix_transcript_segments_search", "search", postgresql_using="gin"),
        Index("ix_transcript_segments_tenant", "tenant_id", "transcript_id"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    transcript_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    # agent | customer | ai | speaker_1.. | unknown — never guessed from diarization alone.
    speaker_label: Mapped[str] = mapped_column(String(16), nullable=False, server_default="unknown")
    start_ms: Mapped[int | None] = mapped_column(Integer)
    end_ms: Mapped[int | None] = mapped_column(Integer)
    original_text: Mapped[str | None] = mapped_column(
        "text", Text
    )  # original; kept only when the policy allows
    redacted_text: Mapped[str] = mapped_column(Text, nullable=False)
    segment_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    # Full-text search over the REDACTED text only ('simple': mixed Hindi/English).
    search: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', redacted_text)", persisted=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CallIntelligenceResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_intelligence_results"
    __table_args__ = (
        _uq("call_intelligence_results"),
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_intel_results_call"),
        CheckConstraint(_in("result_type", RESULT_TYPES), name="type_valid"),
        CheckConstraint(
            _in("status", ("completed", "partial", "failed", "review_required")),
            name="status_valid",
        ),
        UniqueConstraint(
            "tenant_id", "call_id", "result_type", "result_version", name="uq_intel_results_version"
        ),
        Index(
            "uq_intel_results_current",
            "tenant_id",
            "call_id",
            "result_type",
            unique=True,
            postgresql_where=text("is_current"),
        ),
        Index("ix_intel_results_search", "search", postgresql_using="gin"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    transcript_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    result_type: Mapped[str] = mapped_column(String(16), nullable=False)
    result_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    model_provider: Mapped[str | None] = mapped_column(String(40))
    model_name: Mapped[str | None] = mapped_column(String(60))
    configuration_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="completed")
    result_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    evidence_refs: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    summary_text: Mapped[str | None] = mapped_column(Text)
    search: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', coalesce(summary_text, ''))", persisted=True)
    )


class CallIntelligenceCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_intelligence_categories"
    __table_args__ = (
        _uq("call_intelligence_categories"),
        CheckConstraint(_in("category_type", CATEGORY_TYPES), name="type_valid"),
        Index(
            "uq_intel_categories_code",
            "tenant_id",
            "category_type",
            "code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    category_type: Mapped[str] = mapped_column(String(20), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(300))
    # Deterministic keyword rule (works without AI): any phrase found → label with evidence.
    keywords: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CallIntelligenceLabel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_intelligence_labels"
    __table_args__ = (
        _uq("call_intelligence_labels"),
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_intel_labels_call"),
        _tfk(
            ["tenant_id", "category_id"], "call_intelligence_categories", "fk_intel_labels_category"
        ),
        CheckConstraint(_in("source", LABEL_SOURCES), name="source_valid"),
        CheckConstraint(_in("review_status", REVIEW_STATES), name="review_valid"),
        Index("ix_intel_labels_call", "tenant_id", "call_id", "active"),
        Index("ix_intel_labels_category", "tenant_id", "category_id", "active"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    result_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    # Described, not calibrated: e.g. {"basis": "keyword", "matched": ["price"]} or the model's stated certainty.
    confidence_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    review_status: Mapped[str] = mapped_column(
        String(12), nullable=False, server_default="unreviewed"
    )
    # False when a newer analysis replaced it (kept for history).
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    reviewed_by: Mapped[uuid.UUID | None] = _user()


class QualityScorecard(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "quality_scorecards"
    __table_args__ = (
        _uq("quality_scorecards"),
        CheckConstraint("pass_threshold BETWEEN 0 AND 100", name="threshold_valid"),
        Index(
            "uq_quality_scorecards_name",
            "tenant_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(300))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    # {"directions": ["inbound"], "channels": [...], "queue_ids": [...]} — empty = every call.
    scope_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    pass_threshold: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("70"))
    ai_drafts: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = _user()


class QualityScorecardCriterion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "quality_scorecard_criteria"
    __table_args__ = (
        _tfk(["tenant_id", "scorecard_id"], "quality_scorecards", "fk_quality_criteria_scorecard"),
        CheckConstraint(_in("score_type", SCORE_TYPES), name="score_type_valid"),
        CheckConstraint("weight BETWEEN 1 AND 100", name="weight_valid"),
        CheckConstraint("scale_max BETWEEN 2 AND 10", name="scale_valid"),
        UniqueConstraint("scorecard_id", "criterion_code", name="uq_quality_criteria_code"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    scorecard_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    criterion_code: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    weight: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("10"))
    score_type: Mapped[str] = mapped_column(String(8), nullable=False, server_default="binary")
    scale_max: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("5"))
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    evidence_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    na_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class CallQualityReview(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_quality_reviews"
    __table_args__ = (
        _uq("call_quality_reviews"),
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_quality_reviews_call"),
        _tfk(
            ["tenant_id", "scorecard_id"],
            "quality_scorecards",
            "fk_quality_reviews_scorecard",
            "RESTRICT",
        ),
        CheckConstraint(
            _in("status", ("ai_draft", "in_review", "submitted", "reopened")), name="status_valid"
        ),
        Index("uq_quality_reviews_call", "tenant_id", "call_id", "scorecard_id", unique=True),
        Index("ix_quality_reviews_status", "tenant_id", "status"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    scorecard_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    scorecard_version: Mapped[int] = mapped_column(Integer, nullable=False)
    # The criteria as they were when the review started (later scorecard edits don't change it).
    criteria_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    agent_user_id: Mapped[uuid.UUID | None] = _user()
    reviewer_user_id: Mapped[uuid.UUID | None] = _user()
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="ai_draft")
    ai_overall: Mapped[float | None] = mapped_column(Numeric(5, 1))
    overall_score: Mapped[float | None] = mapped_column(
        Numeric(5, 1)
    )  # human final (only after submit)
    passed: Mapped[bool | None] = mapped_column(Boolean)
    comments: Mapped[str | None] = mapped_column(String(2000))
    ai_model: Mapped[str | None] = mapped_column(String(60))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))


class CallQualityReviewItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_quality_review_items"
    __table_args__ = (
        _tfk(["tenant_id", "review_id"], "call_quality_reviews", "fk_quality_items_review"),
        CheckConstraint(_in("source", ("ai", "human")), name="source_valid"),
        UniqueConstraint("review_id", "criterion_code", "source", name="uq_quality_items"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    review_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    criterion_code: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    score: Mapped[float | None] = mapped_column(Numeric(5, 2))
    applicable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    insufficient_evidence: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    evidence_refs: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    comment: Mapped[str | None] = mapped_column(String(1000))


class CallIntelligenceFeedback(UUIDPrimaryKeyMixin, Base):
    """Corrections and feedback. The original AI output is never changed."""

    __tablename__ = "call_intelligence_feedback"
    __table_args__ = (
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_intel_feedback_call"),
        CheckConstraint(_in("feedback_type", FEEDBACK_TYPES), name="type_valid"),
        Index("ix_intel_feedback_call", "tenant_id", "call_id", "created_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    result_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    label_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    feedback_type: Mapped[str] = mapped_column(String(24), nullable=False)
    original_value: Mapped[Any] = mapped_column(JSONB)
    corrected_value: Mapped[Any] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(String(500))
    reviewer_user_id: Mapped[uuid.UUID | None] = _user()
    model_name: Mapped[str | None] = mapped_column(String(60))
    configuration_version: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
