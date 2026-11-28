"""Section-aware chunking.

Legal documents are organised in clauses. Instead of blind word windows we:
1. detect headings / top-level numbered clauses ("1.", "Article II", "SECTION 4", ALL-CAPS titles),
2. keep each section together, and
3. split only oversized sections at line boundaries (no overlap needed; neighbours can be
   re-attached at retrieval time via context expansion).
Every chunk keeps document, page, section title and order index for citations and the source viewer.
"""
import re
from typing import Dict, List

MAX_WORDS = 170
MIN_WORDS = 18

_TOP_NUM = re.compile(r"^(?:(?:article|section|clause|schedule|annex(?:ure)?|exhibit)\s+[\dIVXLivxl]+[\.\:\)]?|\d{1,2}[\.\)])\s*(.*)$", re.I)
_SUB_NUM = re.compile(r"^\(?\d{1,2}\.\d{1,2}(?:\.\d{1,2})*[\.\)]?\s+")
_CAPS = re.compile(r"^[A-Z0-9][A-Z0-9 ,&/\-\(\)'\.]{3,80}$")


def _is_heading(line: str):
    """Return (is_heading, title)."""
    s = line.strip()
    if s.startswith("## "):
        return True, s[3:].strip()
    if _SUB_NUM.match(s):
        return False, ""
    m = _TOP_NUM.match(s)
    if m:
        rest = (m.group(1) or "").strip()
        head = re.split(r"(?<=[\.\:–—-])\s", rest, maxsplit=1)[0] if rest else ""
        # "1. Definitions" or "1. Term. The term of ..." -> title is the short lead-in
        title = head.strip(" .:–—-") if head and len(head.split()) <= 9 else (" ".join(rest.split()[:6]) if rest else s)
        label = re.match(r"^(?:\w+\s+)?[\dIVXLivxl]+[\.\:\)]?", s)
        num = label.group(0).strip() if label else ""
        return True, (f"{num} {title}".strip() if title and not title.startswith(num) else (title or num))
    if _CAPS.match(s) and len(s.split()) <= 9 and not s.endswith("."):
        return True, s.title()
    return False, ""


def make_chunks(pages: List[Dict], doc_id: str, document_name: str,
                max_words: int = MAX_WORDS, min_words: int = MIN_WORDS) -> List[Dict]:
    # 1) flatten to (page, line, estimated) preserving order
    lines = []
    for p in pages:
        for ln in p["text"].splitlines():
            if ln.strip():
                lines.append((p["page"], ln.strip(), p.get("estimated", False)))

    # 2) group lines into sections
    sections = []  # {title, items:[(page,line,est)]}
    cur = {"title": "Preamble", "items": []}
    for page, ln, est in lines:
        is_h, title = _is_heading(ln)
        pure_heading = is_h and (ln.startswith("## ") or bool(_CAPS.match(ln)) or
                                 (len(ln.split()) <= 9 and not ln.rstrip().endswith((".", ";", ":"))))
        if is_h:
            if cur["items"]:
                sections.append(cur)
            cur = {"title": title or "Untitled", "items": []}
            if pure_heading:
                continue  # a pure title line carries no body text; the title lives in chunk["section"]
        cur["items"].append((page, ln, est))
    if cur["items"]:
        sections.append(cur)

    # 3) split sections into chunks at line boundaries
    chunks: List[Dict] = []

    def emit(title, buf):
        body = "\n".join(l for _, l, _ in buf).strip()
        if not body:
            return
        idx = len(chunks)
        chunks.append({
            "chunk_id": f"{doc_id}:{idx}", "doc_id": doc_id, "document": document_name,
            "page": buf[0][0], "page_estimated": buf[0][2], "section": title,
            "text": body, "idx": idx,
        })

    for sec in sections:
        buf, count = [], 0
        for item in sec["items"]:
            n = len(item[1].split())
            if buf and count + n > max_words:
                emit(sec["title"], buf)
                buf, count = [], 0
            buf.append(item)
            count += n
            # a single very long paragraph: split at sentence boundaries
        if buf:
            emit(sec["title"], buf)

    # split any chunk that still exceeds 1.6x max (very long single paragraph)
    final: List[Dict] = []
    for c in chunks:
        if len(c["text"].split()) <= max_words * 1.6:
            final.append(c)
            continue
        sents = re.split(r"(?<=[\.;])\s+", c["text"])
        buf, count = [], 0
        for s in sents + [None]:
            if s is None or (buf and count + len(s.split()) > max_words):
                if buf:
                    final.append(dict(c, text=" ".join(buf)))
                buf, count = [], 0
            if s is not None:
                buf.append(s)
                count += len(s.split())

    # 4) merge tiny chunks into the previous chunk of the same section/page; re-index
    merged: List[Dict] = []
    for c in final:
        if merged and len(c["text"].split()) < min_words and merged[-1]["section"] == c["section"] \
                and len(merged[-1]["text"].split()) + len(c["text"].split()) <= max_words * 1.3:
            merged[-1]["text"] += "\n" + c["text"]
        else:
            merged.append(dict(c))
    for i, c in enumerate(merged):
        c["idx"] = i
        c["chunk_id"] = f"{doc_id}:{i}"
    return merged
