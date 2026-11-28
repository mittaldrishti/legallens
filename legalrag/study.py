"""User-study support: records timed tasks (tool vs manual), exports CSV and runs the paired statistics.
Design assumed: within-subject, one result per participant per condition (extra rows for the same pair are averaged)."""
import csv
import io
import json
import math
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
CONDITIONS = ("tool", "manual")


def tasks() -> Dict:
    return json.loads((ROOT / "eval" / "study_tasks.json").read_text())


def validate(row: Dict) -> Dict:
    p = str(row.get("participant", "")).strip()[:40]
    if not p:
        raise ValueError("Participant ID is required.")
    cond = row.get("condition")
    if cond not in CONDITIONS:
        raise ValueError("Condition must be 'tool' or 'manual'.")
    sec = float(row.get("seconds", -1))
    total = int(row.get("total", 0))
    found = int(row.get("found", -1))
    if not (0 < sec < 6 * 3600):
        raise ValueError("Seconds must be between 1 and 21600.")
    if total <= 0 or not (0 <= found <= total):
        raise ValueError("'found' must be between 0 and the task total.")
    return {"participant": p, "condition": cond, "task": str(row.get("task", ""))[:20], "seconds": sec, "found": found, "total": total,
            "notes": str(row.get("notes", ""))[:500]}


def to_csv(rows: List[Dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["participant", "condition", "task", "seconds", "found", "total", "accuracy", "notes"])
    for r in rows:
        w.writerow([r["participant"], r["condition"], r["task"], r["seconds"], r["found"], r["total"], round(r["found"] / r["total"], 3), r["notes"]])
    return buf.getvalue()


def _mean(x):
    return sum(x) / len(x)


def _sd(x):
    m = _mean(x)
    return math.sqrt(sum((v - m) ** 2 for v in x) / (len(x) - 1)) if len(x) > 1 else 0.0


def _paired(a: List[float], b: List[float], label: str, unit: str) -> Dict:
    """a = with tool, b = manual. Differences are tool - manual."""
    from scipy import stats
    d = [x - y for x, y in zip(a, b)]
    out = {"metric": label, "unit": unit, "n": len(a), "tool_mean": round(_mean(a), 3), "manual_mean": round(_mean(b), 3),
           "mean_diff": round(_mean(d), 3), "sd_diff": round(_sd(d), 3)}
    if len(a) >= 2 and _sd(d) > 0:
        t, p = stats.ttest_rel(a, b)
        out.update(t=round(float(t), 3), p_ttest=round(float(p), 4), cohens_dz=round(_mean(d) / _sd(d), 3))
        se = _sd(d) / math.sqrt(len(d))
        tc = stats.t.ppf(0.975, len(d) - 1)
        out["ci95_diff"] = [round(_mean(d) - tc * se, 3), round(_mean(d) + tc * se, 3)]
        try:
            out["p_wilcoxon"] = round(float(stats.wilcoxon(a, b).pvalue), 4)
        except ValueError:
            out["p_wilcoxon"] = None
    else:
        out.update(t=None, p_ttest=None, cohens_dz=None, ci95_diff=None, p_wilcoxon=None)
    return out


def analyse(rows: List[Dict]) -> Dict:
    by = {}
    for r in rows:
        by.setdefault(r["participant"], {}).setdefault(r["condition"], []).append(r)
    paired = {p: c for p, c in by.items() if "tool" in c and "manual" in c}
    incomplete = sorted(set(by) - set(paired))
    res = {"participants": len(by), "paired": len(paired), "incomplete": incomplete, "metrics": [], "notes": []}
    if not paired:
        res["notes"].append("No participant has both conditions yet.")
        return res
    ids = sorted(paired)
    t_sec = [_mean([r["seconds"] for r in paired[p]["tool"]]) for p in ids]
    m_sec = [_mean([r["seconds"] for r in paired[p]["manual"]]) for p in ids]
    t_acc = [_mean([r["found"] / r["total"] for r in paired[p]["tool"]]) for p in ids]
    m_acc = [_mean([r["found"] / r["total"] for r in paired[p]["manual"]]) for p in ids]
    res["metrics"] = [_paired(t_sec, m_sec, "Time to finish", "seconds"), _paired(t_acc, m_acc, "Accuracy (items found / total)", "fraction")]
    if len(paired) < 8:
        res["notes"].append(f"Only {len(paired)} paired participants: treat results as exploratory; a paired test on so few people has little power.")
    res["notes"].append("Negative time difference = faster with the tool; positive accuracy difference = more accurate with the tool.")
    res["notes"].append("Report effect size and confidence interval, not only the p-value. Check task order was counterbalanced.")
    return res
