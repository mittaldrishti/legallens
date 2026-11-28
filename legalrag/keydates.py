"""Key-date calculator: derives dates that are NOT written in the contract, plus an .ics calendar export.

  term end            = effective date + term
  non-renewal deadline = term end - notice period   (only when the contract auto-renews)
"""
import calendar
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from .clauses import durations
from .insights import parse_date


def add_months(d: datetime, months: int) -> datetime:
    m = d.month - 1 + months
    y, mo = d.year + m // 12, m % 12 + 1
    return d.replace(year=y, month=mo, day=min(d.day, calendar.monthrange(y, mo)[1]))


def add_duration(d: datetime, value: int, unit: str) -> datetime:
    if unit == "year":
        return add_months(d, 12 * value)
    if unit == "month":
        return add_months(d, value)
    return d + timedelta(days=value * (7 if unit == "week" else 1))


def calculate(facts: List[Dict], dates: Dict) -> Dict:
    fd = {f["label"]: f for f in facts}
    eff_src = fd.get("Effective date") or fd.get("Date (first mentioned)")
    eff = parse_date(eff_src["value"]) if eff_src else None
    events = []
    notes = []
    if eff:
        events.append({"title": "Effective date", "date": eff, "kind": "start", "basis": "Written in the contract.",
                       "chunk_id": eff_src["chunk_id"]})
    term = fd.get("Term / duration")
    end = None
    if eff and term:
        ds = [d for d in durations(term["value"]) if d["unit"] in ("year", "month", "week", "day")]
        if ds:
            end = add_duration(eff, ds[0]["value"], ds[0]["unit"])
            events.append({"title": "Initial term ends", "date": end, "kind": "end", "chunk_id": term["chunk_id"],
                           "basis": f"Effective date + {ds[0]['text']}."})
    elif term and not eff:
        notes.append("A term was found but no effective date, so the end date can't be calculated.")
    renew = fd.get("Renewal")
    notice = fd.get("Termination / renewal notice")
    if end and renew and notice:
        nd = durations(notice["value"])
        if nd:
            deadline = end - timedelta(days=nd[0]["days"])
            events.append({"title": "Last day to give non-renewal notice", "date": deadline, "kind": "deadline", "chunk_id": renew["chunk_id"],
                           "basis": f"Term end − {nd[0]['text']}. Miss it and the contract renews automatically."})
    elif renew and not end:
        notes.append("The contract auto-renews but the deadline can't be calculated without an effective date and term.")
    for a in dates.get("absolute", []):
        d = parse_date(a["date"])
        if d and not any(abs((e["date"] - d).days) == 0 and e["title"] == "Effective date" for e in events):
            events.append({"title": "Date in contract: " + a["date"], "date": d, "kind": "date", "basis": a["context"][:120], "chunk_id": a["chunk_id"]})
    events.sort(key=lambda e: e["date"])
    return {"events": [dict(e, date=e["date"].strftime("%Y-%m-%d")) for e in events], "notes": notes}


def to_ics(doc_name: str, events: List[Dict]) -> str:
    def esc(t):
        return re.sub(r"([,;\\])", r"\\\1", t).replace("\n", "\\n")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LegalLens AI//Key dates//EN", "CALSCALE:GREGORIAN"]
    for e in events:
        d = datetime.strptime(e["date"], "%Y-%m-%d")
        lines += ["BEGIN:VEVENT", f"UID:{uuid.uuid4()}@legallens", f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
                  f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{(d + timedelta(days=1)).strftime('%Y%m%d')}",
                  f"SUMMARY:{esc(e['title'] + ' — ' + doc_name)}", f"DESCRIPTION:{esc(e['basis'])}"]
        if e["kind"] == "deadline":
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Contract deadline in 14 days", "TRIGGER:-P14D", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
