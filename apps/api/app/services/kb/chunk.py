"""Chunking (Phase 9.5, spec §3.7), ADR-901.

Structure-aware first, size-based as the fallback:
- A heading starts a new chunk; its text is repeated at the top of every chunk in its
  section ("Section: …") so a chunk is understandable on its own.
- Paragraphs are packed up to `max_tokens`. A paragraph that is too big is split at
  sentence ends (., ?, !, ।), then at word boundaries; never mid-word.
- Consecutive chunks of the same section share a small overlap (the previous chunk's
  last sentences, up to `overlap_tokens`). Rows never overlap (no duplicated facts).
- Table/CSV rows are packed together, keeping a row-range anchor.
- A new PDF page starts a new chunk (page-precise citations).
Chunk size and overlap are configuration (`KB_MAX_CHUNK_TOKENS`,
`KB_CHUNK_OVERLAP_TOKENS`); `CHUNKER_VERSION` is stored with each version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Final

from app.services.kb.extract import Block, Extracted
from app.services.voice.conversation import estimate_tokens

CHUNKER_VERSION: Final = "c1"
# Latin sentence ends need a following space; the Hindi danda (।) ends a sentence even
# when the space after it is missing, which is common in typed Hindi.
_SENTENCE: Final = re.compile(r"(?<=[.!?])\s+|(?<=।)\s*")


@dataclass
class Chunk:
    index: int
    text: str
    tokens: int
    anchors: dict[str, Any] = field(default_factory=dict)


def _split_long(text: str, max_tokens: int) -> list[str]:
    if estimate_tokens(text) <= max_tokens:
        return [text]
    out: list[str] = []
    buf = ""
    for sentence in _SENTENCE.split(text):
        if estimate_tokens(sentence) > max_tokens:  # one huge sentence: cut at words
            words, part = sentence.split(" "), ""
            for w in words:
                cand = f"{part} {w}".strip()
                if part and estimate_tokens(cand) > max_tokens:
                    out.append(part)
                    part = w
                else:
                    part = cand
            sentence = part
        cand = f"{buf} {sentence}".strip()
        if buf and estimate_tokens(cand) > max_tokens:
            out.append(buf)
            buf = sentence
        else:
            buf = cand
    if buf:
        out.append(buf)
    return out


def _tail(text: str, overlap_tokens: int) -> str:
    """Last whole sentences of `text` that fit in the overlap budget."""
    if overlap_tokens <= 0:
        return ""
    picked: list[str] = []
    for sentence in reversed(_SENTENCE.split(text)):
        if estimate_tokens(" ".join([sentence, *picked])) > overlap_tokens:
            break
        picked.insert(0, sentence)
    return " ".join(picked)


def chunk(doc: Extracted, *, max_tokens: int, overlap_tokens: int) -> list[Chunk]:
    if max_tokens < 50:
        raise ValueError("max_tokens must be at least 50")
    overlap_tokens = min(overlap_tokens, max_tokens // 4)
    chunks: list[Chunk] = []
    section: str | None = None
    parts: list[str] = []
    anchors: dict[str, Any] = {}
    kind: str | None = None  # "text" or "row" for the open chunk
    carry = ""

    def header() -> str:
        return f"Section: {section}\n" if section else ""

    def emit() -> None:
        nonlocal parts, anchors, kind, carry
        body = "\n".join(parts).strip()
        if body:
            text = header() + body
            chunks.append(Chunk(len(chunks), text, estimate_tokens(text), anchors))
            carry = _tail(body, overlap_tokens) if kind == "text" else ""
        parts, anchors, kind = [], {}, None

    def add_anchor(b: Block) -> None:
        for key in ("page", "row"):
            if key in b.anchors:
                anchors.setdefault(f"{key}_start", b.anchors[key])
                anchors[f"{key}_end"] = b.anchors[key]
        for key in ("table",):
            if key in b.anchors:
                anchors[key] = b.anchors[key]
        if section:
            anchors["section"] = section

    for block in doc.blocks:
        if block.kind == "heading":
            emit()
            carry = ""
            section = block.text
            continue
        block_kind = "row" if block.kind == "row" else "text"
        if kind is not None and kind != block_kind:
            emit()
            carry = ""
        # A new PDF page starts a new chunk so citations stay page-precise; the
        # overlap still carries the previous page's last sentence for continuity.
        page = block.anchors.get("page")
        if parts and page is not None and anchors.get("page_end") not in (None, page):
            emit()
        # Leave room for the overlap so continuity survives long paragraphs too.
        room = max_tokens - estimate_tokens(header()) - 1
        with_overlap = room - overlap_tokens
        budget = with_overlap if block_kind == "text" and with_overlap >= 25 else room
        for piece in _split_long(block.text, budget):
            candidate = "\n".join([*parts, piece])
            if parts and estimate_tokens(header() + candidate) > max_tokens:
                emit()
            if (
                not parts
                and carry
                and block_kind == "text"
                and estimate_tokens(header() + carry + "\n" + piece) <= max_tokens
            ):
                parts.append(carry)
                anchors["overlap"] = True
            parts.append(piece)
            kind = block_kind
            add_anchor(block)
    emit()
    return chunks
