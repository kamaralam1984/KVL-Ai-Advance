"""Starter taxonomy (spec §10) and the deterministic keyword rule.

The starter categories are examples a tenant edits or disables; nothing here is a
universal truth. Keyword rules work without any AI: a label is added when one of the
category's phrases appears in the redacted transcript, with those segments as evidence.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from typing import Final

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models_intelligence import CallIntelligenceCategory, TranscriptSegment

# (type, code, label, description, keywords (English + Hindi/Hinglish))
STARTER: Final = (
    (
        "topic",
        "product_info",
        "Product information",
        "Questions about what the product or service does.",
        ["features", "product", "kaise kaam", "details"],
    ),
    (
        "topic",
        "pricing",
        "Pricing",
        "Price, plans, discounts or cost.",
        ["price", "pricing", "cost", "discount", "kitna", "kimat", "keemat", "rupees", "fees"],
    ),
    (
        "topic",
        "onboarding",
        "Onboarding",
        "Getting started, setup or activation.",
        ["setup", "onboarding", "activate", "shuru"],
    ),
    (
        "topic",
        "support",
        "Support",
        "Help with a problem.",
        ["problem", "issue", "not working", "error", "dikkat", "samasya"],
    ),
    (
        "topic",
        "delivery",
        "Delivery",
        "Shipping, delivery dates or status.",
        ["delivery", "shipping", "courier", "dispatch"],
    ),
    (
        "topic",
        "billing",
        "Billing",
        "Invoices, payments, refunds.",
        ["invoice", "bill", "refund", "payment"],
    ),
    (
        "intent",
        "inquiry",
        "Inquiry",
        "Wants information.",
        ["want to know", "jaanna", "information", "batao", "bataiye"],
    ),
    (
        "intent",
        "purchase_interest",
        "Purchase interest",
        "Shows interest in buying.",
        ["buy", "purchase", "order", "lena hai", "kharid"],
    ),
    (
        "intent",
        "support_request",
        "Support request",
        "Asks for help with an existing product.",
        ["help", "madad", "fix"],
    ),
    (
        "intent",
        "cancellation",
        "Cancellation",
        "Wants to cancel or stop.",
        ["cancel", "band karo", "stop the service"],
    ),
    (
        "intent",
        "complaint",
        "Complaint",
        "Expresses a complaint.",
        ["complaint", "shikayat", "not happy", "bad service"],
    ),
    (
        "intent",
        "callback",
        "Callback",
        "Asks to be called back.",
        ["call back", "callback", "baad mein call", "later"],
    ),
    (
        "objection",
        "price",
        "Price",
        "Too expensive / budget.",
        ["too expensive", "mehenga", "mahanga", "budget", "costly"],
    ),
    (
        "objection",
        "timing",
        "Timing",
        "Not the right time.",
        ["not now", "abhi nahi", "next month", "busy"],
    ),
    (
        "objection",
        "trust",
        "Trust",
        "Doubts about the company or offer.",
        ["fraud", "scam", "trust", "bharosa"],
    ),
    (
        "objection",
        "product_fit",
        "Product fit",
        "Doesn't fit their need.",
        ["not needed", "zarurat nahi", "doesn't fit", "not useful"],
    ),
    (
        "objection",
        "decision_authority",
        "Decision authority",
        "Someone else decides.",
        ["ask my", "family se", "boss", "manager se puch"],
    ),
    (
        "objection",
        "competitor",
        "Competing option",
        "Uses or prefers another option.",
        ["already have", "pehle se", "competitor", "other company"],
    ),
)


def seed(db: Session, tenant_id: uuid.UUID) -> None:
    """Create the starter taxonomy once (no-op when the tenant has any category)."""
    if db.scalar(
        select(CallIntelligenceCategory.id)
        .where(CallIntelligenceCategory.tenant_id == tenant_id)
        .limit(1)
    ):
        return
    for ctype, code, label, desc, kw in STARTER:
        db.add(
            CallIntelligenceCategory(
                tenant_id=tenant_id,
                category_type=ctype,
                code=code,
                label=label,
                description=desc,
                keywords=kw,
            )
        )
    try:
        db.flush()
    except IntegrityError:  # seeded concurrently
        db.rollback()


def _phrase(kw: str) -> re.Pattern[str]:
    # Word-boundary match for ASCII words; plain substring for other scripts.
    k = re.escape(kw.lower().strip())
    return re.compile(rf"(?<!\w){k}(?!\w)" if kw.isascii() else k)


def keyword_matches(
    categories: Iterable[CallIntelligenceCategory], segments: list[TranscriptSegment]
) -> dict[uuid.UUID, dict[str, list[str]]]:
    """category_id → {"segments": [segment ids], "matched": [phrases]} (customer and agent text)."""
    out: dict[uuid.UUID, dict[str, list[str]]] = {}
    lowered = [(s, s.redacted_text.lower()) for s in segments]
    for cat in categories:
        if not cat.enabled or cat.deleted_at is not None or not cat.keywords:
            continue
        hits: list[str] = []
        matched: list[str] = []
        for kw in cat.keywords:
            rx = _phrase(kw)
            for seg, low in lowered:
                if rx.search(low):
                    if str(seg.id) not in hits:
                        hits.append(str(seg.id))
                    if kw not in matched:
                        matched.append(kw)
        if hits:
            out[cat.id] = {"segments": hits[:10], "matched": matched}
    return out
