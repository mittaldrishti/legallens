"""Document parsing: PDF (with OCR fallback), DOCX (paragraphs + tables), TXT."""
import hashlib
import io
import re
from typing import Dict, List, Tuple

from .text import clean_text

OCR_MIN_CHARS = 25
EST_WORDS_PER_PAGE = 450


def _pdf_pages_fitz(data: bytes) -> List[str]:
    import fitz  # PyMuPDF
    out = []
    with fitz.open(stream=data, filetype="pdf") as pdf:
        for page in pdf:
            out.append(page.get_text("text") or "")
    return out


def _pdf_pages_pdfplumber(data: bytes) -> List[str]:
    import pdfplumber
    out = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            out.append(page.extract_text() or "")
    return out


def _pdf_pages_pypdf(data: bytes) -> List[str]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return [(p.extract_text() or "") for p in reader.pages]


def ocr_available() -> bool:
    try:
        import pytesseract  # noqa
        import pdf2image  # noqa
        import shutil
        return shutil.which("tesseract") is not None
    except Exception:
        return False


def _ocr_page(data: bytes, page_no: int) -> str:
    from pdf2image import convert_from_bytes
    import pytesseract
    imgs = convert_from_bytes(data, dpi=200, first_page=page_no, last_page=page_no)
    return pytesseract.image_to_string(imgs[0]) if imgs else ""


def parse_pdf(data: bytes) -> Tuple[List[Dict], Dict]:
    texts, engine, last_err, errs = None, None, None, []
    for name, fn in (("pymupdf", _pdf_pages_fitz), ("pdfplumber", _pdf_pages_pdfplumber), ("pypdf", _pdf_pages_pypdf)):
        try:
            texts, engine = fn(data), name
            break
        except Exception as exc:  # engine missing or failed -> try next
            last_err = exc
            errs.append(exc)
    if texts is None:
        if errs and all(isinstance(e, ImportError) for e in errs):
            raise ValueError("No PDF reader is installed on the server. Run: pip install pypdf pdfplumber (or pip install -r requirements.txt), then restart.")
        raise ValueError(f"Could not read this PDF ({last_err}).")
    ocr_pages = 0
    can_ocr = ocr_available()
    pages = []
    for i, t in enumerate(texts, start=1):
        t = t.strip()
        ocr = False
        if len(t) < OCR_MIN_CHARS and can_ocr:
            try:
                t = _ocr_page(data, i).strip()
                ocr = bool(t)
                ocr_pages += int(ocr)
            except Exception:
                pass
        if t:
            pages.append({"page": i, "text": t, "ocr": ocr, "estimated": False})
    meta = {"engine": engine, "ocr_pages": ocr_pages, "page_count": len(texts)}
    return pages, meta


def _docx_lines(data: bytes) -> List[str]:
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError:
        raise ValueError("Word (.docx) support is not installed. Run: pip install python-docx (or pip install -r requirements.txt), then restart.")
    doc = Document(io.BytesIO(data))
    lines: List[str] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, doc)
            t = p.text.strip()
            if not t:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            lines.append(("## " + t) if style.lower().startswith(("heading", "title")) else t)
        elif tag == "tbl":
            table = Table(child, doc)
            for row in table.rows:
                cells = []
                for c in row.cells:
                    ct = c.text.strip().replace("\n", " ")
                    if ct and (not cells or cells[-1] != ct):
                        cells.append(ct)
                if cells:
                    lines.append(" | ".join(cells))
    return lines


def _paginate(lines: List[str]) -> List[Dict]:
    """DOCX/TXT have no fixed pages; estimate ~450 words per page and flag it."""
    pages, cur, count = [], [], 0
    for ln in lines:
        n = len(ln.split())
        if cur and count + n > EST_WORDS_PER_PAGE:
            pages.append("\n".join(cur))
            cur, count = [], 0
        cur.append(ln)
        count += n
    if cur:
        pages.append("\n".join(cur))
    return [{"page": i, "text": t, "ocr": False, "estimated": True} for i, t in enumerate(pages, start=1)]


def parse_file(data: bytes, filename: str) -> Tuple[List[Dict], Dict]:
    """Return (pages, meta). Each page: {page, text, ocr, estimated}."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        pages, meta = parse_pdf(data)
    elif lower.endswith(".docx"):
        pages, meta = _paginate(_docx_lines(data)), {"engine": "python-docx", "ocr_pages": 0}
    elif lower.endswith((".txt", ".md")):
        txt = data.decode("utf-8", errors="replace")
        pages, meta = _paginate([l.rstrip() for l in txt.splitlines() if l.strip()]), {"engine": "plain-text", "ocr_pages": 0}
    else:
        raise ValueError("Unsupported file type. Upload PDF, DOCX or TXT.")
    pages = [dict(p, text=clean_text(p["text"]) if "\n" not in p["text"] else
                  "\n".join(clean_text(l) for l in p["text"].splitlines())) for p in pages]
    pages = [p for p in pages if p["text"].strip()]
    if not pages:
        raise ValueError("No extractable text found. If this is a scanned PDF, install Tesseract OCR (see README).")
    meta["page_count"] = meta.get("page_count") or len(pages)
    meta["sha1"] = hashlib.sha1(data).hexdigest()
    meta["words"] = sum(len(p["text"].split()) for p in pages)
    return pages, meta
