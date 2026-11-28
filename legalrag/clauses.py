"""Clause detection and explainable risk scoring.

Each clause type has detection patterns plus *signals*: regexes that add risk points and carry a
plain-English reason and a suggested fix. The score is a transparent sum, never a black box.
severity: 0-1 pts -> low, 2 -> medium, >=3 -> high.
"""
import re
from typing import Dict, List

from .perspective import infer_favours
from .text import sentences

NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
             "forty-five": 45, "sixty": 60, "ninety": 90, "hundred": 100, "one hundred eighty": 180}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
NUM_WORDS.update({"thirteen": 13, "fourteen": 14, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "seventy": 70, "eighty": 80, "fifty": 50})
for _t, _tv in _TENS.items():
    NUM_WORDS[_t] = _tv
    for _u, _uv in _UNITS.items():
        NUM_WORDS[f"{_t}-{_u}"] = _tv + _uv
        NUM_WORDS[f"{_t} {_u}"] = _tv + _uv
_NUMW = "|".join(sorted(NUM_WORDS, key=len, reverse=True))
DURATION_RE = re.compile(
    rf"(?:\b(?P<w>{_NUMW})\b\s*)?(?:\(\s*(?P<p>\d+)\s*\)|\b(?P<d>\d+)\b)?\s*"
    r"(?:(?:business|calendar|working)\s+)?(?P<u>days?|weeks?|months?|years?)\b", re.I)


def durations(text: str) -> List[Dict]:
    """Find durations like 'thirty (30) days', '2 years', 'six months'. Returns value + unit + days."""
    out = []
    for m in DURATION_RE.finditer(text):
        val = None
        if m.group("p"):
            val = int(m.group("p"))
        elif m.group("d"):
            val = int(m.group("d"))
        elif m.group("w"):
            val = NUM_WORDS[m.group("w").lower()]
        if val is None:
            continue
        unit = m.group("u").lower().rstrip("s")
        days = val * {"day": 1, "week": 7, "month": 30, "year": 365}[unit]
        out.append({"value": val, "unit": unit, "days": days, "text": m.group(0).strip()})
    return out


# signal: (regex, points, reason, suggestion)
CLAUSES: Dict[str, Dict] = {
    "Termination": {
        "patterns": [r"\bterminat", r"\bcancel", r"\bexpir(?:e|ation)"],
        "baseline": "Defines how and when the agreement can end.",
        "signals": [
            (r"sole discretion[^.]{0,80}terminat|terminat[^.]{0,120}sole discretion", 2, "One party may terminate at its sole discretion.", "Make termination rights mutual or require cause plus a cure period."),
            (r"terminat\w*[^.]{0,80}(?:without|no)\s+(?:cause|reason|notice)", 2, "Termination without cause or notice is allowed.", "Require at least 30 days' written notice for termination without cause."),
            (r"immediate(?:ly)?\s+(?:terminat|effect)", 1, "Immediate termination right (no cure period).", "Add a 15–30 day cure period for curable breaches."),
            (r"\b(?:either|each) party\b[^.]{0,80}terminat|mutual", -1, "Right appears to be mutual.", ""),
            (r"\bcure\b|remedy[^.]{0,40}breach", -1, "A cure period is provided.", ""),
        ],
    },
    "Indemnification": {
        "patterns": [r"\bindemnif", r"hold harmless", r"\bdefend\b[^.]{0,60}\bagainst\b"],
        "baseline": "One party compensates the other for specified losses or third-party claims.",
        "signals": [
            (r"(?:unlimited|uncapped)[^.]{0,60}(?:indemn|liab)|indemn[^.]{0,80}(?:unlimited|without limit)", 2, "Indemnity is unlimited / uncapped.", "Cap indemnity at fees paid in the last 12 months (or a fixed amount)."),
            (r"all (?:losses|claims|damages|liabilit)[^.]{0,80}(?:whether or not|arising out of|resulting from)", 1, "Indemnity scope is very broad (all losses).", "Limit to third-party claims caused by a party's breach, negligence or wilful misconduct."),
            (r"(?:the )?(?:receiving party|client|customer|employee|licensee|tenant|borrower)\s+(?:shall|will|agrees to)\s+(?:indemnify|defend)", 1, "Indemnity runs one way.", "Ask for mutual indemnification."),
            (r"\b(?:each|either) party\b[^.]{0,60}indemnif|mutual(?:ly)? indemn", -1, "Indemnity is mutual.", ""),
            (r"attorney'?s'? fees|legal fees|costs and expenses", 1, "Covers the other side's legal fees.", "Limit to reasonable, documented fees."),
        ],
    },
    "Limitation of Liability": {
        "patterns": [r"limitation of liability", r"limit(?:s|ed)? (?:of|on) (?:its )?liabilit", r"in no event[^.]{0,80}liab", r"liability[^.]{0,60}(?:shall not exceed|capped|limited to)", r"consequential damages"],
        "baseline": "Caps or excludes certain types of damages.",
        "signals": [
            (r"shall not exceed|capped at|limited to[^.]{0,60}(?:fees|amount|paid)", -1, "Liability is capped.", ""),
            (r"(?:only|solely)\s+(?:the\s+)?(?:provider|supplier|company|licensor|landlord|contractor)[^.]{0,60}(?:not|no)[^.]{0,40}liab|(?:provider|supplier|company|licensor|landlord)[^.]{0,60}shall not be liable", 2, "Liability limit protects only one party.", "Make the cap mutual and carve out gross negligence, fraud and confidentiality breach."),
            (r"unlimited liabilit|liability[^.]{0,40}unlimited", 3, "Unlimited liability.", "Insist on a monetary cap."),
            (r"no (?:liability|responsibility)[^.]{0,40}(?:whatsoever|any)", 1, "Broad exclusion of liability.", "Narrow the exclusion; keep liability for gross negligence and wilful misconduct."),
            (r"(?:gross negligence|wilful misconduct|willful misconduct|fraud)[^.]{0,60}(?:excluded|exception|carve)|except[^.]{0,60}(?:gross negligence|fraud)", -1, "Carve-outs for gross negligence / fraud exist.", ""),
        ],
    },
    "Penalty / Liquidated Damages": {
        "patterns": [r"liquidated damages", r"\bpenalt(?:y|ies)\b", r"late fee", r"\bforfeit"],
        "baseline": "Pre-agreed money consequences for breach or delay.",
        "signals": [
            (r"penalt", 2, "Uses a 'penalty'; penalty clauses may be unenforceable or one-sided.", "Frame as a genuine pre-estimate of loss (liquidated damages) and cap it."),
            (r"forfeit", 2, "Forfeiture of money or rights on breach.", "Limit forfeiture to a proportionate amount."),
            (r"(?:\d+(?:\.\d+)?)\s*%[^.]{0,40}(?:per|each|every)\s+(?:day|week)", 2, "Daily/weekly percentage charge can compound quickly.", "Cap the total at a fixed percentage of contract value."),
            (r"(?:\d+(?:\.\d+)?)\s*%[^.]{0,40}(?:per|a)\s+month", 1, "Monthly interest/late fee.", "Check that the rate is reasonable (often ≤1.5%/month)."),
        ],
    },
    "Auto-Renewal": {
        "patterns": [r"automatic(?:ally)? renew", r"auto-?renew", r"renewal term", r"successive (?:term|period)s?"],
        "baseline": "The agreement continues automatically unless cancelled.",
        "signals": [
            (r"automatic(?:ally)? renew|auto-?renew|successive", 1, "Renews automatically.", "Diarise the opt-out date or require an express renewal."),
            (r"(?:at least|no (?:later|less) than|not (?:less|later) than)\s+(?:sixty|ninety|\(?(?:60|90)\)?|one hundred)", 1, "Long advance notice (60–90+ days) is needed to stop renewal.", "Reduce the non-renewal notice period to 30 days."),
            (r"renew[^.]{0,80}(?:same|then[- ]current)\s+(?:price|rate|fees?)|increase[^.]{0,40}(?:upon|at) renewal", 1, "Fees may rise at renewal.", "Cap renewal price increases."),
        ],
    },
    "Unilateral Changes": {
        "patterns": [r"sole discretion", r"unilateral", r"without (?:prior )?notice", r"reserves? the right to (?:modify|change|amend|revise|update)", r"may (?:modify|amend|change|revise) (?:this|these|the)"],
        "baseline": "One party can change terms or act without the other's agreement.",
        "signals": [
            (r"sole (?:and absolute )?discretion", 2, "'Sole discretion' gives one party unchecked power.", "Replace with 'reasonable discretion' or require mutual written consent."),
            (r"unilateral", 1, "Unilateral right.", "Require written agreement for changes."),
            (r"without (?:prior )?(?:written )?notice", 2, "Action allowed without notice.", "Require at least 30 days' prior written notice."),
            (r"reserves? the right to (?:modify|change|amend|revise|update)[^.]{0,80}(?:at any time|from time to time)", 2, "Terms can be changed at any time.", "Changes should need notice and the other party's consent."),
        ],
    },
    "Confidentiality": {
        "patterns": [r"confidential", r"non-?disclosure", r"proprietary information", r"trade secret"],
        "baseline": "Restricts sharing of sensitive information.",
        "signals": [
            (r"perpetual|indefinite(?:ly)?|in perpetuity|forever", 1, "Confidentiality obligations never expire.", "Limit to 2–5 years after termination (trade secrets may be longer)."),
            (r"(?:only|solely)\s+(?:the\s+)?(?:receiving party|recipient|employee|contractor)[^.]{0,50}(?:bound|obligat)", 1, "Confidentiality is one-sided.", "Make confidentiality mutual."),
            (r"(?:already )?(?:publicly available|public domain|independently developed|already known)", -1, "Standard exclusions (public / independently developed) present.", ""),
            (r"compelled by law|required by (?:law|court)|legal(?:ly)? required", -1, "Allows legally compelled disclosure.", ""),
        ],
    },
    "Governing Law": {
        "patterns": [r"governed by", r"governing law", r"laws of (?:the )?(?:state|republic|india|england|singapore|country)"],
        "baseline": "Which country's or state's law applies.",
        "signals": [
            (r"laws? of (?:the )?(?:state of )?(?:delaware|new york|california|england|singapore|india|new south wales)", 0, "Jurisdiction is named.", ""),
            (r"without (?:regard|giving effect) to (?:its )?conflict", 0, "Conflict-of-law rules are excluded (standard).", ""),
        ],
    },
    "Dispute Resolution": {
        "patterns": [r"arbitrat", r"\bjurisdiction\b", r"\bvenue\b", r"mediation", r"courts? (?:of|in|at)", r"class action"],
        "baseline": "How disputes are decided and where.",
        "signals": [
            (r"binding arbitration", 1, "Binding arbitration limits court access and appeal.", "Confirm seat, rules and number of arbitrators; check cost sharing."),
            (r"waive[^.]{0,60}(?:jury|class action|right to (?:sue|appeal))|class action waiver", 2, "Waives jury trial / class action / appeal rights.", "Consider whether the waiver is acceptable."),
            (r"exclusive jurisdiction", 1, "Exclusive jurisdiction of specific courts.", "Check that the venue is practical for you."),
            (r"(?:outside|foreign)[^.]{0,40}(?:court|jurisdiction)", 1, "Foreign forum may be costly.", "Negotiate a neutral or local venue."),
            (r"mediation|good[- ]faith negotiation", -1, "Escalation by negotiation / mediation first.", ""),
        ],
    },
    "Non-Compete": {
        "patterns": [r"non-?compet", r"shall not (?:directly or indirectly )?(?:engage|compete|carry on)[^.]{0,80}(?:business|competing)", r"restrictive covenant", r"competing business"],
        "baseline": "Restricts working for or starting competing businesses.",
        "signals": [
            (r"non-?compet|restrictive covenant|competing", 1, "Restricts future work or business.", "Narrow to a defined business, territory and period."),
            (r"(?:two|three|four|five|2|3|4|5|\(2\)|\(3\)|\(5\))\s*(?:\(\d\)\s*)?years?|(?:eighteen|twenty-four|thirty-six|18|24|36)\s*(?:\(\d+\)\s*)?months?", 2, "Restriction lasts 18+ months.", "Reduce to 6–12 months."),
            (r"(?:worldwide|globally|anywhere in the world|any territory)", 1, "Geographic scope is very wide.", "Limit to territories where you actually do business."),
        ],
    },
    "Non-Solicitation": {
        "patterns": [r"non-?solicit", r"shall not (?:directly or indirectly )?solicit", r"solicit[^.]{0,60}(?:employees|customers|clients)"],
        "baseline": "Restricts poaching employees or customers.",
        "signals": [
            (r"solicit", 1, "Restricts soliciting staff or customers.", "Limit duration to 12 months and to people you worked with."),
            (r"(?:two|three|2|3)\s*(?:\(\d\)\s*)?years?", 1, "Long restriction period.", "Reduce to 12 months."),
        ],
    },
    "Intellectual Property": {
        "patterns": [r"intellectual property", r"work product", r"work made for hire", r"\bassigns?\b[^.]{0,60}(?:right|title|interest)", r"\bownership\b", r"\blicen[sc]e\b"],
        "baseline": "Who owns work product and how IP may be used.",
        "signals": [
            (r"(?:hereby )?assigns?[^.]{0,80}(?:all|any)[^.]{0,40}(?:right|title|interest)", 1, "Assigns IP rights to the other party.", "Limit assignment to deliverables created for this project."),
            (r"(?:pre-?existing|background|prior)[^.]{0,60}(?:assign|owned by|belong)", 2, "May transfer pre-existing IP.", "Carve out pre-existing and background IP."),
            (r"perpetual,? (?:irrevocable|worldwide)|irrevocable,? (?:perpetual|worldwide)", 1, "Broad perpetual / irrevocable licence.", "Limit licence scope, field and duration."),
            (r"retains? (?:all )?(?:right|ownership)|remain(?:s)? the (?:sole )?property", -1, "Each party keeps its own IP.", ""),
        ],
    },
    "Payment Terms": {
        "patterns": [r"\bpayment", r"\binvoice", r"\bfees?\b", r"\bsalary\b", r"\brent\b", r"\binterest\b"],
        "baseline": "How much is paid, when, and what happens if it's late.",
        "signals": [
            (r"(?:within|in)\s+(?:seven|7|ten|10|five|5)\s*(?:\(\d+\)\s*)?(?:calendar |business )?days", 1, "Short payment window (≤10 days).", "Negotiate net-30 payment terms."),
            (r"non-?refundable", 1, "Payments are non-refundable.", "Add refund rights for non-delivery or material breach."),
            (r"(?:1\.[5-9]|[2-9]|\d{2})(?:\.\d+)?\s*%\s*(?:per|a)\s+month|(?:18|24|36)\s*%\s*(?:per annum|per year|annually)", 1, "High late-payment interest.", "Cap at a statutory or market rate."),
            (r"(?:suspend|withhold)[^.]{0,60}(?:service|performance|access)", 1, "Service can be suspended for non-payment.", "Require notice and a grace period before suspension."),
            (r"set[- ]?off", 1, "Allows set-off against sums owed.", "Limit set-off to undisputed amounts."),
        ],
    },
    "Warranties & Disclaimers": {
        "patterns": [r"\bwarrant", r"\bas is\b", r"disclaims?\b", r"merchantab", r"fitness for a particular"],
        "baseline": "Promises about quality, and disclaimers of other promises.",
        "signals": [
            (r"\bas[- ]is\b", 2, "Provided 'AS IS' with no quality promise.", "Ask for a basic performance warranty."),
            (r"disclaims?[^.]{0,80}(?:all|any)[^.]{0,30}warrant|merchantab|fitness for a particular", 1, "Implied warranties are disclaimed.", "Keep at least a warranty that services are performed with reasonable skill and care."),
            (r"warrants? that[^.]{0,80}(?:comply|authority|non-?infring|professional)", -1, "Express warranties are given.", ""),
        ],
    },
    "Force Majeure": {
        "patterns": [r"force majeure", r"act(?:s)? of god", r"beyond (?:its|their|the) reasonable control"],
        "baseline": "Excuses delay or non-performance caused by extraordinary events.",
        "signals": [
            (r"(?:pandemic|epidemic|strike|labou?r)", 0, "Lists pandemics/strikes as excused events.", ""),
            (r"(?:payment|pay)[^.]{0,40}(?:excluded|not (?:be )?excused)", -1, "Payment obligations are not excused.", ""),
            (r"terminate[^.]{0,60}(?:force majeure|prolonged|exceed)|(?:\d+|thirty|sixty)\s*(?:\(\d+\)\s*)?days[^.]{0,60}force majeure", -1, "Exit right if the event lasts too long.", ""),
        ],
    },
    "Assignment": {
        "patterns": [r"\bassign(?:ment|s|ed)?\b[^.]{0,80}(?:agreement|rights|obligations)", r"\bnovat", r"change of control", r"subcontract"],
        "baseline": "Whether rights/obligations can be transferred to someone else.",
        "signals": [
            (r"(?:may|can)\s+(?:freely\s+)?assign[^.]{0,60}without[^.]{0,30}consent", 2, "One party may assign without consent.", "Require prior written consent for assignment."),
            (r"change of control", 1, "Change-of-control triggers rights.", "Check whether a merger could trigger termination."),
            (r"(?:not|neither)[^.]{0,40}assign[^.]{0,60}(?:without|prior)[^.]{0,30}consent", -1, "Assignment needs consent.", ""),
        ],
    },
    "Data Protection": {
        "patterns": [r"personal data", r"data protection", r"\bgdpr\b", r"\bdpdp", r"privacy", r"data breach", r"security incident"],
        "baseline": "How personal data is handled and protected.",
        "signals": [
            (r"gdpr|dpdp|data protection (?:act|law)|applicable data protection", -1, "References a data-protection law.", ""),
            (r"(?:sell|share|disclose)[^.]{0,50}personal (?:data|information)[^.]{0,40}(?:third part|affiliate|partner)", 2, "Personal data may be shared with third parties.", "Restrict sharing to named sub-processors with equivalent obligations."),
            (r"(?:notify|notice)[^.]{0,60}(?:breach|incident)[^.]{0,60}(?:\d+|seventy-two|forty-eight)\s*(?:\(\d+\)\s*)?hours?", -1, "Breach-notification deadline present.", ""),
        ],
    },
    "Exclusivity": {
        "patterns": [r"exclusive(?:ly)?\b", r"sole supplier", r"\bexclusivity\b", r"most favou?red"],
        "baseline": "Prevents dealing with others or locks in one provider.",
        "signals": [
            (r"exclusiv", 1, "Exclusive dealing restricts alternatives.", "Limit scope, territory and duration; add minimum-performance exit rights."),
            (r"most favou?red", 1, "Most-favoured-customer terms add pricing constraints.", "Confirm that it can be monitored and complied with."),
        ],
    },
    "Insurance": {
        "patterns": [r"\binsurance\b", r"\binsure\b"],
        "baseline": "Required insurance coverage.",
        "signals": [(r"(?:minimum|not less than)[^.]{0,40}(?:\$|₹|usd|inr|rs\.?)\s?[\d,\.]+", 0, "A minimum coverage amount is specified.", "")],
    },
    "Entire Agreement / Amendments": {
        "patterns": [r"entire agreement", r"supersede", r"amend(?:ed|ment)s?\b[^.]{0,60}writing", r"no (?:oral|verbal) (?:modification|amendment)"],
        "baseline": "This document replaces earlier discussions; changes need writing.",
        "signals": [],
    },
    "Severability & Waiver": {
        "patterns": [r"severab", r"no waiver", r"waiver of any", r"invalid or unenforceable"],
        "baseline": "Keeps the rest of the contract alive if one part fails.",
        "signals": [],
    },
}

# Standard clauses expected per document type (missing => flagged).
EXPECTED = {
    "Non-Disclosure Agreement": ["Confidentiality", "Term & Termination", "Governing Law", "Dispute Resolution", "Entire Agreement / Amendments"],
    "Service / Master Agreement": ["Payment Terms", "Termination", "Limitation of Liability", "Indemnification", "Confidentiality", "Intellectual Property", "Governing Law", "Dispute Resolution", "Force Majeure", "Data Protection", "Warranties & Disclaimers"],
    "Employment Agreement": ["Payment Terms", "Termination", "Confidentiality", "Intellectual Property", "Governing Law", "Non-Compete", "Dispute Resolution"],
    "Lease / Rental Agreement": ["Payment Terms", "Termination", "Governing Law", "Dispute Resolution", "Insurance", "Force Majeure"],
    "License / Software Agreement": ["Intellectual Property", "Limitation of Liability", "Warranties & Disclaimers", "Termination", "Governing Law", "Payment Terms"],
    "Sale / Purchase Agreement": ["Payment Terms", "Warranties & Disclaimers", "Limitation of Liability", "Governing Law", "Dispute Resolution", "Termination"],
    "Loan / Finance Agreement": ["Payment Terms", "Penalty / Liquidated Damages", "Governing Law", "Dispute Resolution", "Termination"],
    "General Contract": ["Termination", "Governing Law", "Dispute Resolution", "Limitation of Liability", "Entire Agreement / Amendments"],
}
MISSING_HINTS = {
    "Confidentiality": ("medium", "No confidentiality clause found. Sensitive information would be unprotected."),
    "Term & Termination": ("medium", "No clear term / termination clause. Duration and exit rights are unclear."),
    "Termination": ("medium", "No termination clause found. It may be unclear how to exit."),
    "Governing Law": ("medium", "No governing-law clause. It is unclear which law applies."),
    "Dispute Resolution": ("low", "No dispute-resolution or venue clause found."),
    "Limitation of Liability": ("high", "No limitation of liability. Exposure to damages may be unlimited."),
    "Indemnification": ("low", "No indemnification clause found."),
    "Payment Terms": ("medium", "No payment terms found."),
    "Intellectual Property": ("medium", "No IP ownership clause. Ownership of work product is unclear."),
    "Force Majeure": ("low", "No force majeure clause."),
    "Data Protection": ("medium", "No data-protection clause although personal data may be processed."),
    "Warranties & Disclaimers": ("low", "No warranty / disclaimer language found."),
    "Non-Compete": ("low", "No non-compete (may be fine, depending on your side)."),
    "Insurance": ("low", "No insurance requirement."),
    "Entire Agreement / Amendments": ("low", "No entire-agreement / amendment clause."),
}


def _best_sentence(text: str, patterns: List[str]) -> str:
    sents = sentences(text) or [text]
    best, best_n = sents[0], -1
    for s in sents:
        n = sum(1 for p in patterns if re.search(p, s, re.I))
        if n > best_n:
            best, best_n = s, n
    return best[:500]


def analyse_chunk(chunk: Dict) -> List[Dict]:
    text = re.sub(r"\s+", " ", chunk["text"])  # PDF line wraps must not break phrase patterns
    low = (chunk["section"] + ". " + text).lower()  # headings count: "10. Limitation of Liability"
    found = []
    for name, spec in CLAUSES.items():
        if not any(re.search(p, low, re.I) for p in spec["patterns"]):
            continue
        score, reasons, fixes = 0, [], []
        for rx, pts, reason, fix in spec["signals"]:
            if re.search(rx, low, re.I):
                score += pts
                if pts > 0 and reason:
                    reasons.append(reason)
                    if fix:
                        fixes.append(fix)
                elif pts < 0 and reason:
                    reasons.append("✓ " + reason)
        score = max(0, score)
        sev = "high" if score >= 3 else "medium" if score == 2 else "low"
        dur = durations(text)
        found.append({
            "clause": name, "severity": sev, "score": score,
            "reasons": reasons or [spec["baseline"]], "suggestions": list(dict.fromkeys(fixes))[:3],
            "excerpt": _best_sentence(text, spec["patterns"]), "baseline": spec["baseline"],
            "document": chunk["document"], "doc_id": chunk["doc_id"], "page": chunk["page"],
            "page_estimated": chunk.get("page_estimated", False), "section": chunk["section"],
            "chunk_id": chunk["chunk_id"], "durations": [d["text"] for d in dur[:4]],
            "favours": infer_favours(text),
        })
    return found


def review_document(chunks: List[Dict], doc_type: str) -> Dict:
    findings = []
    for ch in chunks:
        findings.extend(analyse_chunk(ch))
    # keep up to 3 strongest findings per clause type
    by_type: Dict[str, List[Dict]] = {}
    for f in findings:
        by_type.setdefault(f["clause"], []).append(f)
    kept = []
    for name, lst in by_type.items():
        lst.sort(key=lambda f: (-f["score"], -len(f["reasons"])))
        kept.extend(lst[:3])
    order = {"high": 0, "medium": 1, "low": 2}
    kept.sort(key=lambda f: (order[f["severity"]], f["clause"]))

    present = set(by_type)
    # NDA "Term & Termination" accepted if Termination present or a term duration found
    expected = EXPECTED.get(doc_type, EXPECTED["General Contract"])
    missing = []
    for name in expected:
        if name == "Term & Termination":
            if "Termination" in present:
                continue
        if name in present:
            continue
        sev, why = MISSING_HINTS.get(name, ("low", f"No {name} clause found."))
        missing.append({"clause": name, "severity": sev, "reason": why})

    high = sum(1 for f in kept if f["severity"] == "high")
    med = sum(1 for f in kept if f["severity"] == "medium")
    pts = high * 14 + med * 6 + sum({"high": 10, "medium": 5, "low": 2}[m["severity"]] for m in missing)
    score = round(100 * (1 - 2.718281828 ** (-pts / 55)))
    grade = "Low" if score < 20 else "Moderate" if score < 45 else "Elevated" if score < 70 else "High"
    return {"findings": kept, "missing": missing, "risk_score": score, "risk_grade": grade,
            "counts": {"high": high, "medium": med, "low": sum(1 for f in kept if f["severity"] == "low"),
                       "missing": len(missing)}}
