"""
Format-aware wrappers around Redactor.redact_text / restore_text.
Each function takes file bytes in, returns file bytes out, trying to preserve
the original structure/formatting as much as practical for that format.
"""

import io
import csv as csv_module

import pymupdf as fitz  # PyMuPDF
import pandas as pd
from docx import Document


# ---------------------------------------------------------------------------
# DOCX — run-level replacement so bold/italic/font formatting survives.
# ---------------------------------------------------------------------------
def _process_docx_paragraph(paragraph, transform_fn):
    """Rebuild a paragraph's text via transform_fn while keeping run formatting.
    Limitation: if an entity span crosses a run boundary (e.g. a name half-bolded),
    the replacement token inherits the formatting of the first run in that span.
    This is a known, documented simplification — flag such docs for manual review.
    """
    runs = paragraph.runs
    if not runs:
        return
    full_text = "".join(r.text for r in runs)
    if not full_text.strip():
        return
    new_text = transform_fn(full_text)
    if new_text == full_text:
        return
    # Put all new text in the first run, clear the rest (simplest reliable approach —
    # avoids subtle span-to-run realignment bugs at the cost of per-run formatting
    # inside a single paragraph collapsing to the first run's style).
    runs[0].text = new_text
    for r in runs[1:]:
        r.text = ""


def process_docx(file_bytes: bytes, transform_fn) -> bytes:
    doc = Document(io.BytesIO(file_bytes))

    for p in doc.paragraphs:
        _process_docx_paragraph(p, transform_fn)

    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    _process_docx_paragraph(p, transform_fn)

    # headers/footers
    for section in doc.sections:
        for part in (section.header, section.footer):
            for p in part.paragraphs:
                _process_docx_paragraph(p, transform_fn)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# ---------------------------------------------------------------------------
# PDF — PyMuPDF search + redact-annotation with replacement text, preserving layout.
# Limitation: entities that wrap across a line break may not be found by search_for
# (which matches literal substrings) — such docs should get a manual pass.
# ---------------------------------------------------------------------------
def process_pdf(file_bytes: bytes, redactor, restoring: bool = False) -> bytes:
    doc = fitz.open(stream=file_bytes, filetype="pdf")

    if not restoring:
        for page in doc:
            text = page.get_text("text")
            # find entities on this page's text, then locate + replace each occurrence
            redacted_text = redactor.redact_text(text)
            # Re-derive which original substrings became which tokens on this page
            # by diffing the redactor's running value->token map against this page's text.
            for (etype, value_lower), token in redactor.value_to_token.items():
                # search is case-sensitive; try the stored original casing via token_to_value
                original = redactor.token_to_value.get(token, "")
                if not original:
                    continue
                rects = page.search_for(original)
                for rect in rects:
                    page.add_redact_annot(rect, text=token, fill=(1, 1, 1))
            page.apply_redactions()
    else:
        for page in doc:
            for token, original in redactor.token_to_value.items():
                rects = page.search_for(token)
                for rect in rects:
                    page.add_redact_annot(rect, text=original, fill=(1, 1, 1))
            page.apply_redactions()

    out = io.BytesIO()
    doc.save(out)
    doc.close()
    return out.getvalue()


# ---------------------------------------------------------------------------
# CSV / XLSX — redact cell-by-cell, keep structure identical.
# ---------------------------------------------------------------------------
def process_csv(file_bytes: bytes, transform_fn) -> bytes:
    text = file_bytes.decode("utf-8-sig", errors="replace")
    reader = csv_module.reader(io.StringIO(text))
    rows = [[transform_fn(cell) for cell in row] for row in reader]
    out = io.StringIO()
    writer = csv_module.writer(out)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def process_xlsx(file_bytes: bytes, transform_fn) -> bytes:
    xls = pd.ExcelFile(io.BytesIO(file_bytes))
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        for sheet_name in xls.sheet_names:
            df = pd.read_excel(xls, sheet_name=sheet_name, dtype=str).fillna("")
            df = df.map(lambda v: transform_fn(str(v)) if v != "" else v)
            df.to_excel(writer, sheet_name=sheet_name, index=False)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Plain text
# ---------------------------------------------------------------------------
def process_txt(file_bytes: bytes, transform_fn) -> bytes:
    text = file_bytes.decode("utf-8", errors="replace")
    return transform_fn(text).encode("utf-8")
