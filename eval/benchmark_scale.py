"""Scale benchmark: ingestion, indexing, query latency and memory as the corpus grows.

  python eval/benchmark_scale.py --sizes 10 50 200 500 [--queries 30] [--out eval/scale_results.json]

Builds synthetic contracts by re-mixing the clause text of the bundled samples (random party names, numbers and
extra clauses). The corpus is synthetic and repetitive, so absolute numbers say little about real contract
collections; the point is the SHAPE of the curves (how ingest/index/query time and memory grow with N).
Run it on your own machine and report the hardware next to the numbers."""
import argparse, json, os, platform, random, resource, statistics, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LEGALRAG_PERSIST", "0")
from legalrag.workspace import Workspace
from legalrag import evaluation

NAMES = ["Orion", "Vertex", "Alder", "Kestrel", "Lumen", "Harbor", "Quanta", "Meridian", "Zephyr", "Cobalt", "Tandem", "Nimbus"]
SUFFIX = ["Pvt. Ltd.", "Inc.", "LLP", "Ltd.", "Corp."]
EXTRA = ["The Supplier shall maintain adequate insurance during the term.", "Neither Party may assign this Agreement without prior written consent.",
         "Notices must be in writing and delivered to the addresses stated above.", "Each Party shall comply with applicable anti-bribery laws.",
         "This Agreement may be executed in counterparts, each of which is an original."]


def make_corpus(n, seed=11):
    rng = random.Random(seed)
    base = evaluation.eval_workspace()
    templates = [[(c["section"], c["text"]) for c in d["chunks"]] for d in base.docs.values()]
    docs = []
    for i in range(n):
        t = rng.choice(templates)
        a, b = f"{rng.choice(NAMES)} {rng.choice(SUFFIX)}", f"{rng.choice(NAMES)} {rng.choice(SUFFIX)}"
        lines = [f"AGREEMENT {i}", f"This Agreement is made between {a} and {b}.", ""]
        for sec, txt in t[1:]:
            txt = txt.replace("thirty (30)", f"{rng.choice(['fifteen (15)', 'thirty (30)', 'sixty (60)'])}")
            lines += [sec if sec[:1].isdigit() else "1. " + sec, txt, rng.choice(EXTRA), ""]
        docs.append(("\n".join(lines)).encode())
    return docs


def rss_mb():
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(r / 1024 / (1024 if sys.platform == "darwin" else 1), 1)


def bench(n, queries):
    docs = make_corpus(n)
    ws = Workspace(persist=False)
    ws.docs.clear()
    t0 = time.time()
    for i, d in enumerate(docs):
        ws.add(d, f"contract_{i}.txt")
    ingest = time.time() - t0
    t0 = time.time()
    idx = ws.index()
    build = time.time() - t0
    lat = []
    for q in queries:
        t = time.time()
        idx.search(q, top_k=5)
        lat.append(1000 * (time.time() - t))
    lat.sort()
    return {"docs": len(ws.docs), "chunks": len(idx.chunks), "ingest_s": round(ingest, 2), "ingest_ms_per_doc": round(1000 * ingest / n, 1),
            "index_build_s": round(build, 2), "query_p50_ms": round(statistics.median(lat), 1), "query_p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 1),
            "peak_rss_mb": rss_mb(), "backend": idx.backend}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", type=int, nargs="+", default=[10, 50, 200])
    ap.add_argument("--queries", type=int, default=30)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    qs = [q["question"] for q in json.loads((ROOT / "eval" / "questions.json").read_text())]
    qs = (qs * (a.queries // len(qs) + 1))[: a.queries]
    rows = []
    print(f"{'docs':>6s} {'chunks':>7s} {'ingest s':>9s} {'ms/doc':>7s} {'index s':>8s} {'p50 ms':>7s} {'p95 ms':>7s} {'peak MB':>8s}")
    for n in a.sizes:
        r = bench(n, qs)
        rows.append(r)
        print(f"{r['docs']:6d} {r['chunks']:7d} {r['ingest_s']:9.2f} {r['ingest_ms_per_doc']:7.1f} {r['index_build_s']:8.2f} {r['query_p50_ms']:7.1f} {r['query_p95_ms']:7.1f} {r['peak_rss_mb']:8.1f}")
    meta = {"python": platform.python_version(), "machine": platform.platform(), "cpus": os.cpu_count()}
    print("\n" + json.dumps(meta))
    print("Peak RSS is cumulative for the process (it never decreases between sizes); run each size in a fresh process for clean memory numbers.")
    if a.out:
        Path(a.out).write_text(json.dumps({"meta": meta, "rows": rows}, indent=1))


if __name__ == "__main__":
    main()
