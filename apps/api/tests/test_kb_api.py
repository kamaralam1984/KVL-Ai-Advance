"""Phase 9.2-9.7 — knowledge base on PostgreSQL + pgvector (spec §3, §9): collections
and access, upload/paste validation, duplicates, the durable worker (stages, atomic
version swap, retries, dead letter, cancel), keyword / semantic / hybrid search with
anchors, archive & delete propagation, diagnostics permission and tenant isolation.

Embeddings use a deterministic hashing embedder (no network); the pgvector maths and
SQL are real."""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.kb import ingest
from app.services.kb.embeddings import EmbedderInfo, EmbeddingError
from tests.auth_helpers import csrf, invite_and_accept, signed_in, workspace_id
from tests.test_kb_extract import make_pdf

pytestmark = pytest.mark.db


class HashEmbedder:
    """Bag-of-words hashing into 1024 dims, L2-normalised: similar wording -> close
    vectors. Deterministic and offline."""

    def __init__(self, fail: EmbeddingError | None = None) -> None:
        self.fail = fail
        self.calls = 0

    def info(self) -> EmbedderInfo:
        return EmbedderInfo("test", "hash-1024", 1024)

    def embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        self.calls += 1
        if self.fail:
            raise self.fail
        out = []
        for t in texts:
            v = [0.0] * 1024
            for w in re.findall(r"\w+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 1024] += 1.0  # noqa: S324
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


@pytest.fixture
def kb(auth_env: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    from app.core.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("KB_STORAGE_DIR", str(tmp_path / "kb"))
    get_settings.cache_clear()
    app = create_app()
    names = ("owner", "manager", "agent", "viewer", "other")
    clients = {n: TestClient(app, client=(f"203.0.113.{60 + i}", 1)) for i, n in enumerate(names)}
    for c in clients.values():
        c.__enter__()
    try:
        for n in names:
            signed_in(clients[n], f"kb-{n}@example.com")
        t = workspace_id(clients["owner"], "KB Co", "kb-co")
        for role in ("manager", "agent", "viewer"):
            invite_and_accept(clients["owner"], clients[role], t, f"kb-{role}@example.com", role)
        other_t = workspace_id(clients["other"], "Other KB", "other-kb")
        yield {"t": t, "other_t": other_t, "storage": tmp_path / "kb", **clients}
    finally:
        for c in clients.values():
            c.__exit__(None, None, None)
        get_settings.cache_clear()


def k(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}/knowledge{path}"


def work(embedder: Any = None, rounds: int = 10) -> list[str]:
    """Drain the job queue the way the worker does (as the app DB role)."""
    from app.db.session import _session_factory

    statuses = []
    for _ in range(rounds):
        st = ingest.run_once(_session_factory(), embedder=embedder)
        if st is None:
            break
        statuses.append(st)
    return statuses


def collection(c: TestClient, t: str, name: str, **kw: Any) -> dict[str, Any]:
    res = c.post(k(t, "/collections"), json={"name": name, **kw}, headers=csrf(c))
    assert res.status_code == 201, res.text
    return res.json()  # type: ignore[no-any-return]


def paste(c: TestClient, t: str, col: str, title: str, body: str, **kw: Any) -> Any:
    return c.post(
        k(t, "/documents/text"),
        json={"collection_id": col, "title": title, "text": body, **kw},
        headers=csrf(c),
    )


def search(c: TestClient, t: str, q: str, **kw: Any) -> dict[str, Any]:
    res = c.post(k(t, "/search"), json={"query": q, **kw}, headers=csrf(c))
    assert res.status_code == 200, res.text
    return res.json()  # type: ignore[no-any-return]


FAQ = (
    "Delivery\n\nOrders are delivered within 2 working days in Mumbai.\n\n"
    "Warranty\n\nAll water purifiers carry a two year warranty on parts."
)


def test_collections_access_and_governance(kb: dict[str, Any]) -> None:
    t, o, m, a, v = kb["t"], kb["owner"], kb["manager"], kb["agent"], kb["viewer"]
    open_ = collection(o, t, "Product FAQ", language="multi")
    assert (
        o.post(k(t, "/collections"), json={"name": "product faq"}, headers=csrf(o)).json()["error"][
            "code"
        ]
        == "kb_collection_exists"
    )
    assert a.post(k(t, "/collections"), json={"name": "Agents"}, headers=csrf(a)).status_code == 403
    assert v.get(k(t, "/collections")).status_code == 403  # viewers have no kb.view
    secret = collection(m, t, "Pricing internal", access="restricted")
    assert [c["name"] for c in a.get(k(t, "/collections")).json()] == ["Product FAQ"]
    assert a.get(k(t, f"/collections/{secret['id']}")).status_code == 404  # existence hidden
    agent_id = a.get("/api/v1/auth/me").json()["user"]["id"]
    res = o.put(
        k(t, f"/collections/{secret['id']}/members"), json={"user_ids": [agent_id]}, headers=csrf(o)
    )
    assert res.json()["member_ids"] == [agent_id]
    assert {c["name"] for c in a.get(k(t, "/collections")).json()} == {
        "Product FAQ",
        "Pricing internal",
    }
    stranger = o.put(
        k(t, f"/collections/{secret['id']}/members"),
        json={"user_ids": [str(uuid.uuid4())]},
        headers=csrf(o),
    )
    assert stranger.json()["error"]["code"] == "invalid_collection_member"

    assert (
        o.delete(k(t, f"/collections/{open_['id']}"), headers=csrf(o)).json()["error"]["code"]
        == "kb_collection_active"
    )
    assert (
        o.post(k(t, f"/collections/{open_['id']}/archive"), headers=csrf(o)).json()["status"]
        == "archived"
    )
    assert o.get(k(t, "/collections?status=archived")).json()[0]["id"] == open_["id"]
    assert o.delete(k(t, f"/collections/{open_['id']}"), headers=csrf(o)).status_code == 204


def test_ingest_search_preview_and_versions(kb: dict[str, Any], db_session: Session) -> None:
    t, o, a = kb["t"], kb["owner"], kb["agent"]
    col = collection(o, t, "FAQ")["id"]
    created = paste(o, t, col, "Customer FAQ", FAQ, tags=["Support"], priority=70)
    assert created.status_code == 201, created.text
    doc = created.json()["document"]
    assert doc["status"] == "queued" and doc["has_searchable_version"] is False
    assert search(o, t, "warranty")["hits"] == []  # nothing searchable before processing

    assert work() == ["succeeded"]
    detail = o.get(k(t, f"/documents/{doc['id']}")).json()
    assert detail["document"]["status"] == "ready" and detail["document"]["tags"] == ["support"]
    v1 = detail["versions"][0]
    assert v1["current"] and v1["status"] == "ready" and v1["chunk_count"] >= 1
    assert v1["extraction"]["embedding"] == "skipped_no_key" and v1["processing_version"] == "x1+c1"
    stages = detail["jobs"][0]["stage_timestamps"]
    # JSONB does not keep key order: order the stages by when they happened.
    assert sorted(stages, key=lambda s: stages[s]) == [
        "extracting",
        "normalizing",
        "chunking",
        "embedding",
        "indexing",
        "ready",
    ]

    r = search(a, t, "warranty purifier")  # agents can search shared collections
    assert (
        r["degraded_reason"]
        and "keyword" in r["degraded_reason"]
        and r["semantic_available"] is False
    )
    assert (
        r["hits"][0]["title"] == "Customer FAQ" and "two year warranty" in r["hits"][0]["snippet"]
    )
    assert o.get(k(t, f"/documents/{doc['id']}/preview")).json()["text"].count("warranty") >= 1

    # New version: the old one stays searchable until the new one is fully indexed.
    paste_v2 = "Warranty\n\nAll water purifiers now carry a five year warranty."
    added = o.post(
        k(t, f"/documents/{doc['id']}/versions"),
        files={"file": ("faq.txt", paste_v2.encode(), "text/plain")},
        headers=csrf(o),
    )
    assert added.json()["error"]["code"] == "kb_type_mismatch"  # pasted text vs .txt file
    upload = o.post(
        k(t, "/documents/upload"),
        files={"file": ("policy.txt", b"Returns accepted within 30 days.", "text/plain")},
        data={"collection_id": col},
        headers=csrf(o),
    ).json()["document"]
    work()
    v2 = o.post(
        k(t, f"/documents/{upload['id']}/versions"),
        files={
            "file": ("policy.txt", b"Returns accepted within 45 days of delivery.", "text/plain")
        },
        headers=csrf(o),
    )
    assert v2.status_code == 201
    assert search(o, t, "30 days")["hits"]  # still the old version
    work()
    assert not search(o, t, '"30 days"')["hits"] and search(o, t, '"45 days"')["hits"]
    versions = o.get(k(t, f"/documents/{upload['id']}")).json()["versions"]
    assert [x["status"] for x in versions] == ["ready", "superseded"] and versions[0]["current"]
    chunks_of_old = db_session.execute(
        text("SELECT count(*) FROM kb_chunks WHERE version_id = :v"), {"v": versions[1]["id"]}
    ).scalar()
    assert chunks_of_old == 0  # superseded vectors are dropped (file kept for rollback)


def test_pdf_anchors_duplicates_and_scanned_failure(kb: dict[str, Any]) -> None:
    t, o = kb["t"], kb["owner"]
    col = collection(o, t, "Manuals")["id"]
    pdf = make_pdf(["Filter replacement every six months.", "Service hotline open nine to six."])
    up = lambda name, data, **d: o.post(  # noqa: E731
        k(t, "/documents/upload"), files={"file": (name, data, "application/pdf")},
        data={"collection_id": col, **d}, headers=csrf(o),
    )  # fmt: skip
    first = up("manual.pdf", pdf)
    assert first.status_code == 201
    dup = up("copy.pdf", pdf)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "kb_duplicate"
    assert dup.json()["error"]["details"]["documents"][0]["id"] == first.json()["document"]["id"]
    assert up("copy.pdf", pdf, allow_duplicate="true").status_code == 201
    work()
    hit = search(o, t, "hotline")["hits"][0]
    assert hit["anchor"] == "p.2"

    scanned = up("scan.pdf", make_pdf(["", ""]))
    assert work() == ["failed"]  # permanent: no retry for extraction problems
    d = o.get(k(t, f"/documents/{scanned.json()['document']['id']}")).json()
    assert d["document"]["status"] == "failed" and "OCR" in d["document"]["safe_error"]
    assert d["jobs"][0]["status"] == "failed" and d["jobs"][0]["error_code"] == "extraction_failed"
    bad = up("fake.pdf", b"not a pdf")
    assert bad.json()["error"]["code"] == "kb_invalid_file"


def test_semantic_and_hybrid_search_with_embeddings(
    kb: dict[str, Any], db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.v1.endpoints import knowledge

    t, o = kb["t"], kb["owner"]
    emb = HashEmbedder()
    col = collection(o, t, "Mixed")["id"]
    paste(o, t, col, "Delivery", "Orders reach Mumbai customers within two working days.")
    paste(o, t, col, "Hindi FAQ", "वारंटी: सभी प्यूरीफायर पर दो साल की वारंटी है।", language="hi")
    assert work(embedder=emb) == ["succeeded", "succeeded"]
    row = db_session.execute(
        text("SELECT embedding_model, embedding_dimension FROM kb_chunks LIMIT 1")
    ).one()
    assert tuple(row) == ("hash-1024", 1024)

    monkeypatch.setattr(knowledge, "get_embedder", lambda: emb)
    sem = search(o, t, "mumbai working days delivery", mode="semantic")
    assert sem["semantic_available"] and sem["degraded_reason"] is None
    assert sem["hits"][0]["title"] == "Delivery"
    hi = search(o, t, "वारंटी", mode="hybrid")  # Devanagari keyword + vector
    assert hi["hits"][0]["title"] == "Hindi FAQ"
    diag = o.post(
        k(t, "/retrieval/diagnostics"), json={"query": "वारंटी", "mode": "hybrid"}, headers=csrf(o)
    ).json()
    top = diag["hits"][0]
    assert top["keyword_rank"] == 1 and top["semantic_rank"] is not None and top["score"] > 0
    assert (
        diag["diagnostics"]["keyword_candidates"] >= 1
        and "reciprocal rank fusion" in diag["index"]["fusion"]
    )
    assert (
        kb["manager"]
        .post(k(t, "/retrieval/diagnostics"), json={"query": "x"}, headers=csrf(kb["manager"]))
        .status_code
        == 403
    )

    # A query embedding failure degrades to keyword results, honestly labelled.
    monkeypatch.setattr(
        knowledge,
        "get_embedder",
        lambda: HashEmbedder(EmbeddingError("rate_limited", "x", retryable=True)),
    )
    r = search(o, t, "Mumbai")
    assert r["hits"] and "failed (rate_limited)" in r["degraded_reason"]


def test_retries_dead_letter_retry_and_cancel(kb: dict[str, Any], db_session: Session) -> None:
    t, o = kb["t"], kb["owner"]
    col = collection(o, t, "Retry")["id"]
    doc = paste(o, t, col, "Doc", "Some content worth embedding.").json()["document"]
    flaky = HashEmbedder(EmbeddingError("unavailable", "down", retryable=True))
    assert work(embedder=flaky) == ["queued"]  # retry scheduled with backoff
    job = db_session.execute(text("SELECT id, attempt_count, run_after > now() FROM kb_jobs")).one()
    assert job[1] == 1 and job[2] is True
    assert work(embedder=flaky) == []  # not due yet
    for _ in range(2):
        db_session.execute(text("UPDATE kb_jobs SET run_after = now() - interval '1 second'"))
        db_session.commit()
        work(embedder=flaky)
    d = o.get(k(t, f"/documents/{doc['id']}")).json()
    assert d["jobs"][0]["status"] == "dead" and d["jobs"][0]["attempt_count"] == 3
    assert d["document"]["status"] == "failed"
    assert (
        o.post(k(t, f"/jobs/{d['jobs'][0]['id']}/retry"), headers=csrf(o)).json()["status"]
        == "queued"
    )
    assert work() == ["succeeded"]
    assert o.get(k(t, f"/documents/{doc['id']}")).json()["document"]["status"] == "ready"

    other = paste(o, t, col, "Doc 2", "More words here.").json()
    job_id = other["jobs"][0]["id"]
    assert o.post(k(t, f"/jobs/{job_id}/cancel"), headers=csrf(o)).json()["status"] == "cancelled"
    assert work() == []
    assert (
        o.post(k(t, f"/jobs/{job_id}/cancel"), headers=csrf(o)).json()["error"]["code"]
        == "kb_job_finished"
    )


def test_archive_delete_propagation_and_tenant_isolation(
    kb: dict[str, Any], db_session: Session
) -> None:
    t, o, x = kb["t"], kb["owner"], kb["other"]
    col = collection(o, t, "Gone")["id"]
    doc = paste(o, t, col, "Secret plan", "The launch codeword is pineapple.").json()["document"]
    work()
    assert search(o, t, "pineapple")["hits"]
    o.post(k(t, f"/documents/{doc['id']}/archive"), headers=csrf(o))
    assert search(o, t, "pineapple")["hits"] == []  # archived: out of retrieval
    o.post(k(t, f"/documents/{doc['id']}/restore"), headers=csrf(o))
    assert search(o, t, "pineapple")["hits"]

    # Another workspace sees nothing, through the API or raw SQL as the app role.
    assert x.get(k(kb["other_t"], f"/documents/{doc['id']}")).status_code == 404
    assert search(x, kb["other_t"], "pineapple")["hits"] == []
    from app.db.session import _session_factory, set_rls_context

    app_db = _session_factory()()
    try:
        set_rls_context(app_db, tenant_id=kb["other_t"])
        for table in ("kb_documents", "kb_chunks", "kb_collections", "kb_jobs"):
            assert app_db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table  # noqa: S608
    finally:
        app_db.close()

    files_before = list(kb["storage"].rglob("*"))
    assert any(p.is_file() for p in files_before)
    assert o.delete(k(t, f"/documents/{doc['id']}"), headers=csrf(o)).status_code == 204
    assert search(o, t, "pineapple")["hits"] == []
    left = db_session.execute(
        text(
            "SELECT (SELECT count(*) FROM kb_chunks WHERE document_id = :d)"
            " + (SELECT count(*) FROM kb_document_versions WHERE document_id = :d)"
        ),
        {"d": doc["id"]},
    ).scalar()
    assert left == 0
    assert not (kb["storage"] / t / doc["id"]).exists()  # stored files removed too
    assert o.get(k(t, f"/documents/{doc['id']}")).status_code == 404
