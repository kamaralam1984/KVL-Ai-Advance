"""Phase 9.4 — extraction & normalisation (spec §3.6) and upload validation (§3.4):
each source adapter keeps structure and anchors, flags quality problems instead of
inventing text, and rejects malformed or unsafe input (XXE / DTD in DOCX, wrong magic
bytes, binary "text", non-UTF-8). Test files are generated in-test."""

from __future__ import annotations

import io
import zipfile

import pytest

from app.core.errors import AppError
from app.services.kb.documents import sniff, validate_upload
from app.services.kb.extract import ExtractionError, extract, normalise


def make_pdf(pages: list[str]) -> bytes:
    """Minimal valid PDF: one Helvetica text line per non-empty page."""
    objs: list[bytes] = []
    kids = []
    n_pages = len(pages)
    font_id = 3 + 2 * n_pages
    for i, text in enumerate(pages):
        page_id, content_id = 3 + 2 * i, 4 + 2 * i
        kids.append(f"{page_id} 0 R")
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode() if text else b""
        objs.append(
            f"{page_id} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >> endobj\n".encode()
        )
        objs.append(
            f"{content_id} 0 obj << /Length {len(stream)} >> stream\n".encode()
            + stream
            + b"\nendstream endobj\n"
        )
    head = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        f"2 0 obj << /Type /Pages /Kids [{' '.join(kids)}] /Count {n_pages} >> endobj\n".encode(),
    ]
    tail = [
        f"{font_id} 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n".encode()
    ]
    body = b"%PDF-1.4\n"
    offsets = []
    for o in head + objs + tail:
        offsets.append(len(body))
        body += o
    xref = len(body)
    body += f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode()
    body += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    body += (
        f"trailer << /Size {len(offsets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return body


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def make_docx(body_xml: str, prolog: str = "") -> bytes:
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>{prolog}'
        f"<w:document {W}><w:body>{body_xml}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def p(text: str, style: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>"


def tc(text: str) -> str:
    return f"<w:tc>{p(text)}</w:tc>"


LIMITS = {"max_pages": 50, "max_rows": 100}


def test_pdf_pages_anchors_and_scanned_page_warning() -> None:
    out = extract(
        "pdf", make_pdf(["Warranty is two years.", "", "Returns within 30 days."]), **LIMITS
    )
    assert [b.text for b in out.blocks] == ["Warranty is two years.", "Returns within 30 days."]
    assert [b.anchors["page"] for b in out.blocks] == [1, 3]
    assert out.pages == 3 and any("page(s) 2" in w and "OCR" in w for w in out.warnings)
    capped = extract("pdf", make_pdf(["a b", "c d", "e f"]), max_pages=2, max_rows=10)
    assert len(capped.blocks) == 2 and "first 2 of 3 pages" in capped.warnings[0]
    with pytest.raises(ExtractionError, match="OCR"):
        extract("pdf", make_pdf(["", ""]), **LIMITS)  # fully scanned: say so, invent nothing
    with pytest.raises(ExtractionError):
        extract("pdf", b"%PDF-1.4 garbage", **LIMITS)


def test_docx_headings_sections_and_tables_as_rows() -> None:
    header = f"<w:tr>{tc('Plan')}{tc('Price')}</w:tr>"
    table = f"<w:tbl>{header}<w:tr>{tc('Basic')}{tc('₹499')}</w:tr></w:tbl>"
    data = make_docx(p("Pricing", "Heading1") + p("Our plans are monthly.") + table)
    out = extract("docx", data, **LIMITS)
    assert [(b.kind, b.text) for b in out.blocks] == [
        ("heading", "Pricing"),
        ("text", "Our plans are monthly."),
        ("row", "Plan: Basic; Price: ₹499"),
    ]
    assert out.blocks[1].anchors == {"section": "Pricing"}
    assert out.blocks[2].anchors == {"table": 1, "row": 2, "section": "Pricing"}


def test_docx_with_external_entity_or_dtd_is_refused() -> None:
    xxe = '<!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
    data = make_docx(p("&x;"), prolog=xxe)
    with pytest.raises(ExtractionError, match="safely"):
        extract("docx", data, **LIMITS)
    bomb = '<!DOCTYPE d [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;">]>'
    with pytest.raises(ExtractionError):
        extract("docx", make_docx(p("&b;"), prolog=bomb), **LIMITS)


def test_markdown_html_csv_and_text() -> None:
    md = extract(
        "markdown",
        b"# Delivery\nWe ship in 2 days.\n\n## Returns\nWithin 30 days.",
        **LIMITS,
    )
    assert [(b.kind, b.text, b.anchors.get("section")) for b in md.blocks] == [
        ("heading", "Delivery", "Delivery"),
        ("text", "We ship in 2 days.", "Delivery"),
        ("heading", "Returns", "Returns"),
        ("text", "Within 30 days.", "Returns"),
    ]
    html = (
        b"<html><head><title>x</title><script>alert(1)</script></head><body>"
        b"<h2>FAQ</h2><p>Open 9 to 6.</p><style>p{}</style>"
        b"<ul><li>Cash on delivery</li></ul></body></html>"
    )
    out = extract("html", html, **LIMITS)
    assert [b.text for b in out.blocks] == ["FAQ", "Open 9 to 6.", "Cash on delivery"]
    assert "alert" not in " ".join(b.text for b in out.blocks)
    csv_out = extract(
        "csv", b"sku,name,price\nA1,Filter,499\n,,\nB2,Pump,1299\n", max_pages=1, max_rows=1
    )
    assert [b.text for b in csv_out.blocks] == ["sku: A1; name: Filter; price: 499"]
    assert csv_out.blocks[0].anchors == {"row": 2} and "first 1 rows" in csv_out.warnings[0]
    assert csv_out.header == ["sku", "name", "price"]
    txt = extract("text", "पहला पैराग्राफ।\n\n\nSecond   para.".encode(), **LIMITS)
    assert [b.text for b in txt.blocks] == ["पहला पैराग्राफ।", "Second para."]
    with pytest.raises(ExtractionError):
        extract("csv", b"only,a,header\n", **LIMITS)


def test_normalise_keeps_devanagari_and_content() -> None:
    decomposed = "क" + "\u093c"  # nukta as a combining mark
    assert normalise(f"  {decomposed}  \u200bपहला\t\tवाक्य \x07") == "क़ पहला वाक्य"
    assert normalise("line1\n\n\n\nline2") == "line1\n\nline2"


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("a.exe", b"MZ", "kb_unsupported_type"),
        ("a.pdf", b"not a pdf", "kb_invalid_file"),
        ("a.docx", b"PK\x03\x04broken", "kb_invalid_file"),
        ("a.txt", b"bin\x00ary", "kb_invalid_file"),
        ("a.csv", "x".encode("utf-16"), "kb_invalid_file"),
        ("empty.txt", b"", "kb_invalid_file"),
    ],
)
def test_upload_validation_rejects_bad_files(name: str, data: bytes, code: str) -> None:
    with pytest.raises(AppError) as exc:
        validate_upload(name, data)
    assert exc.value.code == code


def test_upload_validation_accepts_and_hashes(monkeypatch: pytest.MonkeyPatch) -> None:
    u = validate_upload("C:\\docs\\Pricing Guide.PDF", make_pdf(["hi"]))
    assert (
        u.source_type == "pdf"
        and u.source_name == "Pricing Guide.PDF"
        and len(u.content_hash) == 64
    )
    assert sniff("notes.md", b"# hi") == "markdown"
    assert sniff("faq.docx", make_docx(p("x"))) == "docx"
    from app.core.config import get_settings

    monkeypatch.setenv("KB_MAX_UPLOAD_BYTES", "10")
    get_settings.cache_clear()
    try:
        with pytest.raises(AppError) as exc:
            validate_upload("a.txt", b"x" * 11)
        assert exc.value.code == "kb_file_too_large"
    finally:
        monkeypatch.delenv("KB_MAX_UPLOAD_BYTES")
        get_settings.cache_clear()
