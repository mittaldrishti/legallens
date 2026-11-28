"""Evaluation helpers shared by the Eval Lab page and the command-line scripts."""
import json
from pathlib import Path
from typing import Dict, List

from . import mlclause, neural
from .workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
CONFIGS = {
    "BM25 only": dict(mode="bm25", expand=False, rerank=False, mmr=False),
    "Dense only": dict(mode="dense", expand=False, rerank=False, mmr=False),
    "Hybrid (RRF)": dict(mode="hybrid", expand=False, rerank=False, mmr=False),
    "Hybrid + rerank": dict(mode="hybrid", expand=False, rerank=True, mmr=False),
    "Hybrid + rerank + expansion": dict(mode="hybrid", expand=True, rerank=True, mmr=False),
}
_CACHE = {}


def eval_workspace() -> Workspace:
    if "ws" not in _CACHE:
        w = Workspace(persist=False)
        w.docs.clear()
        for p in sorted((ROOT / "sample_docs").glob("*")):
            if p.suffix.lower() in (".pdf", ".docx", ".txt"):
                w.add(p.read_bytes(), p.name)
        _CACHE["ws"] = w
    return _CACHE["ws"]


def retrieval_ablation(k: int = 5, questions_path: Path = None, ws: Workspace = None) -> Dict:
    ws = ws or eval_workspace()
    idx = ws.index()
    qs = json.loads(Path(questions_path or ROOT / "eval" / "questions.json").read_text())
    rows = []
    configs = dict(CONFIGS)
    if neural.cross_encoder() is not None:   # only when LEGALRAG_RERANKER is set and loaded
        configs["Hybrid + rerank + expansion + cross-encoder"] = dict(mode="hybrid", expand=True, rerank=True, mmr=False, cross=True)
    for name, cfg in configs.items():
        r1 = r3 = rk = mrr = 0.0
        ms = 0
        for q in qs:
            res = idx.search(q["question"], top_k=k, **cfg)
            ms += res["trace"].get("latency_ms", 0)
            rank = next((i for i, h in enumerate(res["hits"], 1) if h["document"] == q["doc"] and q["gold"].lower() in h["text"].lower()), None)
            if rank:
                r1 += rank <= 1; r3 += rank <= 3; rk += rank <= k; mrr += 1 / rank
        n = len(qs)
        rows.append({"name": name, "r1": round(r1 / n, 3), "r3": round(r3 / n, 3), "rk": round(rk / n, 3), "mrr": round(mrr / n, 3), "ms": round(ms / n, 1)})
    return {"k": k, "questions": len(qs), "chunks": len(idx.chunks), "backend": idx.backend, "rows": rows}


def clause_eval() -> Dict:
    return {"ml": mlclause.cross_validate(), "rules": mlclause.rules_on_seed()}
