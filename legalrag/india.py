"""India-specific checks. Pattern-based flags that point a reader at issues worth a lawyer's look.
These are hints, not legal opinions: wording is deliberately hedged and every flag says what to verify."""
import re
from typing import Dict, List

from . import caselaw
from .clauses import durations

DISCLAIMER = "Heuristic flags from text patterns, not legal advice. Law and state stamp-duty rules change; verify with an Indian advocate."


def _hit(chunks, rx):
    r = re.compile(rx, re.I)
    for c in chunks:
        t = re.sub(r"\s+", " ", c["text"])
        m = r.search(t)
        if m:
            s0 = max(0, t.rfind(".", 0, m.start()) + 1)
            e0 = t.find(".", m.end())
            return c, t[s0:(e0 + 1 if e0 > 0 else len(t))].strip()[:320]
    return None, None


def _flag(fid, title, act, sev, c, ev, why, hint, cases=()):
    return {"id": fid, "title": title, "act": act, "severity": sev, "status": "flag", "evidence": ev,
            "chunk_id": c["chunk_id"] if c else None, "page": c["page"] if c else None, "why": why, "hint": hint,
            "cases": caselaw.for_flag(cases)}


def check(chunks: List[Dict], doc_type: str, facts: List[Dict]) -> Dict:
    flags, ok = [], []
    # s.27: post-termination non-compete / restraint of trade
    c, ev = _hit(chunks, r"(non-?compet|shall not[^.]{0,80}(?:compete|engage in[^.]{0,40}business|solicit)|restraint of trade)[^.]{0,200}")
    if c:
        post = re.search(r"(after|following|post)[^.]{0,40}(terminat|expir|cessation|ceas)|for a period of[^.]{0,20}(years?|months?)[^.]{0,40}(terminat|expir)", ev, re.I)
        if post:
            flags.append(_flag("s27", "Post-termination restraint on trade", "Indian Contract Act, 1872 - s.27", "high", c, ev,
                               "Agreements restraining a lawful profession or business are void under s.27; courts have generally refused to enforce post-termination non-competes.",
                               "Restrictions during the term are treated differently. Consider limiting to the term, or protecting through confidentiality instead.",
                               ["percept", "golikari"]))
        else:
            flags.append(_flag("s27_in", "Restraint of trade (check timing)", "Indian Contract Act, 1872 - s.27", "low", c, ev,
                               "A restriction operating only during the contract is usually treated more leniently than one that continues after it.",
                               "Confirm the restriction does not extend past termination.", ["golikari"]))
    else:
        ok.append("No restraint-of-trade wording found (s.27).")
    # s.74: penalty / liquidated damages
    c, ev = _hit(chunks, r"(liquidated damages|penalt(?:y|ies)|forfeit)[^.]{0,200}")
    if c:
        flags.append(_flag("s74", "Penalty / liquidated damages", "Indian Contract Act, 1872 - s.74", "medium", c, ev,
                           "Indian courts award only reasonable compensation up to the stated amount; they do not enforce a stipulated sum as a penalty regardless of loss.",
                           "Make the sum a genuine pre-estimate of loss and keep it proportionate.", ["fateh_chand", "kailash_nath"]))
    else:
        ok.append("No penalty or liquidated-damages clause found (s.74).")
    # s.28: ousting courts / shortening limitation
    c, ev = _hit(chunks, r"(waive[^.]{0,40}right to (?:approach|sue|bring)|no (?:suit|claim|action)[^.]{0,60}(?:shall|may) be (?:brought|filed|instituted)|claims? (?:must|shall) be (?:made|brought|raised)[^.]{0,40}within)[^.]{0,200}")
    if c:
        flags.append(_flag("s28", "Limits on legal proceedings or claim period", "Indian Contract Act, 1872 - s.28", "medium", c, ev,
                           "Clauses that absolutely restrict enforcing rights through courts, or cut the limitation period, can be void under s.28 (arbitration clauses are an exception).",
                           "Check whether this restricts court access or only sets a procedure.", []))
    # Arbitration Act s.12(5): unilateral appointment
    c, ev = _hit(chunks, r"(sole arbitrator[^.]{0,120}(?:appointed|nominated) (?:solely )?by (?:the )?(?:company|client|employer|licensor|landlord|buyer|owner|first party|party a)|(?:company|client|employer|licensor|landlord)[^.]{0,60}(?:shall|may) (?:appoint|nominate)[^.]{0,40}arbitrator)[^.]{0,160}")
    if c:
        flags.append(_flag("arb125", "One party appoints the arbitrator", "Arbitration and Conciliation Act, 1996 - s.12(5)", "high", c, ev,
                           "A person with a disqualifying relationship to a party, or a party-nominated sole arbitrator, may be ineligible; the Supreme Court has struck such appointment clauses.",
                           "Use mutual appointment or an institution such as MCIA / DIAC.", ["trf", "perkins"]))
    arb = _hit(chunks, r"arbitrat")[0]
    if arb and not any(f["id"] == "arb125" for f in flags):
        seat = _hit(chunks, r"seat|venue|place of arbitration")[0]
        if not seat:
            flags.append(_flag("arb_seat", "Arbitration without a stated seat or venue", "Arbitration and Conciliation Act, 1996", "low", arb, _hit(chunks, r"arbitrat")[1],
                               "Without a seat the court with supervisory jurisdiction can be disputed.", "Name a seat (a city) explicitly."))
    # Registration Act s.17 / stamping for leases
    if re.search(r"lease|licen[cs]e to occupy|leave and licen[cs]e|rent", " ".join(c["text"] for c in chunks[:6]), re.I) and re.search(r"premises|tenan|landlord|lessor|lessee", " ".join(c["text"] for c in chunks), re.I):
        longest = 0
        for c in chunks:
            for d in durations(c["text"]):
                if re.search(r"term|lease|period|tenure", c["text"], re.I):
                    longest = max(longest, d["days"])
        c2, ev2 = _hit(chunks, r"(term|lease|tenure)[^.]{0,100}(month|year)")
        if longest > 365:
            flags.append(_flag("reg17", "Lease longer than one year - registration", "Registration Act, 1908 - s.17; Transfer of Property Act, 1882 - s.107", "medium", c2, ev2,
                               "A lease of immovable property for more than one year generally needs a registered instrument; unregistered leases can be inadmissible as evidence of the lease terms.",
                               "Register the lease, or use a licence / 11-month structure if suitable (confirm with a lawyer)."))
        else:
            ok.append("Lease term appears to be one year or less (s.17 registration likely not triggered).")
    # Stamp duty hint
    if not re.search(r"stamp", " ".join(c["text"] for c in chunks), re.I) and doc_type not in ("Non-Disclosure Agreement",):
        flags.append(_flag("stamp", "No mention of stamp duty", "Indian Stamp Act, 1899 / state stamp laws", "low", None, None,
                           "Agreements in India are usually chargeable with stamp duty that varies by state and instrument; an unstamped instrument may not be admissible in evidence until duty and penalty are paid.",
                           "Confirm the correct stamp value for your state and arrange e-stamping."))
    # DPDP Act 2023
    pii = _hit(chunks, r"personal data|personal information|data principal|data subject|processing of data")
    if pii[0]:
        has_consent = bool(_hit(chunks, r"consent|notice to (?:data )?principal|data protection|breach notif|personal data breach")[0])
        sev = "low" if has_consent else "medium"
        flags.append(_flag("dpdp", "Personal data handling", "Digital Personal Data Protection Act, 2023", sev, pii[0], pii[1],
                           "If personal data of individuals in India is processed, the DPDP Act sets rules on notice, consent, security safeguards and breach intimation.",
                           "Check that the contract covers consent / lawful purpose, safeguards, breach notice and deletion." if not has_consent else "Consent or safeguards wording exists; confirm it matches DPDP requirements.", []))
    # governing law / forum
    gl = next((f for f in facts if f["label"] == "Governing law"), None)
    if gl and not re.search(r"india|indian", gl["value"], re.I):
        flags.append({"id": "foreign_law", "title": f"Governing law is not Indian ({gl['value']})", "act": "Contract Act / CPC s.20 (forum)", "severity": "low", "status": "flag",
                      "evidence": gl["value"], "chunk_id": gl["chunk_id"], "page": gl["page"],
                      "why": "A foreign governing law is allowed, but Indian courts and enforcement rules (e.g. foreign awards, public policy) still matter if a party is in India.",
                      "hint": "Confirm enforceability against the Indian party.", "cases": caselaw.for_flag(["modi"])})
    order = {"high": 0, "medium": 1, "low": 2}
    flags.sort(key=lambda f: order[f["severity"]])
    return {"flags": flags, "ok": ok, "disclaimer": DISCLAIMER, "case_note": caselaw.NOTE}
