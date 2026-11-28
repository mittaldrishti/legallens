"""Retrieval ablation: BM25-only vs semantic-only vs hybrid vs hybrid+rerank(+expansion).
Usage:  python eval/eval_retrieval.py [--k 5] [--data eval/questions.json]
Gold labels name the document and a phrase that must appear in the supporting chunk (see eval/questions.json).
"""
import argparse, os, sys
from pathlib import Path
os.environ.setdefault("LEGALRAG_PERSIST", "0")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from legalrag.evaluation import retrieval_ablation

ap = argparse.ArgumentParser()
ap.add_argument("--k", type=int, default=5)
ap.add_argument("--data", default=None)
a = ap.parse_args()
r = retrieval_ablation(a.k, a.data)
print(f"{r['questions']} questions · {r['chunks']} chunks · semantic backend: {r['backend']}\n")
print(f"{'Configuration':32s} {'R@1':>6s} {'R@3':>6s} {'R@'+str(a.k):>6s} {'MRR':>6s} {'ms/q':>6s}")
for x in r["rows"]:
    print(f"{x['name']:32s} {x['r1']:6.2f} {x['r3']:6.2f} {x['rk']:6.2f} {x['mrr']:6.2f} {x['ms']:6.1f}")
