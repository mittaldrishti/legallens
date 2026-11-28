"""Hybrid retrieval: BM25 + dense (sentence-transformers or LSA fallback) -> RRF -> rerank -> MMR.

Every stage records a trace so the UI can show exactly how a result was produced.
"""
import math
import os
import re
import time
from collections import Counter
from typing import Dict, List, Optional, Sequence

import numpy as np

from . import hindi, neural

from .text import tokens, stem, STOPWORDS

# Legal query expansion: user wording -> terms that contracts really use.
SYNONYMS = {
    "terminate": ["termination", "cancel", "expire", "expiry", "end"],
    "cancel": ["terminate", "termination", "cancellation"],
    "fire": ["terminate", "termination", "dismissal"],
    "quit": ["resign", "resignation", "terminate"],
    "notice": ["notify", "written notice", "notification"],
    "pay": ["payment", "fees", "invoice", "compensation"],
    "price": ["fees", "payment", "charges", "compensation"],
    "cost": ["fees", "charges", "payment"],
    "money": ["payment", "fees", "compensation"],
    "sue": ["litigation", "dispute", "jurisdiction", "claim"],
    "court": ["jurisdiction", "venue", "governing law", "arbitration"],
    "dispute": ["arbitration", "jurisdiction", "litigation", "mediation"],
    "liable": ["liability", "damages", "indemnify"],
    "liability": ["damages", "indemnify", "limitation of liability", "cap"],
    "damages": ["liability", "losses", "indemnify"],
    "secret": ["confidential", "confidentiality", "proprietary"],
    "confidential": ["confidentiality", "non-disclosure", "proprietary"],
    "renew": ["renewal", "extend", "extension", "automatically renew"],
    "law": ["governing law", "jurisdiction", "governed"],
    "compete": ["non-compete", "competing", "restrict"],
    "own": ["ownership", "intellectual property", "assign", "title"],
    "ip": ["intellectual property", "ownership", "assign"],
    "refund": ["reimburse", "repay", "payment"],
    "late": ["delay", "overdue", "late fee", "interest"],
    "change": ["amend", "modify", "modification", "variation"],
    "assign": ["assignment", "transfer", "novation"],
    "privacy": ["personal data", "data protection", "confidential"],
    "duration": ["term", "period"],
    "length": ["term", "period", "duration"],
    "insurance": ["insure", "coverage"],
    "warranty": ["warrant", "guarantee", "representation"],
}

_EMBEDDER = {"model": None, "name": None, "tried": False}


def get_embedder():
    """Load sentence-transformers once if installed and allowed; otherwise None (LSA fallback)."""
    if _EMBEDDER["tried"]:
        return _EMBEDDER["model"]
    _EMBEDDER["tried"] = True
    if os.getenv("LEGALRAG_EMBEDDINGS", "auto").lower() in ("lsa", "off", "none"):
        return None
    try:
        from sentence_transformers import SentenceTransformer
        name = os.getenv("LEGALRAG_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
        _EMBEDDER["model"], _EMBEDDER["name"] = SentenceTransformer(name), name
    except Exception:
        _EMBEDDER["model"] = None
    return _EMBEDDER["model"]


def embedding_backend() -> str:
    m = get_embedder()
    return f"sentence-transformers ({_EMBEDDER['name']})" if m is not None else "TF-IDF + LSA (offline fallback)"


class BM25:
    def __init__(self, docs_tokens: List[List[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(t) for t in docs_tokens]
        self.len = np.array([len(t) for t in docs_tokens], dtype=float)
        self.avg = float(self.len.mean()) if len(self.len) else 1.0
        df = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(docs_tokens)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def scores(self, q_tokens: Sequence[str]) -> np.ndarray:
        s = np.zeros(len(self.tf))
        for t in set(q_tokens):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, c in enumerate(self.tf):
                f = c.get(t)
                if f:
                    s[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return s


def expand_query(query: str):
    toks = [stem(w) for w in re.findall(r"[a-z0-9']+", query.lower()) if w not in STOPWORDS]
    extra, seen = [], set(toks)
    for w in re.findall(r"[a-z0-9']+", query.lower()):
        for syn in SYNONYMS.get(w, SYNONYMS.get(stem(w), [])):
            if syn not in seen:
                extra.append(syn)
                seen.add(syn)
    return extra[:12]


class HybridIndex:
    def __init__(self, chunks: List[Dict], vector_cache=None):
        self.chunks = chunks
        self.n = len(chunks)
        self.chunk_tokens = [tokens(c["section"] + " " + c["text"]) for c in chunks]
        self.bm25 = BM25(self.chunk_tokens)
        # document-name awareness: "...the NDA", "...the draft", "...employment contract" should favour that file
        generic = {"agreement", "contract", "pdf", "docx", "txt", "master", "general"}
        alias = {"non-disclosure": ["nda", "confidentiality"], "employment": ["employee", "job", "salary"],
                 "lease": ["rent", "tenant", "landlord"], "loan": ["borrower", "lender"]}
        self.doc_tokens = {}
        for c in chunks:
            if c["doc_id"] in self.doc_tokens:
                continue
            raw = (c["document"].rsplit(".", 1)[0].replace("_", " ") + " " + c.get("doc_type", "")).lower()
            extra = [a for k, v in alias.items() if k in raw for a in v]
            self.doc_tokens[c["doc_id"]] = (set(tokens(raw + " " + " ".join(extra))) | set(re.findall(r"v\d+", raw))) - generic
        self.embed_model = get_embedder()
        t0 = time.time()
        if self.embed_model is not None:
            self.vecs = self._embed_cached([c["text"] for c in chunks], vector_cache)
            self.backend = "sentence-transformers"
        else:
            self._fit_lsa()
            self.backend = "lsa"
        self.index_seconds = time.time() - t0

    def _embed_cached(self, texts, cache):
        """Embed with a persistent cache (SQLite vector store): only new/changed chunks hit the model."""
        import hashlib
        keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
        model_name = _EMBEDDER["name"] or "st"
        have = cache.vec_get(keys, model_name) if cache else {}
        miss = [i for i, k in enumerate(keys) if k not in have]
        self.cache_hits, self.cache_misses = len(keys) - len(miss), len(miss)
        if miss:
            enc = np.asarray(self.embed_model.encode([texts[i] for i in miss], normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)
            new = {keys[i]: enc[j] for j, i in enumerate(miss)}
            if cache:
                cache.vec_put(new, model_name)
            have.update(new)
        return np.vstack([have[k] for k in keys])

    def _fit_lsa(self):
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.decomposition import TruncatedSVD
        texts = [c["section"] + ". " + c["text"] for c in self.chunks]
        self.tfidf = TfidfVectorizer(sublinear_tf=True, ngram_range=(1, 2), min_df=1, stop_words="english")
        X = self.tfidf.fit_transform(texts)
        comps = min(128, X.shape[0] - 1, X.shape[1] - 1)
        if comps >= 2:
            self.svd = TruncatedSVD(n_components=comps, random_state=7)
            V = self.svd.fit_transform(X)
            # concatenate sparse tf-idf cosine signal with latent semantic signal
            self._lsa_vecs = V / (np.linalg.norm(V, axis=1, keepdims=True) + 1e-9)
        else:
            self.svd, self._lsa_vecs = None, None
        self._X = X
        self.vecs = self._lsa_vecs if self._lsa_vecs is not None else None

    def _dense_scores(self, query: str) -> np.ndarray:
        if self.backend == "sentence-transformers":
            q = np.asarray(self.embed_model.encode([query], normalize_embeddings=True, show_progress_bar=False))[0]
            return self.vecs @ q
        Xq = self.tfidf.transform([query])
        sparse_cos = (self._X @ Xq.T).toarray().ravel()
        if self.svd is None:
            return sparse_cos
        qv = self.svd.transform(Xq)
        qv = qv / (np.linalg.norm(qv, axis=1, keepdims=True) + 1e-9)
        return 0.5 * (self._lsa_vecs @ qv[0]) + 0.5 * sparse_cos

    # ------------------------------------------------------------------ search
    def search(self, query: str, top_k: int = 5, doc_ids: Optional[Sequence[str]] = None, mode: str = "hybrid",
               expand: bool = True, rerank: bool = True, mmr: bool = True, rrf_k: int = 60, cross: Optional[bool] = None) -> Dict:
        trace = {"steps": []}
        t0 = time.time()
        allowed = np.ones(self.n, dtype=bool)
        if doc_ids:
            allowed = np.array([c["doc_id"] in set(doc_ids) for c in self.chunks])
        if not allowed.any():
            return {"hits": [], "trace": {"steps": [{"name": "Scope", "detail": "No documents in scope."}]}}
        pool_n = int(allowed.sum())
        trace["steps"].append({"name": "Scope", "detail": f"Searching {pool_n} chunks across "
                               f"{len(set(c['doc_id'] for c, a in zip(self.chunks, allowed) if a))} document(s)."})

        extra = expand_query(query) if expand else []
        hi = hindi.to_english_terms(query) if hindi.is_hindi(query) else ""
        if hi:
            extra = extra + hi.split()
            trace["steps"].append({"name": "Hindi bridge", "detail": "Mapped Hindi legal terms to English: " + hi})
        q_text = query + (" " + " ".join(extra) if extra else "")
        q_tokens = tokens(q_text)
        if expand:
            trace["steps"].append({"name": "Query expansion", "detail": ("Added legal synonyms: " + ", ".join(extra))
                                   if extra else "No expansion terms matched."})

        neg = -1e9
        bm = self.bm25.scores(q_tokens)
        bm = np.where(allowed, bm, neg)
        dn = self._dense_scores(query)
        dn = np.where(allowed, dn, neg)
        bm_order = [int(i) for i in np.argsort(-bm) if allowed[i]][:50]
        dn_order = [int(i) for i in np.argsort(-dn) if allowed[i]][:50]
        trace["steps"].append({"name": "BM25 (keyword)", "detail": "Top: " + self._label(bm_order[:3])})
        trace["steps"].append({"name": "Dense (semantic)", "detail": f"{'MiniLM embeddings' if self.backend == 'sentence-transformers' else 'LSA vectors'}. Top: " + self._label(dn_order[:3])})

        fused: Dict[int, float] = {}
        use_bm, use_dn = mode in ("hybrid", "bm25"), mode in ("hybrid", "dense")
        if use_dn:
            for r, i in enumerate(dn_order, 1):
                fused[i] = fused.get(i, 0) + 1.0 / (rrf_k + r)
        if use_bm:
            for r, i in enumerate(bm_order, 1):
                if bm[i] > 0:
                    fused[i] = fused.get(i, 0) + 1.0 / (rrf_k + r)
        if not fused:
            return {"hits": [], "trace": trace}
        ranked = sorted(fused, key=fused.get, reverse=True)[: max(top_k * 3, 12)]
        trace["steps"].append({"name": "Rank fusion (RRF)", "detail": f"Merged the two rankings with reciprocal-rank fusion (k={rrf_k}); {len(ranked)} candidates kept."})

        q_stems = set(tokens(query))
        scores = {}
        if rerank:
            max_f = max(fused[i] for i in ranked)
            q_bigrams = set(zip(tokens(query)[:-1], tokens(query)[1:]))
            for i in ranked:
                ct = set(self.chunk_tokens[i])
                cov = len(q_stems & ct) / max(1, len(q_stems))
                bg = set(zip(self.chunk_tokens[i][:-1], self.chunk_tokens[i][1:]))
                phrase = len(q_bigrams & bg) / max(1, len(q_bigrams)) if q_bigrams else 0
                sec_t = set(tokens(self.chunks[i]["section"]))
                sec = len(q_stems & sec_t) / max(1, len(q_stems))
                doc_hit = 1.0 if (q_stems & self.doc_tokens.get(self.chunks[i]["doc_id"], set())) else 0.0
                scores[i] = 0.40 * (fused[i] / max_f) + 0.28 * cov + 0.14 * phrase + 0.08 * min(1.0, sec * 2) + 0.10 * doc_hit
            ranked.sort(key=lambda i: scores[i], reverse=True)
            trace["steps"].append({"name": "Rerank", "detail": "Re-scored candidates on fused rank (40%), query-term coverage (28%), phrase match (14%), section-title match (8%) and document-name match (10%)."})
        else:
            m = max(fused[i] for i in ranked)
            scores = {i: fused[i] / m for i in ranked}

        use_ce = (rerank if cross is None else cross) and neural.cross_encoder() is not None
        if use_ce:
            pool = ranked[: max(top_k * 2, 8)]
            ce = neural.ce_scores(query, [self.chunks[i]["text"] for i in pool])
            lo, hi = min(ce), max(ce)
            for i, v in zip(pool, ce):
                scores[i] = 0.4 * scores[i] + 0.6 * ((v - lo) / (hi - lo) if hi > lo else 0.5)
            ranked = sorted(pool, key=lambda i: scores[i], reverse=True) + [i for i in ranked if i not in pool]
            trace["steps"].append({"name": "Cross-encoder", "detail": f"Re-scored the top {len(pool)} candidates with a cross-encoder (60% of final score)."})

        selected = ranked[:top_k]
        if mmr and len(ranked) > top_k and self.vecs is not None:
            pool = ranked[: top_k * 3]
            selected = [pool[0]]
            while len(selected) < top_k and len(selected) < len(pool):
                best, best_v = None, -1e9
                for i in pool:
                    if i in selected:
                        continue
                    sim = max(float(self.vecs[i] @ self.vecs[j]) for j in selected)
                    v = 0.75 * scores[i] - 0.25 * sim
                    if v > best_v:
                        best, best_v = i, v
                selected.append(best)
            trace["steps"].append({"name": "Diversity (MMR)", "detail": "Dropped near-duplicate passages so the evidence set covers more ground."})
        selected.sort(key=lambda i: scores[i], reverse=True)

        hits = []
        coverages = []
        for i in selected:
            c = dict(self.chunks[i])
            ct = set(self.chunk_tokens[i])
            cov = len(q_stems & ct) / max(1, len(q_stems))
            coverages.append(cov)
            c.update({"score": float(scores[i]), "coverage": cov, "dense": float(dn[i]), "bm25": float(bm[i]),
                      "matched_terms": sorted(q_stems & ct)[:8]})
            hits.append(c)
        union = set().union(*[set(self.chunk_tokens[i]) for i in selected[:3]]) if selected else set()
        trace["query_coverage"] = len(q_stems & union) / max(1, len(q_stems))
        trace["steps"].append({"name": "Selected", "detail": f"Returned top {len(hits)} passages in {1000 * (time.time() - t0):.0f} ms."})
        trace["latency_ms"] = round(1000 * (time.time() - t0))
        return {"hits": hits, "trace": trace}

    def _label(self, idxs):
        return "; ".join(f"{self.chunks[i]['document'][:22]} · {self.chunks[i]['section'][:28]}" for i in idxs) or "—"
