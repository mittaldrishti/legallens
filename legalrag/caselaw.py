"""Curated landmark Indian-law references, mapped to the flags in india.py.
NOT a case-law search engine and not exhaustive. Entries are short summaries from memory of well-known decisions;
every reference is labelled 'verify before citing' - check the reporter citation and current status yourself."""
CASES = {
    "fateh_chand": {"name": "Fateh Chand v. Balkishan Dass", "court": "Supreme Court", "year": 1963,
                    "point": "Under s.74 Contract Act a party can recover only reasonable compensation, not more than the stipulated sum; a stipulated amount is not recoverable as-is as a penalty."},
    "kailash_nath": {"name": "Kailash Nath Associates v. Delhi Development Authority", "court": "Supreme Court", "year": 2015,
                     "point": "s.74 applies to forfeiture clauses too; the party claiming must show loss unless loss is impossible to prove."},
    "golikari": {"name": "Niranjan Shankar Golikari v. Century Spinning & Mfg. Co.", "court": "Supreme Court", "year": 1967,
                 "point": "Restrictive covenants operating during the term of the contract are generally not hit by s.27."},
    "percept": {"name": "Percept D'Mark (India) Pvt. Ltd. v. Zaheer Khan", "court": "Supreme Court", "year": 2006,
                "point": "Post-termination restraints on trade or profession are void under s.27; the 'reasonableness' test used in English law is not applied."},
    "trf": {"name": "TRF Ltd. v. Energo Engineering Projects Ltd.", "court": "Supreme Court", "year": 2017,
            "point": "A person ineligible to act as arbitrator cannot nominate an arbitrator."},
    "perkins": {"name": "Perkins Eastern Companies Pvt. Ltd. v. HSCC (India) Ltd.", "court": "Supreme Court", "year": 2019,
                "point": "A party with an interest in the outcome cannot unilaterally appoint the sole arbitrator (Arbitration Act s.12(5))."},
    "brojo_nath": {"name": "Central Inland Water Transport Corp. v. Brojo Nath Ganguly", "court": "Supreme Court", "year": 1986,
                   "point": "Unconscionable, one-sided terms from unequal bargaining power can be struck down as opposed to public policy (s.23)."},
    "modi": {"name": "Modi Entertainment Network v. W.S.G. Cricket Pte. Ltd.", "court": "Supreme Court", "year": 2003,
             "point": "Parties' choice of a foreign forum is respected, but Indian courts keep discretion; relevant to jurisdiction and governing-law clauses."},
}
NOTE = "Curated starting points, not legal research. Verify each reference (citation, headnote, later treatment) before relying on it."


def for_flag(case_ids):
    return [dict(id=i, **CASES[i], verify=True) for i in case_ids if i in CASES]
