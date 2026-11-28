"""Replacement-wording library: fairer standard clauses for flagged clause types, plus a redline vs. the current text."""
from typing import Dict, Optional

from .compare import redline

STANDARD = {
    "Termination": "Either Party may terminate this Agreement (a) for convenience on sixty (60) days' prior written notice, or (b) immediately by written notice if the other Party commits a material breach that is not cured within thirty (30) days of written notice of the breach.",
    "Indemnification": "Each Party shall indemnify the other against third-party claims to the extent arising from its gross negligence, wilful misconduct or breach of this Agreement, subject to the limitations in the Limitation of Liability clause. The indemnified Party shall give prompt notice of the claim and reasonable cooperation.",
    "Limitation of Liability": "Except for liability arising from fraud, gross negligence, wilful misconduct or breach of confidentiality, each Party's total aggregate liability under this Agreement shall not exceed the fees paid or payable in the twelve (12) months preceding the claim. Neither Party is liable for indirect or consequential losses.",
    "Auto-Renewal": "This Agreement renews for successive periods of one (1) year unless either Party gives written notice of non-renewal at least thirty (30) days before the end of the then-current term. The Provider shall remind the Client in writing between sixty (60) and thirty (30) days before that date.",
    "Unilateral Changes": "No amendment, waiver or variation of this Agreement is effective unless it is in writing and signed by both Parties. Where a change is required by law, the affected Party shall give at least thirty (30) days' prior written notice.",
    "Confidentiality": "Each Party shall keep the other's Confidential Information confidential and use it only for the purposes of this Agreement. These obligations continue for three (3) years after termination, and for trade secrets for as long as they remain trade secrets. They do not apply to information that is public, already known, independently developed or lawfully required to be disclosed.",
    "Dispute Resolution": "The Parties shall first try to resolve any dispute by good-faith negotiation for thirty (30) days, then by mediation. Failing that, either Party may refer the dispute to the courts having jurisdiction at the defendant's place of business, or to arbitration by a sole arbitrator seated in a neutral city agreed by the Parties.",
    "Non-Compete": "For six (6) months after termination, the Employee shall not work for a direct competitor in a role substantially similar to the Employee's role, within the territory where the Company actually carried on business during the last twelve (12) months, provided the Company pays reasonable compensation for the restricted period.",
    "Non-Solicitation": "For twelve (12) months after termination, neither Party shall actively solicit the other's employees with whom it dealt during the term. General advertisements are not solicitation.",
    "Intellectual Property": "Each Party retains ownership of its pre-existing and independently developed intellectual property. Deliverables created specifically for the Client and paid for in full are assigned to the Client on payment; the Provider keeps its tools, know-how and background IP and grants the Client a perpetual licence to use them with the deliverables.",
    "Payment Terms": "The Client shall pay undisputed invoices within thirty (30) days of receipt. Late amounts bear simple interest at 1% per month. The Client may withhold amounts disputed in good faith by written notice. Fees are refundable for services not delivered.",
    "Warranties & Disclaimers": "The Provider warrants that the Services will be performed with reasonable skill and care by suitably qualified personnel and will not infringe third-party rights. Except as expressly stated, all other warranties are excluded to the extent permitted by law.",
    "Data Protection": "The Provider shall process personal data only on the Client's documented instructions, keep it secure, use sub-processors only with the Client's consent, and notify the Client of any personal data breach within forty-eight (48) hours of becoming aware of it.",
    "Penalty / Liquidated Damages": "If the Provider misses a delivery date through its own fault, the Client's sole financial remedy is liquidated damages of 0.5% of the affected fees per week of delay, capped at 5% of those fees. The Parties agree that this is a genuine pre-estimate of loss and not a penalty.",
    "Governing Law": "This Agreement is governed by the laws of [chosen jurisdiction], without regard to its conflict-of-law rules.",
    "Assignment": "Neither Party may assign this Agreement without the other's prior written consent, not to be unreasonably withheld, except to a successor of all or substantially all of its business.",
    "Exclusivity": "Exclusivity applies only to the defined field and territory for the initial term, and ends if the exclusive party fails to meet the agreed minimum volumes.",
}


def suggestion_for(clause: str, current_text: str) -> Optional[Dict]:
    text = STANDARD.get(clause)
    if not text:
        return None
    return {"text": text, "redline": redline(current_text, text)}
