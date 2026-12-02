# ruff: noqa: E501
"""Quality scorecards and reviews (spec §12).

Scoring: each applicable, scored criterion contributes weight * (score / max). The overall
is 100 * earned / possible over those criteria. N/A and "insufficient evidence" criteria
are excluded from both sides and listed, never silently counted as passed or failed.
A review passes when the overall reaches the scorecard threshold AND every required
criterion is applicable and met (score > 0). The AI draft and the human score are stored
separately; only a human submit sets the final score.
"""

from __future__ import annotations

import uuid
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.models_intelligence import QualityScorecard, QualityScorecardCriterion
from app.db.models_telephony import TelephonyCall

# (code, label, description, weight, score_type, required)
STARTER: Final = (
    (
        "greeting",
        "Greeting and introduction",
        "The agent greets the customer and says who they are and which company they represent.",
        10,
        "binary",
        False,
    ),
    (
        "verification",
        "Verification",
        "Where account details are discussed, the agent verifies the customer before sharing them. N/A if no account data is involved.",
        10,
        "binary",
        False,
    ),
    (
        "discovery",
        "Needs discovery",
        "The agent asks questions to understand what the customer needs.",
        15,
        "scale",
        False,
    ),
    (
        "accuracy",
        "Information accuracy",
        "Product, price and policy information given is consistent and not contradicted later in the call.",
        15,
        "binary",
        False,
    ),
    (
        "clarity",
        "Communication clarity",
        "The agent explains clearly and checks the customer understood.",
        10,
        "scale",
        False,
    ),
    (
        "listening",
        "Listening and response",
        "The agent responds to what the customer actually said, without talking over them.",
        10,
        "scale",
        False,
    ),
    (
        "compliance",
        "Policy compliance",
        "No pressure tactics, false urgency or promises outside policy.",
        10,
        "binary",
        True,
    ),
    (
        "disclosure",
        "Consent and disclosure",
        "Required disclosures (e.g. recording) are given; the customer's opt-out is respected.",
        10,
        "binary",
        True,
    ),
    (
        "next_steps",
        "Resolution / next steps",
        "The call ends with a clear resolution or agreed next step.",
        10,
        "binary",
        False,
    ),
    (
        "conduct",
        "Professional conduct",
        "Polite, respectful, no inappropriate language.",
        10,
        "binary",
        True,
    ),
)


def seed(db: Session, tenant_id: uuid.UUID) -> None:
    if db.scalar(
        select(QualityScorecard.id).where(QualityScorecard.tenant_id == tenant_id).limit(1)
    ):
        return
    sc = QualityScorecard(tenant_id=tenant_id, name="Standard call quality", description="Starter scorecard — edit it to match your business.",
                          version=1, scope_config={}, pass_threshold=70, ai_drafts=True, enabled=True)  # fmt: skip
    db.add(sc)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return
    for i, (code, label, desc, w, st, req) in enumerate(STARTER):
        db.add(QualityScorecardCriterion(tenant_id=tenant_id, scorecard_id=sc.id, criterion_code=code, label=label, description=desc, weight=w,
                                         score_type=st, scale_max=5, required=req, evidence_required=True, na_allowed=not req, position=i))  # fmt: skip
    db.flush()


def criteria(db: Session, sc: QualityScorecard) -> list[QualityScorecardCriterion]:
    return list(db.scalars(select(QualityScorecardCriterion).where(QualityScorecardCriterion.tenant_id == sc.tenant_id,
                                                                   QualityScorecardCriterion.scorecard_id == sc.id)
                           .order_by(QualityScorecardCriterion.position, QualityScorecardCriterion.criterion_code)))  # fmt: skip


def snapshot(rows: list[QualityScorecardCriterion]) -> list[dict[str, Any]]:
    return [{"code": c.criterion_code, "label": c.label, "description": c.description, "weight": c.weight, "score_type": c.score_type,
             "scale_max": c.scale_max, "required": c.required, "evidence_required": c.evidence_required, "na_allowed": c.na_allowed}
            for c in rows]  # fmt: skip


def applies(sc: QualityScorecard, call: TelephonyCall, queue_id: uuid.UUID | None) -> bool:
    s = sc.scope_config or {}
    if s.get("directions") and call.direction not in s["directions"]:
        return False
    if s.get("channels") and call.channel not in s["channels"]:
        return False
    return not (s.get("queue_ids") and (queue_id is None or str(queue_id) not in s["queue_ids"]))


def score(
    snap: list[dict[str, Any]], items: list[dict[str, Any]], threshold: int
) -> dict[str, Any]:
    by = {i["code"]: i for i in items}
    earned = possible = 0.0
    excluded: list[str] = []
    required_failed: list[str] = []
    for c in snap:
        it = by.get(c["code"])
        top = 1 if c["score_type"] == "binary" else c["scale_max"]
        if (
            it is None
            or not it.get("applicable", True)
            or it.get("insufficient_evidence")
            or it.get("score") is None
        ):
            excluded.append(c["code"])
            if c["required"]:
                required_failed.append(c["code"])
            continue
        earned += c["weight"] * float(it["score"]) / top
        possible += c["weight"]
        if c["required"] and float(it["score"]) <= 0:
            required_failed.append(c["code"])
    overall = round(100 * earned / possible, 1) if possible else None
    return {"overall": overall, "excluded": excluded, "required_failed": required_failed,
            "passed": None if overall is None else (overall >= threshold and not required_failed)}  # fmt: skip


def validate_human(snap: list[dict[str, Any]], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by = {c["code"]: c for c in snap}
    seen: dict[str, dict[str, Any]] = {}
    for it in items:
        c = by.get(it["code"])
        if c is None:
            raise AppError(f"Unknown criterion {it['code']!r}.", code="invalid_review")
        applicable = bool(it.get("applicable", True))
        if not applicable and not c["na_allowed"]:
            raise AppError(f"“{c['label']}” cannot be N/A.", code="invalid_review")
        val = it.get("score")
        top = 1 if c["score_type"] == "binary" else c["scale_max"]
        if applicable:
            if val is None:
                raise AppError(f"Score “{c['label']}” (or mark it N/A).", code="invalid_review")
            if not (0 <= float(val) <= top) or float(val) != int(float(val)):
                raise AppError(
                    f"“{c['label']}” takes a whole number from 0 to {top}.", code="invalid_review"
                )
        seen[c["code"]] = {"code": c["code"], "applicable": applicable, "insufficient_evidence": False,
                           "score": float(val) if applicable and val is not None else None,
                           "segment_ids": [str(x) for x in it.get("segment_ids") or []][:20],
                           "comment": (it.get("comment") or "").strip()[:1000] or None}  # fmt: skip
    missing = [c["label"] for c in snap if c["code"] not in seen]
    if missing:
        raise AppError(
            "Score every criterion: " + ", ".join(missing[:5]) + ".", code="invalid_review"
        )
    return list(seen.values())
