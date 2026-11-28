"""Contract knowledge graph: parties, obligations, dates and amounts, linked to the agreement. Rendered as SVG."""
import html
import re
from typing import Dict, List

from .insights import MONEY


def _short(t, n=46):
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def build(analysis: Dict, chunks: List[Dict]) -> Dict:
    facts = {f["label"]: f for f in analysis["facts"]}
    doc = analysis["doc"]
    nodes = [{"id": "doc", "kind": "document", "label": _short(doc["name"], 32)}]
    edges = []
    parties = []
    for lab in ("Party A", "Party B"):
        if lab in facts:
            pid = "p_" + lab[-1]
            parties.append((pid, facts[lab]["value"]))
            nodes.append({"id": pid, "kind": "party", "label": _short(facts[lab]["value"], 34)})
            edges.append({"from": pid, "to": "doc", "label": "party to"})
    role_map = {}   # "provider" -> party node id, learned from: Helios Cloud Services Ltd. ("Provider")
    for ch in chunks[:3]:
        for m in re.finditer(r'([A-Z][^"“”()]{2,90}?)\s*\(\s*(?:the\s+|each a\s+)?["“]([A-Za-z ]{3,30})["”]\s*\)', ch["text"]):
            for pid, pname in parties:
                first = pname.lower().split()[0]
                if first in m.group(1).lower() and m.group(2).lower() not in ("agreement", "effective date", "services"):
                    role_map[m.group(2).lower().strip()] = pid
                    node = next(n for n in nodes if n["id"] == pid)
                    if "(" not in node["label"] and m.group(2).lower() != first:
                        node["label"] = _short(pname, 26) + f" ({m.group(2).strip()})"

    def resolve(name):
        n = name.lower().replace("the ", "").strip()
        for pid, pname in parties:
            first = pname.lower().split()[0]
            if first and (first in n or n in pname.lower()):
                return pid
        if n in role_map:
            return role_map[n]
        if not re.search(r"part(y|ies)|recipient|discloser", n):
            return None            # not a recognisable party/role: skip rather than invent a node
        if re.fullmatch(r"parties", n):
            return "ALL"
        nid = "r_" + re.sub(r"\W+", "_", n)
        if not any(x["id"] == nid for x in nodes):
            nodes.append({"id": nid, "kind": "role", "label": _short(name.replace("The ", ""), 28)})
            edges.append({"from": nid, "to": "doc", "label": "role in"})
        return nid

    seen = 0
    for o in analysis["obligations"]:
        if seen >= 10:
            break
        subj = o["party"].lower().strip()
        if re.match(r"(any|no|all|every|such|these|those)\b", subj):
            continue
        multi = re.match(r"(each|both|either)\s+part", subj)
        pid = None if multi else resolve(o["party"])
        if pid == "ALL":
            multi, pid = True, None
        if pid is None and not multi:
            continue
        oid = f"o{seen}"
        nodes.append({"id": oid, "kind": "prohibition" if o["type"] == "prohibition" else "obligation", "label": _short(re.sub(r"^.*?\b(shall|must|will|agrees to)\b\s*(not\s+)?", "", o["text"], count=1, flags=re.I), 46),
                      "chunk_id": o["chunk_id"], "page": o["page"]})
        lab = "must not" if o["type"] == "prohibition" else "must"
        for src in ([p_[0] for p_ in parties] if multi else [pid]):
            edges.append({"from": src, "to": oid, "label": lab})
        seen += 1
    for i, d in enumerate(analysis["dates"]["absolute"][:4]):
        nodes.append({"id": f"d{i}", "kind": "date", "label": d["date"], "chunk_id": d["chunk_id"], "page": d["page"]})
        edges.append({"from": "doc", "to": f"d{i}", "label": "date"})
    for i, r in enumerate(analysis["dates"]["relative"][:5]):
        nodes.append({"id": f"t{i}", "kind": "period", "label": f"{r['kind']}: {r['duration']}", "chunk_id": r["chunk_id"], "page": r["page"]})
        edges.append({"from": "doc", "to": f"t{i}", "label": r["kind"].lower()})
    amounts, k = set(), 0
    for c in chunks:
        for m in MONEY.finditer(c["text"]):
            a = m.group(0).strip()
            if a in amounts or k >= 4:
                continue
            amounts.add(a)
            nodes.append({"id": f"m{k}", "kind": "amount", "label": a, "chunk_id": c["chunk_id"], "page": c["page"]})
            edges.append({"from": "doc", "to": f"m{k}", "label": "amount"})
            k += 1
    return {"nodes": nodes, "edges": edges}


COLORS = {"document": "#3a2a20", "party": "#2f5bea", "role": "#8c7a6c", "obligation": "#b45309", "prohibition": "#b91c1c",
          "date": "#6d28d9", "period": "#7c3aed", "amount": "#be185d"}


def to_svg(g: Dict) -> str:
    """Three columns under the document box: parties/roles (left), obligations (centre), dates/periods/amounts (right)."""
    L, C, R = 150, 520, 850
    cols = {"party": L, "role": L, "obligation": C, "prohibition": C, "date": R, "period": R, "amount": R}
    width = {L: 230, C: 360, R: 220}
    pos, count = {}, {L: 0, C: 0, R: 0}
    for n in g["nodes"]:
        if n["kind"] == "document":
            pos[n["id"]] = (C, 36)
        else:
            x = cols.get(n["kind"], C)
            pos[n["id"]] = (x, 110 + 50 * count[x])
            count[x] += 1
    H = 110 + 50 * max(count.values()) + 20
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {H}" width="100%" role="img" aria-label="Contract knowledge graph" font-family="system-ui,sans-serif" font-size="12">']
    for e in g["edges"]:
        if e["from"] not in pos or e["to"] not in pos:
            continue
        (x1, y1), (x2, y2) = pos[e["from"]], pos[e["to"]]
        kinds = {n["id"]: n["kind"] for n in g["nodes"]}
        if kinds[e["from"]] == "role" and kinds[e["to"]] == "document":
            continue   # role-in-document links add clutter; roles are still shown as nodes
        if y1 < y2 or x1 != x2:
            sx = x1 + (width[x1] / 2 if x2 > x1 else -width[x1] / 2 if x2 < x1 else 0) if x1 != x2 else x1
        else:
            sx = x1
        sy = y1 + (17 if y2 > y1 and x1 == x2 else 0)
        tx = x2 - (width[x2] / 2 if x2 > x1 else -width[x2] / 2 if x2 < x1 else 0) if x1 != x2 else x2
        mx = (sx + tx) / 2
        out.append(f'<path d="M{sx:.0f},{sy:.0f} C{mx:.0f},{sy:.0f} {mx:.0f},{y2:.0f} {tx:.0f},{y2:.0f}" fill="none" stroke="#94a3b8" stroke-width="1.3" opacity=".8"/>')
        if kinds[e["from"]] != "party" or kinds[e["to"]] == "document":
            out.append(f'<text x="{mx:.0f}" y="{(sy + y2) / 2 - 3:.0f}" fill="#64748b" font-size="10" text-anchor="middle">{html.escape(e["label"])}</text>')
    for n in g["nodes"]:
        cx, cy = pos[n["id"]]
        w = width.get(cx, 260) if n["kind"] != "document" else 300
        label = n["label"] if len(n["label"]) <= 46 else n["label"][:45] + "…"
        out.append(f'<g><title>{html.escape(n["label"])}</title><rect x="{cx - w/2:.0f}" y="{cy - 17}" width="{w}" height="34" rx="8" fill="{COLORS.get(n["kind"], "#475569")}"/>'
                   f'<text x="{cx}" y="{cy + 4}" fill="#fff" text-anchor="middle">{html.escape(label)}</text></g>')
    out.append("</svg>")
    return "".join(out)
