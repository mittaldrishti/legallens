"""In-process workspace: documents, lazy analysis cache, retrieval index, optional JSON persistence."""
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from .chunking import make_chunks
from .clauses import review_document
from .compare import compare_docs
from .ingestion import parse_file
from . import legalcheck
from .insights import (classify, extract_dates, extract_facts, extract_obligations, glossary_for, redact_text,
                       scan_pii, summarise)
from .retrieval import HybridIndex
from . import balance as balance_mod, keydates, mlclause, playbook as pb, qa_check
from .perspective import rescore_review
from .suggest import suggestion_for

DATA_DIR = Path(os.getenv("LEGALRAG_DATA", Path(__file__).resolve().parent.parent / "data"))
PERSIST = os.getenv("LEGALRAG_PERSIST", "1") != "0"


class Workspace:
    def __init__(self, persist: bool = None, user_id="local", db=None):
        self.db, self.user_id = db, user_id
        self.persist = (PERSIST if persist is None else persist) and db is None   # JSON file only when no DB
        self.docs: Dict[str, Dict] = {}
        self._analysis: Dict[str, Dict] = {}
        self._index: Optional[HybridIndex] = None
        self._lock = threading.RLock()
        self._load()

    # ---------------------------------------------------------- persistence
    def _path(self):
        return DATA_DIR / "workspace.json"

    def _load(self):
        if self.db is not None:
            for d in self.db.load_docs(self.user_id):
                self.docs[d["id"]] = d
            legacy = self._path()
            if not self.docs and self.user_id == "local" and legacy.exists():   # one-time import from v2/v3
                try:
                    for d in json.loads(legacy.read_text()):
                        self.docs[d["id"]] = d
                        self.db.save_doc(self.user_id, d)
                except Exception:
                    pass
            return
        if not self.persist or not self._path().exists():
            return
        try:
            for d in json.loads(self._path().read_text()):
                self.docs[d["id"]] = d
        except Exception:
            self.docs = {}

    def _save(self, doc=None, deleted=None, cleared=False):
        if self.db is not None:
            if cleared:
                self.db.clear_docs(self.user_id)
            if deleted:
                self.db.delete_doc(self.user_id, deleted)
            if doc:
                self.db.save_doc(self.user_id, doc)
            return
        if not self.persist:
            return
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            self._path().write_text(json.dumps(list(self.docs.values())))
        except Exception:
            pass

    # ------------------------------------------------------------ documents
    def add(self, data: bytes, filename: str) -> Dict:
        with self._lock:
            sha = None
            pages, meta = parse_file(data, filename)
            sha = meta["sha1"]
            for d in self.docs.values():
                if d["sha1"] == sha:
                    return self.public(d, duplicate=True)
            doc_id = uuid.uuid4().hex[:10]
            chunks = make_chunks(pages, doc_id, filename)
            full = "\n".join(c["text"] for c in chunks)
            dtype = classify(full)
            for c in chunks:
                c["doc_type"] = dtype["type"]
            doc = {"id": doc_id, "name": filename, "sha1": sha, "added": time.time(), "pages": pages, "chunks": chunks,
                   "meta": {k: v for k, v in meta.items() if k != "sha1"}, "type": dtype}
            self.docs[doc_id] = doc
            self._index = None
            self._save(doc=doc)
            return self.public(doc)

    def delete(self, doc_id: str) -> bool:
        with self._lock:
            if doc_id not in self.docs:
                return False
            del self.docs[doc_id]
            self._analysis.pop(doc_id, None)
            self._index = None
            self._save(deleted=doc_id)
            return True

    def clear(self):
        with self._lock:
            self.docs.clear()
            self._analysis.clear()
            self._index = None
            self._save(cleared=True)

    def public(self, d: Dict, duplicate: bool = False) -> Dict:
        if "legal" not in d:   # computed once; also covers documents saved by older versions
            d["legal"] = legalcheck.check("\n".join(c["text"] for c in d["chunks"]))
        return {"legal": d["legal"], "id": d["id"], "name": d["name"], "type": d["type"]["type"], "type_confidence": d["type"]["confidence"],
                "pages": d["meta"].get("page_count", len(d["pages"])), "words": d["meta"].get("words", 0),
                "chunks": len(d["chunks"]), "ocr_pages": d["meta"].get("ocr_pages", 0), "added": d["added"],
                "page_estimated": bool(d["pages"] and d["pages"][0].get("estimated")), "duplicate": duplicate,
                "sections": len({c["section"] for c in d["chunks"]})}

    def list(self) -> List[Dict]:
        return [self.public(d) for d in sorted(self.docs.values(), key=lambda d: d["added"])]

    def get(self, doc_id: str) -> Optional[Dict]:
        return self.docs.get(doc_id)

    # ------------------------------------------------------------- analysis
    def _base(self, doc_id: str) -> Dict:
        with self._lock:
            if doc_id in self._analysis:
                return self._analysis[doc_id]
            d = self.docs[doc_id]
            chunks = d["chunks"]
            by_id = {c["chunk_id"]: c for c in chunks}
            review = review_document(chunks, d["type"]["type"])
            for f in review["findings"]:  # fairer replacement wording + redline for risky clauses
                if f["severity"] in ("high", "medium"):
                    f["suggestion"] = suggestion_for(f["clause"], by_id[f["chunk_id"]]["text"])
            facts = extract_facts(chunks)
            pii = scan_pii(chunks)
            dates = extract_dates(chunks)
            obligations = extract_obligations(chunks)
            a = {
                "doc": self.public(d), "review": review, "facts": facts,
                "summary": summarise(chunks, facts, review, d["type"]["type"]),
                "dates": dates, "obligations": obligations, "pii": pii, "glossary": glossary_for(chunks),
                "balance": balance_mod.balance(chunks),
                "qa": qa_check.check(chunks, facts),
                "keydates": keydates.calculate(facts, dates),
                "ml": mlclause.second_opinion(chunks, review["findings"]),
            }
            self._analysis[doc_id] = a
            return a

    def analysis(self, doc_id: str, perspective: str = "neutral", rules=None) -> Dict:
        base = self._base(doc_id)
        d = self.docs[doc_id]
        out = dict(base)
        out["review"] = rescore_review(base["review"], perspective if perspective in ("provider", "client") else "neutral")
        results = pb.evaluate(d["chunks"], rules or pb.DEFAULT_PLAYBOOK, d["type"]["type"], base["facts"])
        out["playbook"] = {"results": results, "summary": pb.summary(results), "default": rules is None}
        out["perspective"] = out["review"].get("perspective", "neutral")
        return out

    def portfolio(self, doc_ids: List[str], perspective: str = "neutral") -> Dict:
        ids = [i for i in doc_ids if i in self.docs] or list(self.docs)
        analyses = [self.analysis(i, perspective) for i in ids]
        rows = [("Document type", lambda a: a["doc"]["type"]), ("Risk score", lambda a: f"{a['review']['risk_score']} · {a['review']['risk_grade']}"),
                ("Playbook compliance", lambda a: (f"{a['playbook']['summary']['compliance']}%" if a["playbook"]["summary"]["compliance"] is not None else "—")),
                ("Balance index", lambda a: (str(a["balance"]["index"]) + " · " + a["balance"]["label"]) if a["balance"]["index"] is not None else a["balance"]["label"]),
                ("Drafting-quality score", lambda a: str(a["qa"]["score"]))]
        labels = ["Party A", "Party B", "Effective date", "Term / duration", "Governing law", "Termination / renewal notice", "Fees / payment", "Liability cap", "Renewal", "Non-compete"]
        matrix = [{"label": name, "values": [fn(a) for a in analyses]} for name, fn in rows]
        for lab in labels:
            vals = []
            for a in analyses:
                f = next((x for x in a["facts"] if x["label"] == lab), None)
                vals.append({"value": f["value"][:110], "chunk_id": f["chunk_id"]} if f else None)
            if any(vals):
                matrix.append({"label": lab, "values": vals})
        sev = {"high": 3, "medium": 2, "low": 1}
        clauses = sorted({f["clause"] for a in analyses for f in a["review"]["findings"]} | {m["clause"] for a in analyses for m in a["review"]["missing"]})
        heat = []
        for cl in clauses:
            cells = []
            for a in analyses:
                fs = [f["severity"] for f in a["review"]["findings"] if f["clause"] == cl]
                if fs:
                    cells.append(max(fs, key=lambda x: sev[x]))
                else:
                    cells.append("missing" if any(m["clause"] == cl for m in a["review"]["missing"]) else "absent")
            heat.append({"clause": cl, "cells": cells})
        return {"docs": [{"id": a["doc"]["id"], "name": a["doc"]["name"]} for a in analyses], "matrix": matrix, "heatmap": heat}

    def clause_search(self, name: str, doc_ids: List[str], perspective: str = "neutral") -> List[Dict]:
        out = []
        for i in [i for i in doc_ids if i in self.docs] or list(self.docs):
            for f in self.analysis(i, perspective)["review"]["findings"]:
                if f["clause"].lower() == name.lower():
                    out.append(f)
        sev = {"high": 0, "medium": 1, "low": 2}
        return sorted(out, key=lambda f: sev[f["severity"]])

    def redacted(self, doc_id: str) -> str:
        a = self._base(doc_id)
        return redact_text(self.docs[doc_id]["chunks"], a["pii"])

    # ------------------------------------------------------------ retrieval
    def index(self) -> Optional[HybridIndex]:
        with self._lock:
            if self._index is None:
                chunks = [c for d in self.docs.values() for c in d["chunks"]]
                self._index = HybridIndex(chunks, vector_cache=self.db) if chunks else None
            return self._index

    def compare(self, a_id: str, b_id: str) -> Dict:
        A, B = self.docs[a_id], self.docs[b_id]
        return compare_docs(A["chunks"], B["chunks"], self._base(a_id), self._base(b_id), A["name"], B["name"])

    def context(self, chunk_id: str, radius: int = 1) -> Dict:
        doc_id, idx = chunk_id.split(":")
        d = self.docs.get(doc_id)
        if not d:
            return {}
        idx = int(idx)
        lo, hi = max(0, idx - radius), min(len(d["chunks"]), idx + radius + 1)
        return {"document": d["name"], "doc_id": doc_id, "target": chunk_id, "chunks": d["chunks"][lo:hi]}
