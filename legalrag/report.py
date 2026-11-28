"""Export an analysis report as Markdown or standalone HTML."""
import html
import re
import time
from typing import Dict, List

DISCLAIMER = "Automated analysis for research and screening. Not legal advice; verify with a qualified lawyer."


def _pg(x):
    return f"p.{'≈' if x.get('page_estimated') else ''}{x['page']}"


def to_markdown(analyses: List[Dict]) -> str:
    out = [f"# LegalLens Report", f"_Generated {time.strftime('%Y-%m-%d %H:%M')}_  ", f"> {DISCLAIMER}", ""]
    for a in analyses:
        d, r = a["doc"], a["review"]
        out += [f"## {d['name']}", f"**Type:** {d['type']} · **Pages:** {d['pages']} · **Overall risk:** {r['risk_grade']} ({r['risk_score']}/100)", ""]
        out += ["### At a glance"] + [f"- {g}" for g in a["summary"]["glance"]] + [""]
        if a["facts"]:
            out += ["### Key facts", "| Fact | Value | Source |", "|---|---|---|"]
            out += [f"| {f['label']} | {f['value'].replace('|', '/')} | {_pg(f)} |" for f in a["facts"]] + [""]
        b = a.get("balance") or {}
        if b.get("index") is not None:
            out += [f"**Obligation Balance Index:** {b['index']}/100 ({b['label']})", ""]
        pbk = (a.get("playbook") or {}).get("summary")
        if pbk and pbk.get("compliance") is not None:
            out += [f"**Playbook compliance:** {pbk['compliance']}% ({pbk['pass']} pass, {pbk['fail']} fail)", ""]
            out += [f"- ✗ {r['name']}: {r['message']}" for r in a["playbook"]["results"] if r["status"] == "fail"] + [""]
        ev = (a.get("keydates") or {}).get("events", [])
        if ev:
            out += ["### Key dates (calculated)"] + [f"- {e['date']} — **{e['title']}** ({e['basis']})" for e in ev] + [""]
        qa = a.get("qa")
        if qa and (qa["issues"] or qa["vague"]):
            out += ["### Drafting-quality notes", f"Readability (Flesch): {qa['readability']['flesch']} — {qa['readability']['label']}."]
            out += [f"- {i['kind']}: {i['text']} — {i['detail']}" for i in qa["issues"]]
            out += [f"- Vague term “{v['term']}” ×{v['count']}" for v in qa["vague"][:5]] + [""]
        out += ["### Clause risk review"]
        for f in r["findings"]:
            out += [f"- **[{f['severity'].upper()}] {f['clause']}** ({_pg(f)}, {f['section']}): {' '.join(f['reasons'])}",
                    f"  > {f['excerpt']}"]
            if f["suggestions"]:
                out.append("  - Suggested: " + " ".join(f["suggestions"]))
            if f.get("suggestion"):
                out.append("  - Standard replacement wording: " + f["suggestion"]["text"])
        if r["missing"]:
            out += ["", "### Missing / unclear clauses"] + [f"- **{m['clause']}** ({m['severity']}): {m['reason']}" for m in r["missing"]]
        if a["obligations"]:
            out += ["", "### Obligations"] + [f"- **{o['party']}**: {o['text']} ({_pg(o)})" for o in a["obligations"][:25]]
        rel = a["dates"]["relative"]
        if a["dates"]["absolute"] or rel:
            out += ["", "### Key dates & deadlines"]
            out += [f"- {x['date']} — {x['context'][:140]} ({_pg(x)})" for x in a["dates"]["absolute"][:15]]
            out += [f"- {x['duration']} ({x['kind']}) — {x['context'][:140]} ({_pg(x)})" for x in rel[:15]]
        out += [""]
    return "\n".join(out)


def to_html(analyses: List[Dict]) -> str:
    md = to_markdown(analyses)
    body = []
    for line in md.splitlines():
        e = html.escape(line)
        e = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e)
        if line.startswith("# "):
            body.append(f"<h1>{e[2:]}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{e[3:]}</h2>")
        elif line.startswith("### "):
            body.append(f"<h3>{e[4:]}</h3>")
        elif line.startswith("&gt; ") or line.startswith("  &gt; "):
            body.append(f"<blockquote>{e.split('&gt; ', 1)[1]}</blockquote>")
        elif line.strip().startswith("- "):
            body.append(f"<li>{e.strip()[2:]}</li>")
        elif line.startswith("|"):
            cells = [c.strip() for c in e.strip("|").split("|")]
            if set("".join(cells)) <= set("-"):
                continue
            body.append("<div class=row>" + "".join(f"<span>{c}</span>" for c in cells) + "</div>")
        elif line.strip():
            body.append(f"<p>{e}</p>")
    css = "body{font:15px/1.55 Georgia,serif;max-width:860px;margin:40px auto;padding:0 20px;color:#14213d}h1,h2,h3{font-family:system-ui;color:#0f1b2d}blockquote{border-left:3px solid #b08d3c;margin:4px 0 10px 12px;padding:2px 10px;color:#444;background:#faf7ef}li{margin:4px 0}.row{display:grid;grid-template-columns:1fr 3fr 70px;gap:8px;border-bottom:1px solid #eee;padding:3px 0;font-size:13px}"
    return f"<!doctype html><meta charset=utf-8><title>LegalLens Report</title><style>{css}</style>" + "\n".join(body)
