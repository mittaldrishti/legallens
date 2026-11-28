"""Turn the playbook / review into a negotiation pack: a counter-proposal clause list and a ready-to-edit email."""
from typing import Dict, List

from .suggest import STANDARD


def build(analysis: Dict, perspective: str = "neutral", sender: str = "[Your name]", counterparty: str = "") -> Dict:
    facts = {f["label"]: f["value"] for f in analysis["facts"]}
    doc_name = analysis["doc"]["name"]
    other = counterparty or facts.get("Party B") or facts.get("Party A") or "the other party"
    items: List[Dict] = []
    for r in analysis["playbook"]["results"]:
        if r["status"] == "fail":
            items.append({"source": "playbook", "title": r["name"], "severity": r["severity"], "problem": r["message"],
                          "evidence": r.get("evidence"), "ask": r.get("fix") or "Please revisit this point.", "page": r.get("page")})
    seen_clauses = set()
    for f in analysis["review"]["findings"]:
        if f["severity"] in ("high", "medium") and f.get("suggestion") and f["clause"] not in seen_clauses:
            seen_clauses.add(f["clause"])
            items.append({"source": "review", "title": f["clause"], "severity": f["severity"],
                          "problem": " ".join(f.get("reasons", []))[:240] or "Flagged as risky.",
                          "evidence": f.get("excerpt", "")[:260], "ask": "We propose the following wording.", "proposed": f["suggestion"]["text"], "page": f.get("page")})
    order = {"high": 0, "medium": 1, "low": 2}
    items.sort(key=lambda i: order.get(i["severity"], 3))
    items = items[:10]
    lines = [f"Subject: {doc_name} – proposed changes", "", f"Dear {other},", "",
             f"Thank you for sharing {doc_name}. We have reviewed it and would like to discuss the points below before we sign.", ""]
    if not items:
        lines += ["We found no points that need changes against our standard terms. We are happy to proceed.", ""]
    for n, it in enumerate(items, 1):
        pg = f" (page {it['page']})" if it.get("page") else ""
        lines.append(f"{n}. {it['title']}{pg}")
        lines.append(f"   Concern: {it['problem']}")
        lines.append(f"   Request: {it['ask']}")
        if it.get("proposed"):
            lines.append(f"   Suggested wording: {it['proposed']}")
        lines.append("")
    lines += ["We are open to discussing alternatives on any of these points. Could we schedule a short call this week?", "", "Kind regards,", sender]
    return {"items": items, "email": "\n".join(lines), "count": len(items),
            "note": "Draft for human review. Check every point against the document before sending."}
