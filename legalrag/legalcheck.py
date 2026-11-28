"""Cheap 'does this look like a legal agreement?' check. Counts how many distinct kinds of contract language appear
(parties, 'shall', termination, liability, governing law, ...). It only warns; uploads are never blocked."""
import re

MARKERS = {
    "agreement": r"\b(agreement|contract|deed|memorandum of understanding|lease|licen[cs]e)\b",
    "parties": r"\b(the )?part(y|ies)\b|\b(licensor|licensee|lessor|lessee|landlord|tenant|employer|employee|vendor|supplier|client|provider)\b",
    "legalese": r"\b(hereby|herein|hereof|thereof|hereunder|whereas|witnesseth|notwithstanding|hereinafter)\b",
    "obligation": r"\b(shall|agrees? to|undertakes? to)\b",
    "termination": r"\bterminat\w+|\bexpir(y|ation)\b|\brenew\w*",
    "liability": r"\b(liabilit\w+|indemnif\w+|damages|breach)\b",
    "law": r"\b(governing law|governed by|jurisdiction|arbitrat\w+|courts? of)\b",
    "confidential": r"\bconfidential\w*\b|\bnon-?disclosure\b",
    "payment": r"\b(fees?|payment|invoice|consideration|rent|salary)\b",
    "execution": r"\b(in witness whereof|executed|signed by|signature|effective date)\b",
    "clause": r"\b(clause|section|article)\s+\d+|^\s*\d+\.\s+[A-Z]",
    "notice": r"\bwritten notice\b|\bnotice period\b",
}


def check(text: str) -> dict:
    t = text[:60000]
    hit = [k for k, rx in MARKERS.items() if re.search(rx, t, re.I | re.M)]
    n = len(hit)
    shall = len(re.findall(r"\bshall\b", t, re.I))
    words = max(1, len(t.split()))
    # 'shall' density separates contracts from essays that merely mention contract terms
    strong = n >= 5 and (shall / words * 1000 >= 2 or "legalese" in hit or "execution" in hit)
    if strong:
        level, note = "ok", ""
    elif n >= 3 and shall >= 3:
        level, note = "maybe", "This may not be a legal document: it has some contract-style wording but is not clearly an agreement."
    else:
        level, note = "not", "This doesn't seem to be a legal document (few clauses, parties or 'shall' obligations). Risk scores and clause flags will not be meaningful. Questions in Ask still work."
    return {"level": level, "markers": n, "note": note}
