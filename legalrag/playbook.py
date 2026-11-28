"""Playbook compliance: editable company-policy rules checked against the document (pass / fail / not applicable).

Rule types
  require_regex : the pattern must appear somewhere                     {pattern}
  forbid_regex  : the pattern must NOT appear                           {pattern}
  min_duration  : sentences matching `context` must give >= min_days    {context, min_days}
  max_duration  : sentences matching `context` must give <= max_days    {context, max_days}
  allowed_law   : governing law must be one of a list                   {allowed: [..]}
"""
import re
from typing import Dict, List

from .clauses import durations
from .text import sentences

DEFAULT_PLAYBOOK: List[Dict] = [
    {"id": "liab_cap", "name": "Liability is capped", "type": "require_regex",
     "pattern": r"(shall not exceed|capped at|limited to[^.]{0,60}(?:fees|amount|paid))", "severity": "high",
     "applies_to": ["Service / Master Agreement", "License / Software Agreement", "Sale / Purchase Agreement", "General Contract"],
     "fix": "Add a cap equal to fees paid in the previous 12 months."},
    {"id": "no_unlimited", "name": "No unlimited liability or indemnity", "type": "forbid_regex",
     "pattern": r"(unlimited liabilit|liability is unlimited|without limit|uncapped)", "severity": "high",
     "fix": "Replace unlimited exposure with a monetary cap."},
    {"id": "no_sole_discretion_term", "name": "No termination at sole discretion or without notice", "type": "forbid_regex",
     "pattern": r"(terminat[^.]{0,120}sole discretion|without cause and without (?:prior )?notice|terminate[^.]{0,60}without (?:prior )?notice)", "severity": "high",
     "fix": "Require written notice and a cure period."},
    {"id": "pay_30", "name": "Payment terms of at least 30 days", "type": "min_duration",
     "context": r"(invoice|payment|pay\b|pays)", "min_days": 30, "severity": "medium",
     "fix": "Negotiate net-30 payment terms."},
    {"id": "term_notice_30", "name": "Termination notice of at least 30 days", "type": "min_duration",
     "context": r"(terminat)[^.]{0,120}notice|notice[^.]{0,120}(terminat)", "min_days": 30, "severity": "medium",
     "fix": "Ask for at least 30 days' written notice."},
    {"id": "renew_opt_out", "name": "Non-renewal opt-out window of 60 days or less", "type": "max_duration",
     "context": r"(non-?renewal|renew)", "max_days": 60, "severity": "medium",
     "fix": "Shorten the opt-out window to 30 days."},
    {"id": "noncompete_12m", "name": "Non-compete lasts 12 months or less", "type": "max_duration",
     "context": r"(compet)", "max_days": 365, "severity": "high",
     "fix": "Limit the restriction to 6-12 months."},
    {"id": "conf_survival", "name": "Confidentiality is not perpetual", "type": "forbid_regex",
     "pattern": r"(confidential[^.]{0,120}(perpetual|in perpetuity|indefinite)|(perpetual|in perpetuity|indefinite)[^.]{0,80}confidential|secret[^.]{0,60}indefinite)", "severity": "medium",
     "fix": "Limit confidentiality to 2-5 years after termination."},
    {"id": "no_unilateral", "name": "No unilateral right to change terms", "type": "forbid_regex",
     "pattern": r"(reserves? the right to (?:modify|amend|change|revise)[^.]{0,80}(?:at any time|from time to time)|may (?:modify|amend|change) (?:this|these)[^.]{0,60}(?:at any time|without))", "severity": "high",
     "fix": "Changes must be agreed in writing by both parties."},
    {"id": "law_ok", "name": "Governing law is an approved jurisdiction", "type": "allowed_law",
     "allowed": ["India", "England", "Singapore", "New York"], "severity": "medium",
     "fix": "Move governing law to an approved jurisdiction."},
    {"id": "breach_notice", "name": "Data-breach notification deadline present", "type": "require_regex",
     "pattern": r"breach[^.]{0,100}(hours|days)", "applies_to": ["Service / Master Agreement", "License / Software Agreement"], "severity": "medium",
     "fix": "Require breach notification within 48-72 hours."},
    {"id": "no_penalty", "name": "No 'penalty' wording", "type": "forbid_regex",
     "pattern": r"\bpenalt(y|ies)\b", "severity": "low", "fix": "Use liquidated damages tied to genuine loss."},
]


def _find(chunks, rx):
    r = re.compile(rx, re.I)
    for c in chunks:
        t = re.sub(r"\s+", " ", c["text"])
        m = r.search(t)
        if m:
            s0 = max(0, t.rfind(".", 0, m.start()) + 1)
            e0 = t.find(".", m.end())
            return c, t[s0:(e0 + 1 if e0 > 0 else len(t))].strip()
    return None, None


def evaluate(chunks: List[Dict], rules: List[Dict], doc_type: str, facts: List[Dict]) -> List[Dict]:
    out = []
    for r in rules:
        res = {"id": r.get("id"), "name": r["name"], "severity": r.get("severity", "medium"), "fix": r.get("fix", ""),
               "status": "na", "evidence": None, "chunk_id": None, "page": None, "message": ""}
        if r.get("applies_to") and doc_type not in r["applies_to"]:
            res["message"] = f"Not applicable to {doc_type}."
            out.append(res)
            continue
        t = r["type"]
        try:
            if t == "require_regex":
                c, ev = _find(chunks, r["pattern"])
                res.update(status="pass" if c else "fail", evidence=ev, message="Found." if c else "Not found in the document.")
            elif t == "forbid_regex":
                c, ev = _find(chunks, r["pattern"])
                res.update(status="fail" if c else "pass", evidence=ev, message="Prohibited wording present." if c else "Not present.")
            elif t in ("min_duration", "max_duration"):
                ctx = re.compile(r["context"], re.I)
                seen = []
                for c in chunks:
                    for s in sentences(c["text"]):
                        if ctx.search(s):
                            for d in durations(s):
                                if t == "max_duration" or not re.search(r"initial term|term of this", s, re.I):
                                    seen.append((d["days"], d["text"], s, c))
                if not seen:
                    res.update(status="na", message="No matching duration found.")
                elif t == "min_duration":
                    best = max(seen, key=lambda x: x[0])
                    ok = best[0] >= r["min_days"]
                    res.update(status="pass" if ok else "fail", evidence=best[2][:300], chunk_id=best[3]["chunk_id"], page=best[3]["page"],
                               message=f"Longest period found: {best[1]} (needs ≥ {r['min_days']} days).")
                else:
                    worst = max(seen, key=lambda x: x[0])
                    ok = worst[0] <= r["max_days"]
                    res.update(status="pass" if ok else "fail", evidence=worst[2][:300], chunk_id=worst[3]["chunk_id"], page=worst[3]["page"],
                               message=f"Longest period found: {worst[1]} (limit {r['max_days']} days).")
                if res["chunk_id"] is None and res["evidence"] is None:
                    pass
            elif t == "allowed_law":
                law = next((f for f in facts if f["label"] == "Governing law"), None)
                if not law:
                    res.update(status="na", message="No governing law detected.")
                else:
                    ok = any(a.lower() in law["value"].lower() for a in r["allowed"])
                    res.update(status="pass" if ok else "fail", evidence=law["value"], chunk_id=law["chunk_id"], page=law["page"],
                               message=f"Governing law: {law['value']}.")
        except re.error as exc:
            res.update(status="na", message=f"Invalid rule pattern: {exc}")
        if res["evidence"] and res["chunk_id"] is None and t in ("require_regex", "forbid_regex"):
            c, _ = _find(chunks, r["pattern"])
            if c:
                res["chunk_id"], res["page"] = c["chunk_id"], c["page"]
        out.append(res)
    return out


def summary(results: List[Dict]) -> Dict:
    p = sum(r["status"] == "pass" for r in results)
    f = sum(r["status"] == "fail" for r in results)
    n = sum(r["status"] == "na" for r in results)
    return {"pass": p, "fail": f, "na": n, "compliance": round(100 * p / (p + f)) if (p + f) else None}
