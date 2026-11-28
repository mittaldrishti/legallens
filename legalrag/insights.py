"""Document intelligence: type, key facts, dates, obligations, PII, glossary, summary."""
import re
from collections import Counter
from typing import Dict, List

from .clauses import durations
from .text import sentences, tokens

DOC_TYPES = {
    "Non-Disclosure Agreement": ["non-disclosure", "confidential information", "disclosing party", "receiving party", "nda"],
    "Employment Agreement": ["employee", "employer", "salary", "probation", "employment", "position of", "designation"],
    "Lease / Rental Agreement": ["landlord", "tenant", "lessor", "lessee", "premises", "rent", "security deposit"],
    "License / Software Agreement": ["licensor", "licensee", "software", "licen", "end user", "source code", "subscription"],
    "Sale / Purchase Agreement": ["seller", "buyer", "purchase price", "goods", "delivery", "title passes"],
    "Loan / Finance Agreement": ["lender", "borrower", "loan", "principal", "repayment", "interest rate", "emi"],
    "Service / Master Agreement": ["services", "service provider", "client", "statement of work", "deliverables", "fees", "customer", "supplier"],
}


def classify(text: str) -> Dict:
    low = text.lower()
    scores = {t: sum(low.count(k) for k in kws) for t, kws in DOC_TYPES.items()}
    best = max(scores, key=scores.get)
    total = sum(scores.values()) or 1
    if scores[best] < 4:
        return {"type": "General Contract", "confidence": 0.3}
    return {"type": best, "confidence": round(min(0.97, scores[best] / total + 0.2), 2)}


MONEY = re.compile(r"(?:(?:USD|US\$|INR|EUR|GBP|Rs\.?|₹|\$|€|£)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|lakh|lakhs|crore|crores|thousand|billion|k))?)|(?:\d[\d,]*(?:\.\d+)?\s?(?:USD|INR|EUR|GBP|rupees|dollars))", re.I)
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
DATE_RE = re.compile(
    rf"\b(?:(?:{MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:day of\s+)?(?:{MONTHS})\.?,?\s+\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[/\-.]\d{{1,2}}[/\-.]\d{{2,4}})\b", re.I)


def _first(chunks, rx, flags=re.I):
    for c in chunks:
        m = re.search(rx, re.sub(r"[ \t]*\n[ \t]*", " ", c["text"]), flags)
        if m:
            return m, c
    return None, None


def extract_facts(chunks: List[Dict]) -> List[Dict]:
    facts = []

    def add(label, value, ch):
        value = re.sub(r"\s+", " ", value).strip(" ,.;:")
        if value:
            facts.append({"label": label, "value": value[:220], "chunk_id": ch["chunk_id"], "page": ch["page"],
                          "page_estimated": ch.get("page_estimated", False), "doc_id": ch["doc_id"], "document": ch["document"]})

    # parties (protect abbreviations like "Pvt." / "Ltd." from the sentence-end logic)
    ABBR = re.compile(r"\b(Pvt|Ltd|Inc|Corp|Co|LLC|LLP|No|Mr|Ms|Mrs|Dr)\.", re.I)
    for ch in chunks[:3]:
        t = ABBR.sub(lambda mm: mm.group(1) + "\u2024", ch["text"])
        m = re.search(r"between\s+(.{3,200}?)\s+and\s+(.{3,200}?)(?:[,\(;]|\.(?:\s|$))", t, re.I | re.S)
        if m:
            clean = lambda x: re.sub(r"^(?:the\s+)?", "", re.split(r"[,\(]", x.replace("\u2024", "."))[0], flags=re.I).strip()
            add("Party A", clean(m.group(1)), ch)
            add("Party B", clean(m.group(2)), ch)
            break
    # defined roles
    roles = []
    for c in chunks[:6]:
        for m2 in re.finditer(r"\(\s*(?:the\s+)?[“\"]([A-Z][A-Za-z ]{2,30})[”\"]\s*\)", c["text"]):
            if m2.group(1) not in roles:
                roles.append(m2.group(1))
    if roles:
        add("Defined roles", ", ".join(roles[:6]), chunks[0])
    # effective date
    m, ch = _first(chunks, rf"(?:effective(?:\s+as of|\s+date)?|dated(?: as of)?|commenc\w+ on|made on|entered into on)[^.\n]{{0,40}}?({DATE_RE.pattern})")
    if m:
        add("Effective date", m.group(1), ch)
    else:
        for c in chunks[:4]:
            d = DATE_RE.search(c["text"])
            if d:
                add("Date (first mentioned)", d.group(0), c)
                break
    # term
    for c in chunks:
        m = re.search(r"(?:term of (?:this agreement|the agreement)|(?:shall\s+)?(?:remains?\s+in\s+(?:force|effect)|continues?\s+for)|initial term|lease term|term of (?:the )?(?:lease|loan|license|licence))[^.]{0,120}", c["text"], re.I)
        if m and durations(m.group(0)):
            add("Term / duration", m.group(0), c)
            break
    # governing law
    m, ch = _first(chunks, r"governed by[^.]{0,40}?laws? of\s+(?:the\s+)?([A-Z][A-Za-z ,]{2,60}?)(?:[,\.;]|\s+(?:without|and|excluding|applicable))")
    if m:
        add("Governing law", m.group(1), ch)
    m, ch = _first(chunks, r"(?:exclusive\s+)?jurisdiction[^.]{0,60}?(?:courts?\s+(?:of|in|at)\s+)([A-Z][A-Za-z ,]{2,50}?)(?:[,\.;]|\s+(?:shall|and|for))")
    if m:
        add("Courts / venue", m.group(1), ch)
    m, ch = _first(chunks, r"arbitrat\w+[^.]{0,120}(?:seat|place|venue|in)\s+(?:of arbitration\s+)?(?:shall be\s+)?(?:in\s+)?([A-Z][A-Za-z ]{2,30})")
    if m:
        add("Arbitration seat", m.group(1), ch)
    # notice (prefer termination notices over renewal notices)
    done = False
    for pat in (r"terminat|cancel|resign", r"renew"):
        for c in chunks:
            for sent in sentences(c["text"]):
                if re.search(r"notice", sent, re.I) and re.search(pat, sent, re.I) and durations(sent):
                    add("Termination / renewal notice", durations(sent)[0]["text"] + " — " + sent, c)
                    done = True
                    break
            if done:
                break
        if done:
            break
    # money
    seen = set()
    for c in chunks:
        for sent in sentences(c["text"]):
            ms = MONEY.findall(sent)
            if ms and len(seen) < 5:
                key = ms[0]
                if key in seen:
                    continue
                seen.add(key)
                label = "Fees / payment" if re.search(r"fee|pay|price|rent|salary|compens|invoice", sent, re.I) else \
                        "Liability / cap" if re.search(r"liab|cap|exceed", sent, re.I) else "Amount"
                add(label, f"{ms[0]} — {sent[:140]}", c)
    # liability cap
    m, ch = _first(chunks, r"(?:liabilit\w+[^.]{0,80}(?:shall not exceed|capped at|limited to)[^.]{0,100})")
    if m:
        add("Liability cap", m.group(0), ch)
    # renewal
    m, ch = _first(chunks, r"(?:automatically renew|auto-?renew)[^.]{0,140}")
    if m:
        add("Renewal", m.group(0), ch)
    # non-compete
    m, ch = _first(chunks, r"(?:non-?compet|shall not[^.]{0,60}compet)[^.]{0,160}")
    if m:
        add("Non-compete", m.group(0), ch)
    # signatories
    m, ch = _first(chunks, r"signed by:?\s*(?!both\b)([A-Z][A-Za-z\. ]{3,40}?)(?:,|\s{2,}|$)", re.I | re.M)
    if m:
        add("Signatory (first)", m.group(1), ch)
    return facts


def parse_date(s: str):
    from datetime import datetime
    s2 = re.sub(r"(\d)(st|nd|rd|th)", r"\1", s.replace("day of ", "")).replace(",", "").replace(".", " ")
    s2 = re.sub(r"\s+", " ", s2).strip().replace("Sept", "Sep")
    for fmt in ("%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s2, fmt)
        except ValueError:
            pass
    return None


def extract_dates(chunks: List[Dict]) -> Dict:
    absolute, relative = [], []
    for c in chunks:
        for sent in sentences(c["text"]):
            for m in DATE_RE.finditer(sent):
                absolute.append({"date": m.group(0), "context": sent[:260], "chunk_id": c["chunk_id"], "page": c["page"],
                                 "page_estimated": c.get("page_estimated", False), "section": c["section"],
                                 "document": c["document"], "doc_id": c["doc_id"]})
            if re.search(r"within|no later than|not later than|at least|prior to|before|after|period of|for a term|every", sent, re.I):
                ds = durations(sent)
                if ds:
                    kind = "Notice" if re.search(r"notice|notif", sent, re.I) else "Payment" if re.search(r"pay|invoice|fee", sent, re.I) \
                        else "Termination" if re.search(r"terminat|cancel", sent, re.I) else "Term" if re.search(r"term|period|renew", sent, re.I) else "Other"
                    relative.append({"duration": ds[0]["text"], "days": ds[0]["days"], "kind": kind, "context": sent[:260],
                                     "chunk_id": c["chunk_id"], "page": c["page"], "page_estimated": c.get("page_estimated", False),
                                     "section": c["section"], "document": c["document"], "doc_id": c["doc_id"]})
    for a in absolute:
        d = parse_date(a["date"])
        a["iso"] = d.strftime("%Y-%m-%d") if d else None
    absolute.sort(key=lambda a: (a["iso"] is None, a["iso"] or ""))
    return {"absolute": absolute[:40], "relative": relative[:40]}


MODALS = r"(shall(?!\s+not)|must|agrees? to|is required to|are required to|will|undertakes? to|shall not|must not|may not|is obliged to)"
OBL_RE = re.compile(rf"((?:the\s+)?[A-Z][A-Za-z’'\- ]{{1,50}}?|(?:each|either|both)\s+part(?:y|ies)|[A-Z][a-z]+(?:\s[A-Z][a-z]+)*)\s+{MODALS}\s+([^.;]{{12,260}})")


def extract_obligations(chunks: List[Dict]) -> List[Dict]:
    out = []
    for c in chunks:
        for sent in sentences(c["text"]):
            m = OBL_RE.search(sent)
            if not m:
                continue
            subj = m.group(1).strip()
            subj = re.sub(r"^(?:\d+(?:\.\d+)*[\.\)]?\s+|\(\w\)\s+)", "", subj)
            if len(subj.split()) > 6 or subj.lower() in ("this agreement", "this", "it", "which", "that"):
                continue
            modal = m.group(2)
            ds = durations(sent)
            out.append({
                "party": subj.title() if subj.isupper() else subj, "type": "prohibition" if re.search(r"not", modal, re.I) else "obligation",
                "text": sent[:330], "deadline": ds[0]["text"] if ds else None, "section": c["section"],
                "document": c["document"], "doc_id": c["doc_id"], "page": c["page"], "page_estimated": c.get("page_estimated", False),
                "chunk_id": c["chunk_id"],
            })
    return out[:80]


def luhn_ok(num: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", num)]
    if not 13 <= len(digits) <= 19:
        return False
    s, alt = 0, False
    for d in reversed(digits):
        if alt:
            d *= 2
            d -= 9 if d > 9 else 0
        s += d
        alt = not alt
    return s % 10 == 0


PII_PATTERNS = [
    ("Email", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), None),
    ("Phone", re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3}\)?[\s-]?\d{3}[\s-]?\d{4}|\d{5}[\s-]?\d{5})(?!\d)"), None),
    ("PAN (India)", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), None),
    ("Aadhaar (India)", re.compile(r"(?<![\d]\s)(?<!\d)\d{4}\s\d{4}\s\d{4}(?!\s?\d)"), None),
    ("GSTIN (India)", re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z]\dZ[A-Z\d]\b"), None),
    ("SSN (US)", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), None),
    ("Card number", re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"), luhn_ok),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), None),
    ("IFSC (India)", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), None),
    ("Passport-like ID", re.compile(r"\b(?:passport(?: no\.?| number)?[:\s]+)([A-Z]\d{7})\b", re.I), None),
]


def scan_pii(chunks: List[Dict]) -> List[Dict]:
    out, seen = [], set()
    for c in chunks:
        for label, rx, check in PII_PATTERNS:
            for m in rx.finditer(c["text"]):
                val = m.group(0)
                if label == "Phone" and len(re.sub(r"\D", "", val)) < 10:
                    continue
                if label == "Phone" and DATE_RE.search(val):
                    continue
                if check and not check(val):
                    continue
                key = (label, val)
                if key in seen:
                    continue
                seen.add(key)
                masked = val[:2] + "•" * max(2, len(val) - 4) + val[-2:] if len(val) > 6 else "••••"
                out.append({"type": label, "value": val, "masked": masked, "page": c["page"], "page_estimated": c.get("page_estimated", False),
                            "section": c["section"], "chunk_id": c["chunk_id"], "document": c["document"], "doc_id": c["doc_id"]})
    return out


def redact_text(chunks: List[Dict], pii: List[Dict]) -> str:
    vals = sorted({p["value"]: p["type"] for p in pii}.items(), key=lambda kv: -len(kv[0]))
    parts = []
    for c in chunks:
        t = c["text"]
        for v, label in vals:
            t = t.replace(v, f"[REDACTED {label.split(' ')[0].upper()}]")
        parts.append(t)
    return "\n\n".join(parts)


GLOSSARY = {
    "indemnify": "To compensate someone for loss or damage, or protect them from legal claims.",
    "indemnification": "A promise by one party to cover the other party's losses or legal costs arising from specified events.",
    "hold harmless": "An agreement not to hold the other party responsible for certain damage or liability.",
    "force majeure": "Unforeseeable events (war, natural disaster, pandemic) outside a party's control that excuse performance.",
    "governing law": "The legal system whose rules are used to interpret the contract.",
    "jurisdiction": "The courts that have authority to hear disputes under the contract.",
    "arbitration": "Private dispute resolution where an arbitrator, not a court, issues a binding decision.",
    "mediation": "A non-binding process where a neutral person helps the parties reach a settlement.",
    "liquidated damages": "A fixed sum agreed in advance as compensation for a specific breach, such as delay.",
    "consequential damages": "Indirect losses (e.g. lost profits) that flow from a breach rather than being its direct result.",
    "limitation of liability": "A clause capping or excluding the amount one party must pay for damages.",
    "confidential information": "Non-public information that the contract requires a party to protect.",
    "disclosing party": "The party that shares confidential information.",
    "receiving party": "The party that receives and must protect confidential information.",
    "representations": "Statements of fact that a party promises are true when the contract is signed.",
    "warranty": "A promise about the quality, condition or performance of goods or services.",
    "assignment": "Transferring rights or obligations under the contract to a third party.",
    "novation": "Replacing one party to a contract with a new party, with everyone's consent.",
    "severability": "If one clause is invalid, the rest of the contract stays in force.",
    "waiver": "Voluntarily giving up a right; 'no waiver' clauses say that not enforcing a right once doesn't give it up.",
    "entire agreement": "States that the written contract replaces all earlier discussions and agreements.",
    "survival": "Specifies which obligations continue after the contract ends.",
    "cure period": "Time allowed to fix a breach before the other party can terminate.",
    "material breach": "A serious failure to perform that defeats the purpose of the contract.",
    "sole discretion": "A party can decide purely on its own judgment, without needing to be reasonable.",
    "non-compete": "A restriction on working for or starting a competing business.",
    "non-solicitation": "A restriction on recruiting the other party's employees or customers.",
    "intellectual property": "Creations of the mind such as copyright, patents, trademarks and trade secrets.",
    "work product": "Materials produced while performing the contract (documents, code, designs).",
    "licence": "Permission to use something (like software or a trademark) without owning it.",
    "license": "Permission to use something (like software or a trademark) without owning it.",
    "exclusivity": "A promise to deal only with one party in a defined area or field.",
    "set-off": "Deducting an amount owed by the other party from an amount you owe them.",
    "liquidated": "Pre-determined and fixed in amount.",
    "term": "The length of time during which the contract is in effect.",
    "effective date": "The date on which the contract starts to operate.",
    "counterparts": "The contract can be signed in separate copies that together form one agreement.",
    "notices": "How formal communications (address, email, courier) must be delivered to count.",
    "auto-renewal": "The contract continues for another period automatically unless someone cancels in time.",
    "automatically renew": "The contract continues for another period automatically unless someone cancels in time.",
    "data processor": "An entity that processes personal data on behalf of another (the controller).",
    "personal data": "Information that identifies or can identify a living person.",
    "pro rata": "Proportionally, in line with the time or amount actually used.",
    "injunctive relief": "A court order requiring a party to do or stop doing something, used when money isn't enough.",
    "gross negligence": "A serious, reckless failure to take even basic care.",
    "wilful misconduct": "Intentional wrongdoing or deliberate disregard of obligations.",
    "successors and assigns": "Anyone who legally takes over a party's rights or obligations later.",
    "good faith": "Honest dealing without intent to deceive or gain unfair advantage.",
    "sublicense": "Allowing a third party to use rights you've been licensed.",
    "escrow": "Funds or materials held by a neutral third party until conditions are met.",
}


def glossary_for(chunks: List[Dict]) -> List[Dict]:
    text = " ".join(c["text"] for c in chunks).lower()
    out = []
    for term, definition in GLOSSARY.items():
        n = len(re.findall(r"\b" + re.escape(term) + r"\b", text))
        if n:
            out.append({"term": term, "definition": definition, "count": n})
    out.sort(key=lambda g: -g["count"])
    return out


def summarise(chunks: List[Dict], facts: List[Dict], review: Dict, doc_type: str, k: int = 5) -> Dict:
    """Extractive summary + 'at a glance' bullets generated from structured findings."""
    # sentence centrality via tf-idf-ish term frequency across the whole document
    all_sents = []
    for c in chunks:
        for s in sentences(c["text"]):
            if 8 <= len(s.split()) <= 60 and not re.match(r"^\d+(\.\d+)*\s*$", s):
                all_sents.append((s, c))
    df = Counter()
    for s, _ in all_sents:
        df.update(set(tokens(s)))
    scored = []
    for s, c in all_sents:
        tk = tokens(s)
        if not tk:
            continue
        sc = sum(1.0 / (1 + df[t]) ** 0.3 * (1 if df[t] > 1 else 0.3) for t in set(tk)) / (len(tk) ** 0.6)
        if re.search(r"shall|must|may terminate|liab|indemn|govern|term of|payment|confidential", s, re.I):
            sc *= 1.25
        scored.append((sc, s, c))
    scored.sort(key=lambda x: -x[0])
    picked, used_sections = [], set()
    for sc, s, c in scored:
        if c["section"] in used_sections:
            continue
        picked.append((s, c))
        used_sections.add(c["section"])
        if len(picked) >= k:
            break
    picked.sort(key=lambda p: p[1]["idx"])
    glance = []
    fd = {f["label"]: f["value"] for f in facts}
    parties = " and ".join(v for l, v in fd.items() if l in ("Party A", "Party B"))
    glance.append(f"This looks like a **{doc_type}**" + (f" between {parties}." if parties else "."))
    if "Term / duration" in fd:
        glance.append("Duration: " + fd["Term / duration"][:140])
    if "Governing law" in fd:
        glance.append("Governing law: " + fd["Governing law"])
    hi = [f for f in review["findings"] if f["severity"] == "high"]
    if hi:
        glance.append(f"**{len(hi)} high-risk clause(s)** to review first: " + ", ".join(sorted({f['clause'] for f in hi})) + ".")
    if review["missing"]:
        glance.append("Missing or unclear: " + ", ".join(m["clause"] for m in review["missing"][:5]) + ".")
    return {"glance": glance, "key_sentences": [{"text": s, "page": c["page"], "page_estimated": c.get("page_estimated", False),
                                                   "section": c["section"], "chunk_id": c["chunk_id"]} for s, c in picked]}
