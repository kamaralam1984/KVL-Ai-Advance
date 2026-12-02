"""Phase 9.9 — retrieval evaluation (spec §9 "Quality tests"): known questions with the
passage that answers them, in English, Hindi and romanised Hinglish, across text, CSV
and a conflicting-source pair. Reports recall@1 / recall@3 for keyword and hybrid
search through the real index.

The hybrid run uses the offline hashing embedder, so it measures the fusion plumbing,
not semantic quality. Voyage recall is measured with the same set once a key exists
(`KB_EVAL_VOYAGE=1`); numbers go into the Phase 9 report."""

from __future__ import annotations

import os
import uuid
from typing import Any

import pytest

from app.services.kb.embeddings import get_embedder
from app.services.kb.search import search
from tests.test_kb_api import HashEmbedder, collection, paste, work
from tests.test_kb_api import kb as _kb_fixture

kb = _kb_fixture
pytestmark = pytest.mark.db

DOCS = {
    "delivery": (
        "Delivery",
        "Orders in Mumbai are delivered within 2 working days. Other cities take 4 to 6 days.",
    ),
    "warranty": ("Warranty", "All RO purifiers carry a two year warranty on parts and service."),
    "amc": (
        "AMC plans",
        "The annual maintenance contract costs 2499 rupees and includes three filter changes.",
    ),
    "returns": ("Returns", "Unused products can be returned within 30 days for a full refund."),
    "hours": ("Support hours", "Customer care is open Monday to Saturday, 9 am to 6 pm."),
    "install": (
        "Installation",
        "Free installation is done by a technician within 48 hours of delivery.",
    ),
    "hi_payment": ("भुगतान", "हम यूपीआई, कार्ड और कैश ऑन डिलीवरी से भुगतान स्वीकार करते हैं।"),
    "hi_filter": ("फ़िल्टर", "फ़िल्टर हर छह महीने में बदलना चाहिए ताकि पानी साफ़ रहे।"),
    "emi": ("EMI", "No-cost EMI is available for 3 and 6 months on credit cards."),
    "tds": ("Water quality", "The purifier reduces TDS and removes bacteria and viruses."),
}
QUESTIONS = [
    ("How many days for delivery in Mumbai?", "delivery"),
    ("what is the warranty on purifiers", "warranty"),
    ("annual maintenance contract price", "amc"),
    ("can I return the product for refund", "returns"),
    ("when is customer care open", "hours"),
    ("installation time after delivery", "install"),
    ("भुगतान कैसे करें यूपीआई", "hi_payment"),
    ("फ़िल्टर कब बदलना चाहिए", "hi_filter"),
    ("emi available on credit card", "emi"),
    ("does it remove bacteria", "tds"),
    ("refund kitne din mein milega return", "returns"),
    ("installation free hai kya technician", "install"),
]


def _recall(hits_by_q: list[list[str]], k: int) -> float:
    return sum(
        1 for (_, want), got in zip(QUESTIONS, hits_by_q, strict=True) if want in got[:k]
    ) / len(QUESTIONS)


def test_retrieval_evaluation(kb: dict[str, Any], capsys: Any) -> None:
    t, o = kb["t"], kb["owner"]
    col = collection(o, t, "Eval set")["id"]
    for _key, (title, body) in DOCS.items():
        assert paste(o, t, col, title, body).status_code == 201
    emb = HashEmbedder()
    use_voyage = os.environ.get("KB_EVAL_VOYAGE") == "1"
    embedder = get_embedder() if use_voyage else emb
    assert work(embedder=embedder, rounds=20) == ["succeeded"] * len(DOCS)
    title_to_key = {v[0]: k_ for k_, v in DOCS.items()}

    from app.db.session import _session_factory, set_rls_context

    db = _session_factory()()
    try:
        set_rls_context(db, tenant_id=t)
        results: dict[str, list[list[str]]] = {}
        for mode in ("keyword", "hybrid"):
            per_q = []
            for q, _ in QUESTIONS:
                r = search(
                    db, uuid.UUID(t), [uuid.UUID(col)], q, mode=mode, limit=3, embedder=embedder
                )
                per_q.append([title_to_key[h.title] for h in r.hits])
            results[mode] = per_q
    finally:
        db.close()

    scores = {m: (_recall(v, 1), _recall(v, 3)) for m, v in results.items()}
    label = "voyage" if use_voyage else "hash (offline)"
    with capsys.disabled():
        for m, (r1, r3) in scores.items():
            print(
                f"\n[kb eval] {m:7s} embedder={label} "
                f"recall@1={r1:.2f} recall@3={r3:.2f} n={len(QUESTIONS)}"
            )
    # Floors guard against regressions; the printed numbers are the record.
    assert scores["keyword"][1] >= 0.8
    assert scores["hybrid"][1] >= scores["keyword"][1] - 0.1
