"""Drafting-quality checks a careful reviewer would do by hand."""
import re
from collections import Counter
from typing import Dict, List

from .clauses import NUM_WORDS
from .text import sentences

VAGUE = [
    (r"\breasonabl[ey]\b", "reasonable"), (r"\bpromptly\b", "promptly"), (r"\bas soon as (?:possible|practicable)\b", "as soon as possible"),
    (r"\bbest efforts\b|\bbest endeavou?rs\b", "best efforts"), (r"\bfrom time to time\b", "from time to time"),
    (r"\bmaterial(?:ly)?\b", "material"), (r"\bsubstantial(?:ly)?\b", "substantial"), (r"\bappropriate\b", "appropriate"),
    (r"\btimely\b", "timely"), (r"\bsatisfactor(?:y|ily)\b", "satisfactory"), (r"\band/or\b", "and/or"),
    (r"\bsuch other\b|\bany other\b", "any other / such other"),
]
CAP_STOP = set("""Agreement Section Article Clause Schedule Annex Party Parties Effective Date January February March April May June July August
September October November December Confidential Information Services India Delaware Indian State Courts Court Act Law Laws Pvt Ltd Inc
Corp LLC Notices Signed Name Title The This That These Those Each Either Neither Any All No Notwithstanding Subject Except Failing Within
Upon If In For By As At On To Of And Or An A It Its United States USA Statement Work Termination""".split())


def _chunk_ref(c):
    return {"chunk_id": c["chunk_id"], "page": c["page"], "page_estimated": c.get("page_estimated", False), "section": c["section"]}


def check(chunks: List[Dict], facts: List[Dict]) -> Dict:
    full = "\n".join(c["text"] for c in chunks)
    issues = []

    # 1) number words that disagree with the digits next to them:  "thirty (20) days"
    for c in chunks:
        for m in re.finditer(r"(?<![\w-])(" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r")\s*\(\s*(\d+)\s*\)", c["text"], re.I):
            if NUM_WORDS[m.group(1).lower()] != int(m.group(2)):
                issues.append({"kind": "Number mismatch", "severity": "high", "text": m.group(0),
                               "detail": f"The words say {NUM_WORDS[m.group(1).lower()]} but the figure says {m.group(2)}.", **_chunk_ref(c)})

    # 2) broken cross-references:  "Section 14" when the document has sections 1..13
    nums = set()
    for c in chunks:
        m = re.match(r"^\s*(?:article|section|clause)?\s*(\d{1,2})[\.\)\s]", c["section"], re.I)
        if m:
            nums.add(int(m.group(1)))
        for mm in re.finditer(r"(?m)^\s*(\d{1,2})\.\d", c["text"]):
            nums.add(int(mm.group(1)))
    if nums:
        for c in chunks:
            for m in re.finditer(r"\b(?:Section|Clause|Article)\s+(\d{1,2})(?:\.\d+)*", c["text"]):
                if int(m.group(1)) not in nums:
                    issues.append({"kind": "Broken cross-reference", "severity": "high", "text": m.group(0),
                                   "detail": f"No section {m.group(1)} found (document has sections {min(nums)}–{max(nums)}).", **_chunk_ref(c)})

    # 3) defined terms never defined: Capitalised words used 3+ times mid-sentence without ("Term") / "Term" means
    defined = set()
    for m in re.finditer(r"[“\"]([A-Z][A-Za-z\- ]{2,40})[”\"]", full):
        defined.update(m.group(1).split())
        defined.add(m.group(1))
    parties = " ".join(f["value"] for f in facts if f["label"] in ("Party A", "Party B", "Defined roles"))
    counts = Counter()
    for sent in sentences(full):
        for m in re.finditer(r"(?<![\.\?\!]\s)(?<!^)\b([A-Z][a-z]{3,})\b", sent):
            w = m.group(1)
            if m.start() == 0 or w in CAP_STOP or w in defined or w in parties:
                continue
            counts[w] += 1
    for w, n in counts.most_common(8):
        if n >= 3:
            issues.append({"kind": "Possibly undefined term", "severity": "low", "text": w, "detail": f"“{w}” is capitalised like a defined term ({n}×) but is not defined in quotes. Check it.", "chunk_id": None, "page": None, "section": ""})

    # 4) vague language
    vague = []
    for rx, label in VAGUE:
        hits = []
        for c in chunks:
            t = re.sub(r"\s+", " ", c["text"])
            for m in re.finditer(rx, t, re.I):
                s0 = max(0, t.rfind(".", 0, m.start()) + 1)
                hits.append((c, t[s0:s0 + 220].strip()))
        if hits:
            c, ex = hits[0]
            vague.append({"term": label, "count": len(hits), "example": ex, **_chunk_ref(c)})
    vague.sort(key=lambda v: -v["count"])

    # 5) readability + long sentences
    sents = []
    for c in chunks:
        for s in sentences(c["text"]):
            sents.append((s, c))
    nwords = sum(len(s.split()) for s, _ in sents) or 1
    syll = sum(_syllables(w) for s, _ in sents for w in re.findall(r"[A-Za-z]+", s)) or 1
    asl = nwords / max(1, len(sents))
    flesch = round(206.835 - 1.015 * asl - 84.6 * (syll / nwords), 1)
    longs = [{"text": s[:400], "words": len(s.split()), **_chunk_ref(c)} for s, c in sents if len(s.split()) > 60]
    longs.sort(key=lambda x: -x["words"])
    grade = "Very hard (typical legalese)" if flesch < 30 else "Hard" if flesch < 50 else "Fairly readable" if flesch < 70 else "Easy"
    return {"issues": issues, "vague": vague[:10], "long_sentences": longs[:8],
            "readability": {"flesch": flesch, "avg_sentence_words": round(asl, 1), "label": grade, "sentences": len(sents)},
            "score": max(0, 100 - 15 * sum(i["severity"] == "high" for i in issues) - 4 * sum(i["severity"] == "low" for i in issues)
                         - 2 * min(10, len(vague)) - 3 * min(5, len(longs)))}


def _syllables(word: str) -> int:
    w = word.lower()
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups)
    if w.endswith("e") and n > 1:
        n -= 1
    return max(1, n)
