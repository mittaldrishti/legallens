"""Trained clause classifier (TF-IDF n-grams + logistic regression) used as a second opinion next to the rules.

Training data: ml/seed_clauses.json  {label: [sentences]}.  This bundled file is a SMALL hand-written seed set, enough
to demonstrate the method. For real results, convert CUAD (or your own labels) to the same JSON and retrain:
    python ml/train_clause_classifier.py --data your_labels.json
"""
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "ml" / "seed_clauses.json"
_MODEL = {"pipe": None, "labels": None}


def load_data(path: Optional[Path] = None):
    d = json.loads(Path(path or SEED).read_text())
    X, y = [], []
    for label, items in d.items():
        for t in items:
            X.append(t)
            y.append(label)
    return X, y


def _pipeline():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline, make_union
    # word n-grams capture phrases ("shall indemnify"), char n-grams capture word forms and typos
    feats = make_union(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
                       TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True))
    return make_pipeline(feats, LogisticRegression(max_iter=3000, C=20.0, class_weight="balanced"))


def model():
    if _MODEL["pipe"] is None:
        X, y = load_data()
        pipe = _pipeline().fit(X, y)
        _MODEL["pipe"], _MODEL["labels"] = pipe, list(pipe.classes_)
    return _MODEL["pipe"]


def backend() -> str:
    from . import neural
    return "fine-tuned transformer (LEGALRAG_CLAUSE_MODEL)" if neural.clause_model() else "TF-IDF + logistic regression"


def predict(text: str) -> Dict:
    from . import neural
    ext = neural.clause_model()
    if ext is not None:
        return ext(text)
    p = model()
    probs = p.predict_proba([text])[0]
    i = int(np.argmax(probs))
    return {"label": str(p.classes_[i]), "prob": float(probs[i])}


def predict_sentences(chunk_text: str) -> List[Dict]:
    """Classify each sentence of a chunk; return the confident non-'Other' ones."""
    from .text import sentences
    out = []
    for s in sentences(chunk_text):
        if len(s.split()) < 6:
            continue
        r = predict(s)
        if r["label"] != "Other" and r["prob"] >= 0.45:
            out.append({"clause": r["label"], "prob": round(r["prob"], 2), "text": s[:300]})
    return out


def second_opinion(chunks: List[Dict], rule_findings: List[Dict] = None) -> List[Dict]:
    """Clauses the classifier sees in a sentence that the rule engine did not flag anywhere in that chunk."""
    from .clauses import analyse_chunk
    out = []
    for c in chunks:
        known = {f["clause"] for f in analyse_chunk(c)}
        for r in predict_sentences(c["text"]):
            if r["clause"] not in known and r["prob"] >= 0.55:
                out.append(dict(r, chunk_id=c["chunk_id"], page=c["page"], page_estimated=c.get("page_estimated", False), section=c["section"]))
    out.sort(key=lambda r: -r["prob"])
    return out[:12]


def cross_validate(path: Optional[Path] = None, folds: int = 5) -> Dict:
    from sklearn.metrics import precision_recall_fscore_support, accuracy_score
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    X, y = load_data(path)
    pred = cross_val_predict(_pipeline(), X, y, cv=StratifiedKFold(folds, shuffle=True, random_state=7))
    labels = sorted(set(y))
    p, r, f, s = precision_recall_fscore_support(y, pred, labels=labels, zero_division=0)
    per = [{"label": l, "precision": round(float(a), 3), "recall": round(float(b), 3), "f1": round(float(c), 3), "support": int(d)}
           for l, a, b, c, d in zip(labels, p, r, f, s)]
    macro = {"precision": round(float(np.mean(p)), 3), "recall": round(float(np.mean(r)), 3), "f1": round(float(np.mean(f)), 3)}
    return {"folds": folds, "n": len(X), "accuracy": round(float(accuracy_score(y, pred)), 3), "macro": macro, "per_class": per}


def rules_on_seed(path: Optional[Path] = None) -> Dict:
    """Run the rule engine on the same labelled sentences (no training) for a like-for-like comparison.
    Rules are multi-label, so metrics are computed per class: tp = rule fired for the true class,
    fp = rule for class C fired on a sentence of another class, fn = rule missed the true class."""
    from .clauses import analyse_chunk
    X, y = load_data(path)
    labels = sorted(set(y))
    tp = {l: 0 for l in labels}; fp = {l: 0 for l in labels}; fn = {l: 0 for l in labels}
    correct = 0
    for text, true in zip(X, y):
        found = analyse_chunk({"text": text, "document": "d", "doc_id": "d", "page": 1, "section": "", "chunk_id": "d:0"})
        names = {f["clause"] for f in found} & set(labels)
        if true == "Other":
            correct += not names
        else:
            correct += true in names
        for l in labels:
            if l == "Other":
                continue
            if l == true and l in names:
                tp[l] += 1
            elif l == true:
                fn[l] += 1
            elif l in names:
                fp[l] += 1
        if true == "Other":
            fp["Other"] += 0
            tp["Other"] += 0 if names else 1
            fn["Other"] += 1 if names else 0
    per = []
    for l in labels:
        p_ = tp[l] / (tp[l] + fp[l]) if (tp[l] + fp[l]) else 0.0
        r_ = tp[l] / (tp[l] + fn[l]) if (tp[l] + fn[l]) else 0.0
        f_ = 2 * p_ * r_ / (p_ + r_) if (p_ + r_) else 0.0
        per.append({"label": l, "precision": round(p_, 3), "recall": round(r_, 3), "f1": round(f_, 3), "support": y.count(l)})
    macro = {k: round(float(np.mean([x[k] for x in per])), 3) for k in ("precision", "recall", "f1")}
    return {"n": len(X), "accuracy": round(correct / len(X), 3), "macro": macro, "per_class": per}


def holdout(train_path, test_path) -> Dict:
    """Train on one file, evaluate on another (use contract-level splits so no contract appears in both)."""
    from sklearn.metrics import precision_recall_fscore_support, accuracy_score
    Xtr, ytr = load_data(train_path)
    Xte, yte = load_data(test_path)
    pipe = _pipeline().fit(Xtr, ytr)
    pred = pipe.predict(Xte)
    labels = sorted(set(ytr) | set(yte))
    p, r, f, s = precision_recall_fscore_support(yte, pred, labels=labels, zero_division=0)
    per = [{"label": l, "precision": round(float(a), 3), "recall": round(float(b), 3), "f1": round(float(c), 3), "support": int(d)}
           for l, a, b, c, d in zip(labels, p, r, f, s)]
    present = [x for x in per if x["support"] > 0]
    macro = {"precision": round(float(np.mean([x["precision"] for x in present])), 3), "recall": round(float(np.mean([x["recall"] for x in present])), 3),
             "f1": round(float(np.mean([x["f1"] for x in present])), 3)}
    return {"train": len(Xtr), "test": len(Xte), "accuracy": round(float(accuracy_score(yte, pred)), 3), "macro": macro, "per_class": per}
