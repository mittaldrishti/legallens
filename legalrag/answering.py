"""Grounded answering: LLM when configured, otherwise extractive; always with citations, confidence and checks."""
import re
from typing import Dict, List, Optional

from . import llm, neural
from .text import sentences, tokens

ABSTAIN_COVERAGE = 0.34
SYSTEM = (
    "You are LegalLens, a legal-document research assistant (not a lawyer). Answer ONLY from the numbered "
    "sources. Cite every factual claim inline as [1], [2]. If the sources do not contain the answer, say "
    "'The documents do not say' and stop. Quote exact numbers, durations and party names. Keep it concise: "
    "a direct answer first, then up to 4 short bullets. Never invent clauses or law. Do not give legal advice."
)


def rewrite_followup(question: str, history: List[Dict]) -> str:
    """Make short / pronoun follow-ups self-contained for retrieval."""
    if not history:
        return question
    prev = next((h["content"] for h in reversed(history) if h.get("role") == "user"), "")
    short = len(question.split()) <= 5
    pron = re.match(r"\s*(and|also|what about|how about|but)\b", question, re.I) or \
        re.search(r"\b(it|its|they|them|their|those|these|that one|the same)\b", question, re.I)
    if prev and (short or pron) and prev.strip().lower() != question.strip().lower():
        return f"{prev.strip()} {question.strip()}"
    return question


def _extractive(question: str, hits: List[Dict], max_sent: int = 4) -> Dict:
    q = set(tokens(question))
    cands = []
    for rank, h in enumerate(hits, 1):
        for s in sentences(h["text"]):
            st = set(tokens(s))
            if not st or len(s.split()) < 5:
                continue
            ov = len(q & st) / max(1, len(q))
            if ov == 0:
                continue
            bonus = 0.0
            if re.search(r"how (?:much|long|many)|amount|period|fees?|price|cost|salary|rent|notice|days|months|years", question, re.I) and re.search(r"\d", s):
                bonus += 0.15
            if re.search(r"how much|fees?|price|cost|salary|rent|pay", question, re.I) and re.search(r"USD|INR|EUR|GBP|Rs\.?|\$|₹", s):
                bonus += 0.25
            cands.append((ov * 1.0 + bonus + (0.25 / rank) + min(0.1, len(s.split()) / 400), rank, s))
    cands.sort(key=lambda x: -x[0])
    if cands:  # drop weakly related sentences so the answer stays focused
        cands = [c for c in cands if c[0] >= 0.62 * cands[0][0]]
    picked, seen = [], set()
    for sc, rank, s in cands:
        key = s.lower()[:60]
        if key in seen:
            continue
        seen.add(key)
        picked.append((rank, s))
        if len(picked) >= max_sent:
            break
    if not picked:
        return {"answer": "", "used": []}
    picked.sort(key=lambda x: x[0])
    lead = picked[0]
    body = [f"**{lead[1].strip()}** [{lead[0]}]"]
    body += [f"- {s.strip()} [{r}]" for r, s in picked[1:]]
    return {"answer": "\n".join(body), "used": sorted({r for r, _ in picked})}


NLI_THRESHOLD = 0.5


def verify(answer: str, hits: List[Dict], use_nli: bool = True) -> Dict:
    """Groundedness check. Default: every cited sentence must lexically overlap its cited source.
    If an NLI model is configured (LEGALRAG_NLI), a claim must also be ENTAILED by the cited passages;
    this catches fluent claims that reuse the source's words but change its meaning (e.g. 30 days -> 90 days)."""
    n = len(hits)
    claims, supported, bad = 0, 0, []
    nli_on = use_nli and neural.nli_model() is not None
    contradicted = []
    for line in re.split(r"\n+", answer):
        for sent in sentences(line):
            cites = [int(c) for c in re.findall(r"\[(\d+)\]", sent)]
            content = set(tokens(re.sub(r"\[\d+\]", "", sent)))
            if len(content) < 4:
                continue
            claims += 1
            if not cites:
                bad.append(sent[:90])
                continue
            if any(c < 1 or c > n for c in cites):
                bad.append(sent[:90])
                continue
            src = set().union(*[set(tokens(hits[c - 1]["text"])) for c in cites])
            lexical_ok = len(content & src) / len(content) >= 0.5
            if nli_on:
                premise = " ".join(hits[c - 1]["text"] for c in cites)
                ent = neural.entailment(premise, re.sub(r"\[\d+\]", "", sent).strip())
                if ent is not None:
                    if ent >= NLI_THRESHOLD:
                        supported += 1
                    else:
                        bad.append(sent[:90])
                        contradicted.append({"claim": sent[:120], "entailment": round(ent, 2)})
                    continue
            if lexical_ok:
                supported += 1
            else:
                bad.append(sent[:90])
    return {"claims": claims, "supported": supported, "ratio": round(supported / claims, 2) if claims else 1.0,
            "unsupported": bad[:3], "method": "nli+citation" if nli_on else "lexical", "weak_entailment": contradicted[:3]}


def confidence(hits: List[Dict], trace: Dict) -> float:
    if not hits:
        return 0.0
    cov = trace.get("query_coverage", 0.0)
    top = hits[0]
    c = 0.55 * cov + 0.30 * top.get("coverage", 0) + 0.15 * min(1.0, top["score"])
    return round(max(0.02, min(0.98, c)), 2)


def suggest_followups(question: str, hits: List[Dict]) -> List[str]:
    secs = [h["section"] for h in hits[:3]]
    out = []
    for s in secs:
        s = re.sub(r"^[\dIVXivx\.\)]+\s*", "", s).strip()
        if s and s.lower() not in question.lower() and len(s) < 40:
            out.append(f"What does the {s.lower()} section say in detail?")
    out.append("Are there any risks in this clause for me?")
    out.append("Summarise the obligations of each party.")
    return list(dict.fromkeys(out))[:3]


def answer(question: str, hits: List[Dict], trace: Dict, history: Optional[List[Dict]] = None, use_llm: bool = True, override: Optional[Dict] = None) -> Dict:
    steps = trace.setdefault("steps", [])
    conf = confidence(hits, trace)
    if not hits or trace.get("query_coverage", 0) < ABSTAIN_COVERAGE:
        steps.append({"name": "Abstain", "detail": f"Evidence too weak (query coverage {trace.get('query_coverage', 0):.0%} < {ABSTAIN_COVERAGE:.0%}); no answer generated."})
        return {"answer": "**I couldn't find this in the selected documents.** The passages below are the closest matches, but they don't clearly address the question. Try rephrasing, or make sure the right document is in scope.",
                "mode": "abstained", "confidence": conf, "groundedness": None, "followups": [], "cited": []}
    mode, text = "extractive", ""
    p = llm.provider(override) if use_llm else None
    if p:
        evidence = "\n\n".join(f"[{i}] ({h['document']}, {h['section']}, p.{h['page']})\n{h['text']}" for i, h in enumerate(hits, 1))
        msgs = [{"role": m["role"], "content": m["content"]} for m in (history or [])[-6:] if m.get("role") in ("user", "assistant")]
        msgs.append({"role": "user", "content": f"Sources:\n{evidence}\n\nQuestion: {question}"})
        try:
            text = llm.complete(SYSTEM, msgs, override=override)
            mode = f"{p['name']}:{p['model']}"
            steps.append({"name": "Generate", "detail": f"LLM ({p['name']} / {p['model']}) answered from {len(hits)} numbered sources."})
        except Exception as exc:
            steps.append({"name": "Generate", "detail": f"LLM call failed ({type(exc).__name__}); used extractive answer instead."})
    if not text:
        ex = _extractive(question, hits)
        text = ex["answer"]
        if text:
            steps.append({"name": "Generate", "detail": "Extractive mode: selected the sentences that best match the question, each tied to its source passage."})
    if not text:
        return {"answer": "**I couldn't find this in the selected documents.**", "mode": "abstained", "confidence": conf,
                "groundedness": None, "followups": [], "cited": []}
    g = verify(text, hits)
    steps.append({"name": "Verify", "detail": f"Groundedness check (" + g["method"] + f"): {g['supported']}/{g['claims']} cited claims are supported by their source text."})
    cited = sorted({int(c) for c in re.findall(r"\[(\d+)\]", text) if 1 <= int(c) <= len(hits)})
    if g["ratio"] < 0.5 and g["claims"] >= 2:
        conf = round(conf * 0.6, 2)
    return {"answer": text, "mode": mode, "confidence": conf, "groundedness": g, "cited": cited,
            "followups": suggest_followups(question, hits)}
