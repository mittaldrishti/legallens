"""Shared text utilities: tokenisation, light stemming, sentence splitting."""
import re
from typing import List

STOPWORDS = set("""a an and are as at be been being but by can could did do does for from had has have
having he her his how i if in into is it its may might must of on or our shall should so such than that the
their them then there these they this those to under upon us was we were what when where which who whom whose
why will with within without would you your any all each other not no nor only own same too very also per
hereby herein hereof thereof thereto hereunder whereas""".split())

from .hindi import STOP_HI as _STOP_HI

_WORD = re.compile(r"[A-Za-z0-9\u0900-\u097F][A-Za-z0-9\u0900-\u097F'\-]*")
_SENT_SPLIT = re.compile(r"(?<=[\.\?\!;])\s+(?=[A-Z0-9\(\"“])")


def stem(w: str) -> str:
    """Very small suffix stripper; good enough for legal English retrieval."""
    w = w.lower().strip("'-")
    if len(w) <= 3:
        return w
    for suf in ("ations", "ation", "ments", "ment", "ities", "ity", "ingly", "ings", "ing",
                "ies", "ied", "ed", "es", "s", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            base = w[: -len(suf)]
            if suf in ("ies", "ied"):
                base += "y"
            return base
    return w


def tokens(text: str, drop_stop: bool = True, do_stem: bool = True) -> List[str]:
    out = []
    for m in _WORD.finditer(text.lower()):
        w = m.group(0)
        if drop_stop and (w in STOPWORDS or w in _STOP_HI):
            continue
        out.append(stem(w) if do_stem else w)
    return out


def sentences(text: str) -> List[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    parts = _SENT_SPLIT.split(text)
    return [p.strip() for p in parts if p.strip()]


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ").replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def words(text: str) -> int:
    return len(text.split())
