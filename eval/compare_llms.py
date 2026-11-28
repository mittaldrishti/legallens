"""Compare LLM back-ends (local Ollama vs OpenAI vs Anthropic ...) on the same retrieved evidence and questions.

  python eval/compare_llms.py --providers eval/llm_providers.json [--limit 20] [--out eval/llm_results.json]

Every model sees identical passages (same retriever, same prompt), so differences come from the generator only.
Metrics per model:
  gold_recall   share of the gold answer's content words present in the answer (a rough proxy for correctness;
                spot-check answers by hand, this is not a substitute for human grading)
  grounded      share of cited claims supported by their sources (lexical, or NLI if LEGALRAG_NLI is set)
  cited         share of answers that contain at least one [n] citation
  abstained     share of questions where the pipeline abstained before generating (same for every model)
  failed        calls that raised an error / timed out
  latency_s     mean seconds per answer
Providers file: a JSON list, e.g. see eval/llm_providers.example.json. Keys may be given as api_key_env."""
import argparse, json, os, re, statistics, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LEGALRAG_PERSIST", "0")
from legalrag import answering, evaluation
from legalrag.text import tokens


def resolve(p):
    q = {k: v for k, v in p.items() if k != "label"}
    if q.get("api_key_env"):
        q["api_key"] = os.getenv(q.pop("api_key_env"), "")
    return q


def gold_recall(answer, gold):
    g = set(tokens(gold))
    return len(g & set(tokens(answer))) / len(g) if g else 0.0


def run(providers, questions, k=4):
    ws = evaluation.eval_workspace()
    idx = ws.index()
    rows = []
    for p in providers:
        ov, label = resolve(p), p.get("label") or p.get("model")
        rec, gr, cited, fail, abst, lat = [], [], 0, 0, 0, []
        for q in questions:
            res = idx.search(q["question"], top_k=k)
            t0 = time.time()
            out = answering.answer(q["question"], res["hits"], res["trace"], use_llm=True, override=ov)
            dt = time.time() - t0
            if out["mode"] == "abstained":
                abst += 1
                continue
            if out["mode"] == "extractive":     # LLM call failed and the extractive fallback answered
                fail += 1
                continue
            lat.append(dt)
            rec.append(gold_recall(out["answer"], q["gold"]))
            gr.append(out["groundedness"]["ratio"] if out.get("groundedness") else 0.0)
            cited += bool(out["cited"])
        n = len(questions)
        done = len(rec)
        rows.append({"label": label, "answered": done, "gold_recall": round(statistics.mean(rec), 3) if rec else None,
                     "grounded": round(statistics.mean(gr), 3) if gr else None, "cited": round(cited / done, 3) if done else None,
                     "abstained": round(abst / n, 3), "failed": fail, "latency_s": round(statistics.mean(lat), 2) if lat else None})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--providers", required=True)
    ap.add_argument("--questions", default=str(ROOT / "eval" / "questions.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    providers = json.loads(Path(a.providers).read_text())
    qs = json.loads(Path(a.questions).read_text())
    if a.limit:
        qs = qs[: a.limit]
    rows = run(providers, qs)
    print(f"{'model':28s} {'answered':>8s} {'gold':>6s} {'grounded':>9s} {'cited':>6s} {'abst':>5s} {'fail':>5s} {'sec':>6s}")
    for r in rows:
        f = lambda v: "  -  " if v is None else f"{v:.2f}"
        print(f"{r['label'][:28]:28s} {r['answered']:8d} {f(r['gold_recall']):>6s} {f(r['grounded']):>9s} {f(r['cited']):>6s} {r['abstained']:5.2f} {r['failed']:5d} {f(r['latency_s']):>6s}")
    if a.out:
        Path(a.out).write_text(json.dumps({"questions": len(qs), "rows": rows}, indent=1))


if __name__ == "__main__":
    main()
