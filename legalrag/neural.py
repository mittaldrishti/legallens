"""Optional neural components, all off by default and loaded lazily:
  LEGALRAG_RERANKER      cross-encoder for passage reranking   e.g. cross-encoder/ms-marco-MiniLM-L-6-v2
  LEGALRAG_NLI           NLI cross-encoder for citation check  e.g. cross-encoder/nli-deberta-v3-small
  LEGALRAG_NLI_ORDER     label order of the NLI model's logits (default: contradiction,entailment,neutral)
  LEGALRAG_CLAUSE_MODEL  directory of a fine-tuned clause classifier (see ml/finetune_legalbert.py)
Install with requirements-ml.txt. If a model fails to load, the system silently falls back to the lightweight path.
`set_*` functions inject any object with the same interface (used by tests and for custom models)."""
import math
import os
from typing import Dict, List, Optional

_S = {"ce": None, "ce_tried": False, "nli": None, "nli_tried": False, "clf": None, "clf_tried": False, "errors": {}}


def _load_cross_encoder(name):
    from sentence_transformers import CrossEncoder
    return CrossEncoder(name)


def cross_encoder():
    if _S["ce"] is None and not _S["ce_tried"]:
        _S["ce_tried"] = True
        name = os.getenv("LEGALRAG_RERANKER")
        if name:
            try:
                _S["ce"] = _load_cross_encoder(name)
            except Exception as e:
                _S["errors"]["reranker"] = f"{type(e).__name__}: {e}"[:200]
    return _S["ce"]


def nli_model():
    if _S["nli"] is None and not _S["nli_tried"]:
        _S["nli_tried"] = True
        name = os.getenv("LEGALRAG_NLI")
        if name:
            try:
                _S["nli"] = _load_cross_encoder(name)
            except Exception as e:
                _S["errors"]["nli"] = f"{type(e).__name__}: {e}"[:200]
    return _S["nli"]


def set_cross_encoder(m):
    _S["ce"], _S["ce_tried"] = m, True


def set_nli(m):
    _S["nli"], _S["nli_tried"] = m, True


def set_clause_model(fn):
    """fn(text) -> {"label": str, "prob": float}"""
    _S["clf"], _S["clf_tried"] = fn, True


def reset():
    _S.update(ce=None, ce_tried=False, nli=None, nli_tried=False, clf=None, clf_tried=False, errors={})


def _softmax(v):
    m = max(v)
    e = [math.exp(x - m) for x in v]
    s = sum(e)
    return [x / s for x in e]


def entailment(premise: str, hypothesis: str) -> Optional[float]:
    """P(premise entails hypothesis) from the NLI model, or None if no NLI model is available."""
    m = nli_model()
    if m is None:
        return None
    logits = list(m.predict([(premise[:1800], hypothesis[:400])])[0])
    order = [x.strip() for x in os.getenv("LEGALRAG_NLI_ORDER", "contradiction,entailment,neutral").split(",")]
    probs = _softmax(logits) if len(logits) == len(order) else None
    if probs is None:
        return None
    return float(probs[order.index("entailment")])


def ce_scores(query: str, passages: List[str]) -> Optional[List[float]]:
    m = cross_encoder()
    if m is None:
        return None
    return [float(x) for x in m.predict([(query, p[:1500]) for p in passages])]


def clause_model():
    """Returns fn(text)->{label,prob} for the fine-tuned classifier, or None."""
    if _S["clf"] is None and not _S["clf_tried"]:
        _S["clf_tried"] = True
        path = os.getenv("LEGALRAG_CLAUSE_MODEL")
        if path:
            try:
                from transformers import pipeline
                pipe = pipeline("text-classification", model=path, tokenizer=path, truncation=True, max_length=256)

                def fn(text):
                    r = pipe(text[:1500])[0]
                    return {"label": str(r["label"]), "prob": float(r["score"])}
                _S["clf"] = fn
            except Exception as e:
                _S["errors"]["clause_model"] = f"{type(e).__name__}: {e}"[:200]
    return _S["clf"]


def status() -> Dict:
    return {"reranker": bool(cross_encoder()), "nli": bool(nli_model()), "clause_model": bool(clause_model()),
            "configured": {k: bool(os.getenv(v)) for k, v in (("reranker", "LEGALRAG_RERANKER"), ("nli", "LEGALRAG_NLI"), ("clause_model", "LEGALRAG_CLAUSE_MODEL"))},
            "errors": _S["errors"]}
