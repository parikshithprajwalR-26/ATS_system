"""
Pure in-memory file fixtures for resume parser unit tests (zero new dependencies).
Uses only stdlib, pypdf (already installed), and python-docx (already installed).
"""

import io
from typing import List, Optional

import docx
import pypdf

CORRUPT_PDF_BYTES = b"%PDF-1.4\n%%%corrupt-not-a-valid-pdf%%%"
CORRUPT_DOCX_BYTES = b"this is not a docx file"
CORRUPT_ZIP_BYTES = b"PK\x03\x04\x00\x00corrupt-zip-payload"


def _escape_pdf_literal(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_minimal_pdf(text: str) -> bytes:
    """Build a minimal valid single-page PDF 1.4 containing extractable ASCII text."""
    stream_body = f"BT\n/F1 12 Tf\n72 720 Td\n({_escape_pdf_literal(text)}) Tj\nET\n".encode("latin-1")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream_body)).encode("ascii") + b" >>\nstream\n" + stream_body + b"endstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]  # object 0 (free)
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)

    xref_offset = buf.tell()
    buf.write(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))

    buf.write(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return buf.getvalue()


def build_zero_page_pdf() -> bytes:
    """Build a valid PDF with 0 pages using pypdf."""
    writer = pypdf.PdfWriter()
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def build_encrypted_pdf(text: str, password: str = "secret") -> bytes:
    """Build a password-protected PDF using RC4-128 (pure pypdf, no cryptography pkg needed)."""
    reader = pypdf.PdfReader(io.BytesIO(build_minimal_pdf(text)))
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(user_password=password, algorithm="RC4-128")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def build_docx(
    paragraphs: List[str],
    table_rows: Optional[List[List[str]]] = None,
    header_text: Optional[str] = None,
) -> bytes:
    """Build an in-memory DOCX with optional paragraphs, table cells, and header."""
    document = docx.Document()
    if header_text is not None:
        header = document.sections[0].header
        header.paragraphs[0].text = header_text
    for p in paragraphs:
        document.add_paragraph(p)
    if table_rows:
        n_rows = len(table_rows)
        n_cols = max(len(r) for r in table_rows)
        table = document.add_table(rows=n_rows, cols=n_cols)
        for r_idx, row in enumerate(table_rows):
            for c_idx, cell_text in enumerate(row):
                table.cell(r_idx, c_idx).text = cell_text
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()
