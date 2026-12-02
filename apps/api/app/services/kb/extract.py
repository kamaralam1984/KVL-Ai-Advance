"""Content extraction & normalisation (Phase 9.4, spec §3.6), ADR-901.

Each adapter turns a stored file into ordered `Block`s that keep structure and anchors
(page, heading/section, table row). Nothing is invented: if a page has no text layer
(scanned PDF), a warning says so. OCR is **not** integrated in this phase.

Capability matrix (surfaced in the API):
- pdf: text layer per page, page anchors; no OCR, no tables as tables
- docx: headings (Heading N / Title styles), paragraphs, list items, tables as rows
- markdown: ATX headings (#), paragraphs, list items
- html: h1-h6 sections, p/li/td text; scripts/styles dropped; nothing executed
- csv: header + rows, row anchors, row cap
- txt / pasted text: paragraphs
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Final, Literal

from defusedxml import ElementTree as SafeET

EXTRACTOR_VERSION: Final = "x1"
MAX_ZIP_MEMBER_BYTES: Final = 50 * 1024 * 1024  # docx document.xml cap (zip-bomb guard)

BlockKind = Literal["heading", "text", "row"]


class ExtractionError(ValueError):
    """Safe, actionable message for the user (no parser internals)."""


@dataclass
class Block:
    kind: BlockKind
    text: str
    anchors: dict[str, Any] = field(default_factory=dict)


@dataclass
class Extracted:
    blocks: list[Block]
    warnings: list[str] = field(default_factory=list)
    pages: int | None = None
    rows: int | None = None
    header: list[str] | None = None

    @property
    def characters(self) -> int:
        return sum(len(b.text) for b in self.blocks)

    def summary(self) -> dict[str, Any]:
        return {
            "extractor": EXTRACTOR_VERSION,
            "blocks": len(self.blocks),
            "characters": self.characters,
            "pages": self.pages,
            "rows": self.rows,
            "warnings": self.warnings[:20],
        }


_WS: Final = re.compile(r"[ \t\u00a0\u200b]+")  # spaces, tabs, NBSP, zero-width space
_NL3: Final = re.compile(r"\n{3,}")


def normalise(text: str) -> str:
    """NFC (keeps Devanagari matras composed), collapse spacing, drop control chars.
    Content is never reworded."""
    text = unicodedata.normalize("NFC", text)
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")
    text = "\n".join(_WS.sub(" ", line).strip() for line in text.split("\n"))
    return _NL3.sub("\n\n", text).strip()


def _paragraphs(text: str, anchors: dict[str, Any] | None = None) -> list[Block]:
    return [
        Block("text", p, dict(anchors or {}))
        for p in (normalise(x) for x in re.split(r"\n\s*\n", text))
        if p
    ]


def _decode(data: bytes) -> str:
    return data.decode("utf-8-sig")


# ------------------------------------------------------------------ adapters


def extract_text(data: bytes) -> Extracted:
    return Extracted(_paragraphs(_decode(data)))


_MD_HEADING: Final = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


def extract_markdown(data: bytes) -> Extracted:
    blocks: list[Block] = []
    section: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if buf:
            blocks.extend(_paragraphs("\n".join(buf), {"section": section} if section else None))
            buf.clear()

    in_code = False
    for line in _decode(data).splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            buf.append(line)
            continue
        m = None if in_code else _MD_HEADING.match(line)
        if m:
            flush()
            section = normalise(m.group(2))
            blocks.append(Block("heading", section, {"section": section, "level": len(m.group(1))}))
        else:
            buf.append(line)
    flush()
    return Extracted(blocks)


def extract_csv(data: bytes, max_rows: int) -> Extracted:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        header = [normalise(h) or f"column_{i + 1}" for i, h in enumerate(next(reader))]
    except StopIteration:
        raise ExtractionError("The CSV file is empty.") from None
    blocks: list[Block] = []
    warnings: list[str] = []
    count = 0
    for i, row in enumerate(reader, start=2):  # spreadsheet row numbers (1 = header)
        if not any(cell.strip() for cell in row):
            continue
        count += 1
        if count > max_rows:
            warnings.append(f"Only the first {max_rows} rows were imported.")
            break
        pairs = [
            f"{header[j] if j < len(header) else f'column_{j + 1}'}: {normalise(v)}"
            for j, v in enumerate(row)
            if v.strip()
        ]
        blocks.append(Block("row", "; ".join(pairs), {"row": i}))
    if not blocks:
        raise ExtractionError("The CSV file has a header but no data rows.")
    return Extracted(blocks, warnings, rows=min(count, max_rows), header=header)


class _Html(HTMLParser):
    BLOCK = frozenset(
        {"p", "li", "div", "section", "article", "td", "th", "br", "tr", "blockquote", "pre"}
    )
    SKIP = frozenset({"script", "style", "noscript", "template", "svg", "iframe", "object", "head"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self.section: str | None = None
        self.buf: list[str] = []
        self.heading: list[str] | None = None
        self.skip = 0

    def _flush(self) -> None:
        text = normalise(" ".join(self.buf))
        if text:
            self.blocks.append(
                Block("text", text, {"section": self.section} if self.section else {})
            )
        self.buf = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self.SKIP:
            self.skip += 1
        elif re.fullmatch(r"h[1-6]", tag):
            self._flush()
            self.heading = []
        elif tag in self.BLOCK:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif re.fullmatch(r"h[1-6]", tag) and self.heading is not None:
            title = normalise(" ".join(self.heading))
            self.heading = None
            if title:
                self.section = title
                self.blocks.append(
                    Block("heading", title, {"section": title, "level": int(tag[1])})
                )
        elif tag in self.BLOCK:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        (self.heading if self.heading is not None else self.buf).append(data)


def extract_html(data: bytes) -> Extracted:
    parser = _Html()
    parser.feed(_decode(data))
    parser.close()
    parser._flush()
    return Extracted(parser.blocks)


_W: Final = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _column(header: list[str] | None, j: int) -> str:
    return header[j] if header and j < len(header) and header[j] else f"column_{j + 1}"


def extract_docx(data: bytes) -> Extracted:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > MAX_ZIP_MEMBER_BYTES:
                raise ExtractionError("This DOCX is too large to process.")
            xml = z.read(info)
    except (zipfile.BadZipFile, KeyError):
        raise ExtractionError("This file is not a valid DOCX.") from None
    try:
        root = SafeET.fromstring(xml, forbid_dtd=True)
    except Exception:  # defusedxml raises on entities/DTDs; parse errors too
        raise ExtractionError("The DOCX could not be read safely.") from None
    body = root.find(f"{_W}body")
    if body is None:
        raise ExtractionError("The DOCX has no body.")
    blocks: list[Block] = []
    section: str | None = None
    table_no = 0

    def para_text(p: Any) -> str:
        return normalise("".join(t.text or "" for t in p.iter(f"{_W}t")))

    for el in body:
        if el.tag == f"{_W}p":
            text = para_text(el)
            if not text:
                continue
            style = el.find(f"{_W}pPr/{_W}pStyle")
            name = (style.get(f"{_W}val") if style is not None else "") or ""
            m = re.match(r"(?i)^(heading|title)\s*(\d)?", name)
            if m:
                section = text
                blocks.append(
                    Block("heading", text, {"section": text, "level": int(m.group(2) or 1)})
                )
            else:
                blocks.append(Block("text", text, {"section": section} if section else {}))
        elif el.tag == f"{_W}tbl":
            table_no += 1
            rows = el.findall(f"{_W}tr")
            header: list[str] | None = None
            for r_i, tr in enumerate(rows, start=1):
                cells = [
                    normalise(" ".join(para_text(p) for p in tc.iter(f"{_W}p")))
                    for tc in tr.findall(f"{_W}tc")
                ]
                if r_i == 1:
                    header = cells
                    continue
                pairs = [f"{_column(header, j)}: {c}" for j, c in enumerate(cells) if c]
                if pairs:
                    anchors: dict[str, Any] = {"table": table_no, "row": r_i}
                    if section:
                        anchors["section"] = section
                    blocks.append(Block("row", "; ".join(pairs), anchors))
    return Extracted(blocks)


def extract_pdf(data: bytes, max_pages: int) -> Extracted:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise ExtractionError("Password-protected PDFs are not supported.")
        total = len(reader.pages)
    except ExtractionError:
        raise
    except (PdfReadError, ValueError, KeyError, OSError):
        raise ExtractionError("The PDF could not be read.") from None
    warnings: list[str] = []
    if total > max_pages:
        warnings.append(f"Only the first {max_pages} of {total} pages were imported.")
    blocks: list[Block] = []
    empty: list[int] = []
    for i in range(min(total, max_pages)):
        try:
            raw = reader.pages[i].extract_text() or ""
        except Exception:  # one broken page must not lose the whole document
            raw = ""
            warnings.append(f"Page {i + 1} could not be read.")
        page_blocks = _paragraphs(raw, {"page": i + 1})
        if not page_blocks:
            empty.append(i + 1)
        blocks.extend(page_blocks)
    if empty:
        listed = ", ".join(map(str, empty[:10])) + ("…" if len(empty) > 10 else "")
        warnings.append(
            f"No text found on page(s) {listed}: scanned pages need OCR, "
            "which is not available yet."
        )
    if not blocks:
        raise ExtractionError(
            "No text could be extracted. Scanned PDFs need OCR, which is not available yet."
        )
    return Extracted(blocks, warnings, pages=total)


def extract(source_type: str, data: bytes, *, max_pages: int, max_rows: int) -> Extracted:
    try:
        if source_type == "pdf":
            out = extract_pdf(data, max_pages)
        elif source_type == "docx":
            out = extract_docx(data)
        elif source_type == "markdown":
            out = extract_markdown(data)
        elif source_type == "html":
            out = extract_html(data)
        elif source_type == "csv":
            out = extract_csv(data, max_rows)
        elif source_type in ("txt", "text"):
            out = extract_text(data)
        else:
            raise ExtractionError("Unsupported source type.")
    except UnicodeDecodeError:
        raise ExtractionError("Text files must be UTF-8 encoded.") from None
    if not out.blocks:
        raise ExtractionError("No text could be extracted from this file.")
    return out


CAPABILITIES: Final = {
    "pdf": {"structure": "pages", "ocr": False, "tables": False},
    "docx": {"structure": "headings, tables", "ocr": False, "tables": True},
    "markdown": {"structure": "headings", "ocr": False, "tables": False},
    "html": {"structure": "headings", "ocr": False, "tables": False},
    "csv": {"structure": "rows", "ocr": False, "tables": True},
    "txt": {"structure": "paragraphs", "ocr": False, "tables": False},
    "text": {"structure": "paragraphs", "ocr": False, "tables": False},
}
