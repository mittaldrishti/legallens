"""Obligation Balance Index (OBI): how evenly duties AND rights are spread between the two sides.

Every sentence with a recognisable party subject is classified (see perspective.sentence_effect):
  burden  -> a duty/restriction/liability on that party          benefit -> a right/protection for that party
Net tilt  = (provider benefits + client burdens - client benefits - provider burdens) / total effects, in [-1, 1]
OBI       = 100 * (1 - |tilt|).   100 = evenly balanced, 0 = everything favours one side.
It measures the STRUCTURE of the contract, not whether the bargain is commercially fair.
Roles like "Receiving Party" are skipped for mutual agreements because both parties play both roles.
"""
import re
from typing import Dict, List

from .perspective import sentence_effect
from .text import sentences

MUTUAL_ROLES = ("receiving party", "disclosing party", "recipient")


def balance(chunks: List[Dict]) -> Dict:
    text0 = " ".join(c["text"] for c in chunks[:2]).lower()
    mutual_doc = "mutual" in text0 or "each party" in text0 and "disclosing party" in text0
    skip = MUTUAL_ROLES if mutual_doc else ()
    c = {("burden", "provider"): 0, ("burden", "client"): 0, ("benefit", "provider"): 0, ("benefit", "client"): 0}
    for ch in chunks:
        for s in sentences(ch["text"]):
            e = sentence_effect(s, skip)
            if e:
                c[(e[0], e[1])] += 1
    total = sum(c.values())
    base = {"burden": {"provider": c[("burden", "provider")], "client": c[("burden", "client")]},
            "benefit": {"provider": c[("benefit", "provider")], "client": c[("benefit", "client")]}}
    if total < 4:
        return dict(base, index=None, tilt=None, label="Mutual by design" if mutual_doc else "Not enough party-specific clauses", labels=["Provider side", "Client side"])
    tilt = (c[("benefit", "provider")] + c[("burden", "client")] - c[("benefit", "client")] - c[("burden", "provider")]) / total
    index = round(100 * (1 - abs(tilt)))
    heavy = "the client side" if tilt > 0 else "the provider side"
    favoured = "provider" if tilt > 0 else "client"
    label = "Balanced" if index >= 75 else f"Tilts toward the {favoured} side" if index >= 45 else f"Heavily favours the {favoured} side"
    return dict(base, index=index, tilt=round(tilt, 2), label=label, labels=["Provider side", "Client side"], favours=favoured)
