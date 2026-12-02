"""Phase 9.5 — chunking (spec §3.7) and the Voyage embedding adapter (§3.8): chunks
respect size, sentence and word boundaries (incl. the Hindi danda), keep section/page/
row anchors, overlap only prose; the adapter batches, reorders by index, validates
dimensions and normalises errors without leaking the key."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.services.kb.chunk import chunk
from app.services.kb.embeddings import BATCH, EmbeddingError, VoyageEmbedder, get_embedder
from app.services.kb.extract import Block, Extracted
from app.services.voice.conversation import estimate_tokens


def doc(*blocks: Block) -> Extracted:
    return Extracted(list(blocks))


def test_sections_are_repeated_and_size_is_respected() -> None:
    long_para = " ".join(
        f"Sentence number {i} explains a detail of the warranty terms." for i in range(40)
    )
    out = chunk(
        doc(Block("heading", "Warranty"), Block("text", long_para)),
        max_tokens=120,
        overlap_tokens=30,
    )
    assert len(out) > 3
    assert all(c.text.startswith("Section: Warranty\n") for c in out)
    assert all(c.tokens <= 120 for c in out) and all(
        c.anchors["section"] == "Warranty" for c in out
    )
    words = set(long_para.split())
    for c in out:  # never split inside a word
        assert all(w in words for w in c.text.removeprefix("Section: Warranty\n").split())
    assert out[1].anchors.get("overlap") is True  # prose overlap carried into the next chunk
    assert [c.index for c in out] == list(range(len(out)))


def test_hindi_sentences_split_at_the_danda() -> None:
    text = "।".join(f"यह वाक्य संख्या {i} है जो वारंटी के बारे में बताता है" for i in range(30)) + "।"
    out = chunk(doc(Block("text", text)), max_tokens=80, overlap_tokens=0)
    assert len(out) > 2 and all(c.tokens <= 80 for c in out)
    assert all(c.text.endswith("।") for c in out[:-1])  # cut at sentence ends


def test_rows_pack_with_ranges_and_no_overlap_pages_split() -> None:
    rows = [Block("row", f"sku: A{i}; price: {100 + i}", {"row": i + 2}) for i in range(30)]
    out = chunk(doc(*rows), max_tokens=60, overlap_tokens=20)
    assert out[0].anchors["row_start"] == 2 and out[-1].anchors["row_end"] == 31
    flat = "\n".join(c.text for c in out)
    assert all(flat.count(f"sku: A{i};") == 1 for i in range(30))  # rows never duplicated
    pages = chunk(
        doc(
            Block("text", "Page one text.", {"page": 1}),
            Block("text", "Page two text.", {"page": 2}),
        ),
        max_tokens=200,
        overlap_tokens=0,
    )
    assert [(c.anchors["page_start"], c.anchors["page_end"]) for c in pages] == [(1, 1), (2, 2)]
    with pytest.raises(ValueError):
        chunk(doc(Block("text", "x")), max_tokens=10, overlap_tokens=0)


def test_giant_single_word_and_estimates() -> None:
    out = chunk(doc(Block("text", "x" * 3000)), max_tokens=100, overlap_tokens=0)
    assert len(out) == 1 and estimate_tokens(out[0].text) == out[0].tokens  # cannot split a word


# ------------------------------------------------------------------ Voyage adapter


def voyage(handler: Any, **kw: Any) -> VoyageEmbedder:
    return VoyageEmbedder(
        "voy-secret-key", client=httpx.Client(transport=httpx.MockTransport(handler)), **kw
    )


def ok_handler(calls: list[dict[str, Any]], dim: int = 1024, shuffle: bool = True) -> Any:
    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        calls.append({"body": body, "auth": req.headers["authorization"], "url": str(req.url)})
        data = [
            {"object": "embedding", "index": i, "embedding": [float(i)] * dim}
            for i in range(len(body["input"]))
        ]
        if shuffle:
            data.reverse()  # the API may return any order: we must sort by index
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": data,
                "model": body["model"],
                "usage": {"total_tokens": 5},
            },
        )

    return handler


def test_voyage_request_batching_and_ordering() -> None:
    calls: list[dict[str, Any]] = []
    texts = [f"text {i}" for i in range(BATCH * 2 + 3)]
    vectors = voyage(ok_handler(calls)).embed(texts, "document")
    assert len(calls) == 3 and len(vectors) == len(texts)
    assert vectors[0][0] == 0.0 and vectors[BATCH - 1][0] == float(BATCH - 1)  # reordered
    first = calls[0]
    assert first["url"] == "https://api.voyageai.com/v1/embeddings"
    assert first["auth"] == "Bearer voy-secret-key"
    assert first["body"] == {
        "input": texts[:BATCH],
        "model": "voyage-3.5",
        "input_type": "document",
        "output_dimension": 1024,
        "truncation": True,
    }
    voyage(ok_handler(calls)).embed(["q"], "query")
    assert calls[-1]["body"]["input_type"] == "query"


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (401, "auth_failed", False),
        (403, "auth_failed", False),
        (429, "rate_limited", True),
        (503, "unavailable", True),
        (400, "invalid_request", False),
    ],
)
def test_voyage_http_errors(status: int, code: str, retryable: bool) -> None:
    e = voyage(lambda r: httpx.Response(status, json={"detail": "voy-secret-key is bad"}))
    with pytest.raises(EmbeddingError) as exc:
        e.embed(["x"], "document")
    assert exc.value.code == code and exc.value.retryable is retryable
    assert "voy-secret-key" not in exc.value.message


def test_voyage_timeouts_and_bad_payloads() -> None:
    def slow(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    with pytest.raises(EmbeddingError) as exc:
        voyage(slow).embed(["x"], "document")
    assert exc.value.code == "timeout" and exc.value.retryable
    calls: list[dict[str, Any]] = []
    with pytest.raises(EmbeddingError) as exc:
        voyage(ok_handler(calls, dim=512)).embed(["x"], "document")  # wrong dimension
    assert exc.value.code == "protocol_error" and not exc.value.retryable
    with pytest.raises(EmbeddingError):
        voyage(lambda r: httpx.Response(200, json={"oops": True})).embed(["x"], "document")
    with pytest.raises(ValueError):
        VoyageEmbedder("k", dimension=1000)
    with pytest.raises(ValueError):
        VoyageEmbedder("")


def test_no_key_means_no_embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.delenv("VOYAGE_API_KEY", raising=False)
    get_settings.cache_clear()
    assert get_embedder() is None
    monkeypatch.setenv("VOYAGE_API_KEY", "k")
    get_settings.cache_clear()
    assert isinstance(get_embedder(), VoyageEmbedder)
    get_settings.cache_clear()
