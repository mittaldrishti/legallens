"""True document-to-document comparison: section alignment, word-level redline and clause deltas."""
import difflib
import html
import re
from typing import Dict, List

from sklearn.feature_extraction.text import TfidfVectorizer

SEV = {"high": 3, "medium": 2, "low": 1, None: 0}


def _sections(chunks: List[Dict]) -> List[Dict]:
    secs, order = {}, []
    for c in chunks:
        key = c["section"]
        if key not in secs:
            secs[key] = {"title": key, "text": "", "page": c["page"], "chunk_id": c["chunk_id"]}
            order.append(key)
        secs[key]["text"] += ("\n" if secs[key]["text"] else "") + c["text"]
    return [secs[k] for k in order]


def _word_diff(a: str, b: str) -> str:
    ta, tb = re.findall(r"\S+|\s+", a), re.findall(r"\S+|\s+", b)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(html.escape("".join(ta[i1:i2])))
        else:
            if i2 > i1:
                out.append("<del>" + html.escape("".join(ta[i1:i2])) + "</del>")
            if j2 > j1:
                out.append("<ins>" + html.escape("".join(tb[j1:j2])) + "</ins>")
    return "".join(out)


def redline(a: str, b: str) -> str:
    """HTML redline. Sentences are diffed first; only sentences that are mostly the same get a word-level
    diff, so heavily rewritten sentences show as one clean deletion + insertion instead of word soup."""
    a, b = re.sub(r"\s+", " ", a).strip(), re.sub(r"\s+", " ", b).strip()
    sa, sb = re.split(r"(?<=[\.;])\s+", a), re.split(r"(?<=[\.;])\s+", b)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, sa, sb, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(html.escape(" ".join(sa[i1:i2])))
            continue
        old, new = sa[i1:i2], sb[j1:j2]
        used = set()
        for o in old:  # pair each old sentence with its best new sentence if they are similar enough
            best, best_r = None, 0.0
            for k, n in enumerate(new):
                if k in used:
                    continue
                r = difflib.SequenceMatcher(None, o.lower(), n.lower()).ratio()
                if r > best_r:
                    best, best_r = k, r
            if best is not None and best_r >= 0.55:
                used.add(best)
                out.append(_word_diff(o, new[best]))
            else:
                out.append("<del>" + html.escape(o) + "</del>")
        for k, n in enumerate(new):
            if k not in used:
                out.append("<ins>" + html.escape(n) + "</ins>")
    return " ".join(out)


def compare_docs(chunks_a: List[Dict], chunks_b: List[Dict], analysis_a: Dict, analysis_b: Dict,
                 name_a: str, name_b: str) -> Dict:
    A, B = _sections(chunks_a), _sections(chunks_b)
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english").fit([s["text"] for s in A + B])
    XA, XB = vec.transform([s["text"] for s in A]), vec.transform([s["text"] for s in B])
    sim = (XA @ XB.T).toarray()
    # headings carry strong signal for clause alignment ("4. Termination" <-> "4. Termination")
    from legalrag.text import tokens as _tk
    def _title_sim(x, y):
        tx, ty = set(_tk(re.sub(r"^[\d\.\s]+", "", x))), set(_tk(re.sub(r"^[\d\.\s]+", "", y)))
        return len(tx & ty) / max(1, len(tx | ty)) if tx and ty else 0.0
    for i in range(len(A)):
        for j in range(len(B)):
            sim[i, j] = 0.55 * sim[i, j] + 0.45 * _title_sim(A[i]["title"], B[j]["title"])
    pairs = sorted(((sim[i, j], i, j) for i in range(len(A)) for j in range(len(B))), reverse=True)
    used_a, used_b, matches = set(), set(), []
    for s, i, j in pairs:
        if s < 0.22:
            break
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        matches.append((i, j, float(s)))
    rows = []
    for i, j, s in sorted(matches, key=lambda m: m[1]):
        a, b = A[i], B[j]
        norm = lambda t: re.sub(r"\s+", " ", t).strip().lower()
        same = norm(a["text"]) == norm(b["text"])
        ratio = difflib.SequenceMatcher(None, norm(a["text"]), norm(b["text"])).ratio()
        rows.append({"status": "identical" if same else "modified", "title_a": a["title"], "title_b": b["title"],
                     "similarity": round(ratio, 3), "page_a": a["page"], "page_b": b["page"],
                     "chunk_a": a["chunk_id"], "chunk_b": b["chunk_id"],
                     "redline": None if same else redline(a["text"], b["text"]),
                     "text_a": a["text"] if same else None})
    for i, a in enumerate(A):
        if i not in used_a:
            rows.append({"status": "removed", "title_a": a["title"], "title_b": None, "similarity": 0, "page_a": a["page"], "page_b": None,
                         "chunk_a": a["chunk_id"], "chunk_b": None, "redline": "<del>" + html.escape(a["text"]) + "</del>", "text_a": None})
    for j, b in enumerate(B):
        if j not in used_b:
            rows.append({"status": "added", "title_a": None, "title_b": b["title"], "similarity": 0, "page_a": None, "page_b": b["page"],
                         "chunk_a": None, "chunk_b": b["chunk_id"], "redline": "<ins>" + html.escape(b["text"]) + "</ins>", "text_a": None})
    order = {"modified": 0, "removed": 1, "added": 2, "identical": 3}
    rows.sort(key=lambda r: (order[r["status"]], -(1 - r["similarity"])))

    # key facts delta
    fa = {f["label"]: f["value"] for f in analysis_a["facts"]}
    fb = {f["label"]: f["value"] for f in analysis_b["facts"]}
    facts = []
    for label in list(dict.fromkeys(list(fa) + list(fb))):
        va, vb = fa.get(label), fb.get(label)
        facts.append({"label": label, "a": va, "b": vb, "changed": (va or "").lower() != (vb or "").lower()})

    # clause-type risk delta
    def worst(analysis):
        d = {}
        for f in analysis["review"]["findings"]:
            if SEV[f["severity"]] > SEV[d.get(f["clause"])]:
                d[f["clause"]] = f["severity"]
        return d
    wa, wb = worst(analysis_a), worst(analysis_b)
    clause_delta = []
    for cl in sorted(set(wa) | set(wb)):
        sa, sb = wa.get(cl), wb.get(cl)
        trend = "same" if sa == sb else ("riskier" if SEV[sb] > SEV[sa] else "safer")
        clause_delta.append({"clause": cl, "a": sa or "absent", "b": sb or "absent", "trend": trend})
    clause_delta.sort(key=lambda r: {"riskier": 0, "safer": 1, "same": 2}[r["trend"]])
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in order}
    sa_, sb_ = analysis_a["review"]["risk_score"], analysis_b["review"]["risk_score"]
    verdict = (f"{name_b} scores {abs(sb_ - sa_)} points {'riskier' if sb_ > sa_ else 'safer'} than {name_a}."
               if sb_ != sa_ else "Both documents have the same overall risk score.")
    return {"a": name_a, "b": name_b, "rows": rows, "counts": counts, "facts": facts, "clause_delta": clause_delta,
            "risk": {"a": sa_, "b": sb_}, "verdict": verdict}
