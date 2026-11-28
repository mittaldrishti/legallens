"""Perspective-aware risk.

A clause that is "risky" for a client can be perfectly good for a provider. We infer WHICH SIDE a clause favours
from who is the grammatical subject and what the verb does to them:
  right verbs   (may, reserves the right, entitled)       -> benefit the subject
  burden verbs  (shall, must, agrees, assigns, waives...) -> burden the subject
  protection    (shall not be liable, disclaims...)       -> benefit the subject
Roles are grouped into two sides: 'provider' (the party that supplies / holds power) and 'client' (the party that
receives / depends). Then severity is adjusted for the side the user says they are on.
"""
import re
from typing import Dict, List

PROVIDER_ROLES = ["provider", "company", "employer", "landlord", "lessor", "licensor", "supplier", "seller", "lender",
                  "disclosing party", "vendor", "service provider", "owner", "principal"]
CLIENT_ROLES = ["client", "customer", "employee", "tenant", "lessee", "licensee", "buyer", "borrower", "receiving party",
                "recipient", "purchaser", "consultant"]
_ROLE_RX = re.compile(r"\b(" + "|".join(sorted(PROVIDER_ROLES + CLIENT_ROLES, key=len, reverse=True)) + r")\b", re.I)
_MUTUAL = re.compile(r"\b(each party|either party|both parties|the parties|mutual(?:ly)?)\b", re.I)
_RIGHT = re.compile(r"^(?:\W|\w){0,25}?\b(may|reserves? the right|is entitled|are entitled|shall have the right|can)\b", re.I)
_PROTECT = re.compile(r"(shall not be liable|not be liable|no liability|disclaims?|not responsible|excluded from liability)", re.I)
_RESTRICTED = re.compile(r"\b(?:may|can)\b(?:\s+\w+){0,3}\s+only\b|\bonly\s+(?:may|if|for)\b", re.I)
_BURDEN = re.compile(r"\b(shall(?! not be liable)|must|agrees? to|undertakes?|hereby assigns?|assigns?|waives?|indemnif\w+|only|liability is unlimited|shall not)\b", re.I)


def side_of(role: str) -> str:
    r = role.lower()
    return "provider" if r in PROVIDER_ROLES else "client"


def sentence_effect(sent: str, skip_roles=()):
    """Return (kind, side) where kind is 'benefit' or 'burden' for the side of the first role subject, or None."""
    if _MUTUAL.search(sent) and not _ROLE_RX.search(sent):
        return None
    for m in _ROLE_RX.finditer(sent):
        if m.group(1).lower() in skip_roles:
            continue
        side = side_of(m.group(1))
        tail = sent[m.end():m.end() + 140]
        tail_l = tail.lower()
        if _PROTECT.search(tail):
            return ("benefit", side, m.group(1))
        if (tail_l.startswith("'s") or tail_l.startswith("\u2019s")) and re.search(r"unlimited|without limit", tail, re.I):
            return ("burden", side, m.group(1))
        if _RESTRICTED.search(tail[:90]):
            return ("burden", side, m.group(1))
        if _RIGHT.search(tail):
            return ("benefit", side, m.group(1))
        if _BURDEN.search(tail):
            return ("burden", side, m.group(1))
        return None
    return None


def infer_favours(text: str) -> Dict:
    """Return {'side': provider|client|mutual|unclear, 'score': net, 'why': str}."""
    sc = {"provider": 0, "client": 0}
    why = []
    for sent in re.split(r"(?<=[\.;])\s+", text):
        e = sentence_effect(sent)
        if not e:
            continue
        kind, side, role = e
        other = "client" if side == "provider" else "provider"
        if kind == "benefit":
            sc[side] += 1; why.append(f"{role} holds a right or protection")
        else:
            sc[other] += 1; why.append(f"{role} is burdened")
    net = sc["provider"] - sc["client"]
    if _MUTUAL.search(text) and abs(net) < 2:
        return {"side": "mutual", "score": net, "why": "Applies to both parties."}
    if net >= 1:
        return {"side": "provider", "score": net, "why": "; ".join(why[:2])}
    if net <= -1:
        return {"side": "client", "score": net, "why": "; ".join(why[:2])}
    return {"side": "unclear", "score": 0, "why": ""}


_ORDER = ["low", "medium", "high"]


def adjust(sev: str, favours: str, me: str) -> (str, str):
    """Shift severity one step for the chosen side. me in {'neutral','provider','client'}."""
    if me == "neutral" or favours in ("mutual", "unclear"):
        return sev, "neutral"
    i = _ORDER.index(sev)
    if favours == me:
        return _ORDER[max(0, i - 1)], "for_you"
    return _ORDER[min(2, i + 1)] if i >= 1 else sev, "against_you"


def rescore_review(review: Dict, me: str) -> Dict:
    """Return a copy of the review with severities, counts and the overall score adjusted for `me`."""
    if me == "neutral":
        return review
    findings = []
    for f in review["findings"]:
        sev, tag = adjust(f["severity"], f.get("favours", {}).get("side", "unclear"), me)
        findings.append(dict(f, severity=sev, base_severity=f["severity"], effect=tag))
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: (order[f["severity"]], f["clause"]))
    high = sum(1 for f in findings if f["severity"] == "high")
    med = sum(1 for f in findings if f["severity"] == "medium")
    pts = high * 14 + med * 6 + sum({"high": 10, "medium": 5, "low": 2}[m["severity"]] for m in review["missing"])
    score = round(100 * (1 - 2.718281828 ** (-pts / 55)))
    grade = "Low" if score < 20 else "Moderate" if score < 45 else "Elevated" if score < 70 else "High"
    out = dict(review, findings=findings, risk_score=score, risk_grade=grade)
    out["counts"] = {"high": high, "medium": med, "low": sum(1 for f in findings if f["severity"] == "low"),
                     "missing": len(review["missing"])}
    out["perspective"] = me
    return out
