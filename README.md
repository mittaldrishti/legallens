# LegalLens AI — Explainable RAG for Legal Document Analysis

A web app that reads contracts the way a reviewer would: ask questions with **clickable citations**, get an automatic
**summary, key facts, clause-by-clause risk review, obligations and deadlines**, **compare two versions** with a redline,
and **scan/redact personal data**. Every step of every answer is shown to you ("how it works").

> Academic prototype. Not legal advice. Flags are explainable pattern rules; always verify with a qualified lawyer.

**UI (v4.1):** new Espresso + orange theme, Bricolage Grotesque / Plus Jakarta Sans fonts (loaded from Google Fonts; falls back to system fonts offline), SVG nav icons. Colours live in `:root` at the top of `static/style.css`.

## New in v4 (what was added, and how much of it was run)

| Area | What was added | Status here |
|---|---|---|
| **Platform** | SQLite storage · accounts (PBKDF2 hashing, signed session cookie, login throttle) · per-user workspaces · audit log · persistent embedding cache (the "vector store") | Tested (unit + HTTP-level + browser) |
| **India layer** | Contract Act s.27 / s.74 / s.28 flags, Arbitration Act s.12(5), Registration Act s.17 for leases, stamp-duty hint, DPDP Act 2023, foreign-law note; curated landmark-case pointers (labelled *verify before citing*); Hindi queries (Devanagari tokens + small legal lexicon) | Tested on small fixtures. Heuristic flags, not legal advice. The case list is short and written from memory: verify every citation |
| **Knowledge graph** | Parties, obligations, dates, periods, amounts as an SVG graph | Tested |
| **Negotiation pack** | Counter-proposal list + email draft from playbook failures and risky clauses | Tested |
| **Cross-encoder reranker** | Optional (`LEGALRAG_RERANKER`), adds a stage and an Eval Lab row | Plumbing tested with a fake model. **Real model not run** |
| **NLI citation check** | Optional (`LEGALRAG_NLI`): a cited claim must be *entailed*, which catches "30 days" → "90 days" rewrites that word-overlap misses | Plumbing tested with a fake model. **Real model not run** |
| **CUAD pipeline** | `ml/cuad_convert.py` (CUAD v1 → labelled sentences, split **by contract**), hold-out evaluation, `ml/finetune_legalbert.py` | Converter and hold-out tested on a tiny CUAD-format fixture. **Fine-tuning script never run; CUAD not downloaded** |
| **LLM comparison** | `eval/compare_llms.py`: Ollama / OpenAI / Anthropic on identical evidence | Tested against a mock server only |
| **User study** | Timed tasks, facilitator key, paired t-test + Wilcoxon + effect size + CI, CSV export | Tested with synthetic rows. **No real participants** |
| **Scale benchmark** | `eval/benchmark_scale.py` (ingest, index, query latency, memory up to 1,000 synthetic contracts) | Run on a 2-CPU sandbox; see below |
| **Docker / CI** | `Dockerfile`, `docker-compose.yml`, GitHub Actions workflow | Files written; **not built or run** here |

**Install sizes.** `requirements.txt` is the light default (no torch). `ML=1 ./run.sh` adds `requirements-ml.txt`
(sentence-transformers, transformers, torch: several GB). `EXTRA=1` adds OCR packages.

**Accounts.** Off by default (single local user). `LEGALRAG_AUTH=1` turns on login; the first account created is the admin.
Set `LEGALRAG_SECRET` to a long random string in production. Documents are stored as extracted text in `data/legallens.db`
(not encrypted at rest); use HTTPS in front of it if you expose it.

**Sandbox scale numbers** (synthetic, repetitive contracts, TF-IDF+LSA backend, 2 CPUs; your hardware will differ):

| docs | chunks | index build | query p50 | query p95 |
|---|---|---|---|---|
| 10 | 118 | 0.12 s | 2.1 ms | 3.9 ms |
| 200 | 2,231 | 0.29 s | 5.0 ms | 7.2 ms |
| 1,000 | 11,398 | 1.59 s | 23 ms | 43 ms |

Query time grows roughly linearly with chunk count (the search is exact, not approximate). That is fine to a few thousand
documents and would need an ANN index (FAISS/HNSW) beyond that; FAISS is **not** implemented.

## New in v3 (original features)

| Feature | What it does | Where |
|---|---|---|
| **Perspective-aware risk** | Choose "client side" or "provider side". Every clause is tagged with the side it favours (from grammatical subject + verb type: right / burden / protection) and severity is re-weighted for you | Review → *View as* |
| **Obligation Balance Index** | 0-100 score of how evenly duties **and** rights are spread between the two sides, with the raw counts | Review → Overview |
| **Key-date calculator + .ics** | Computes dates the contract implies but never states: term end, and the **last day to give non-renewal notice**; exports a calendar file with a 14-day reminder | Review → Dates |
| **Drafting-quality checker** | Number/word mismatches ("thirty (20)"), references to non-existent sections, possibly undefined terms, vague language, over-long sentences, Flesch readability | Review → Drafting QA |
| **Playbook compliance** | 12 editable policy rules (JSON) checked with evidence: pass / fail / n/a | Review → Playbook |
| **Replacement wording + redline** | Fairer standard clause for each risky clause, with a word-level redline against the current text | Review → Risks |
| **Portfolio view** | Key-terms matrix and clause-risk heatmap across all documents; "find this clause everywhere" | Portfolio |
| **Trained clause classifier** | TF-IDF (word + char n-grams) + logistic regression "second opinion" next to the rules | Overview, Eval Lab |
| **Eval Lab** | One click: retrieval ablation (BM25 / dense / hybrid / rerank / expansion) + rules-vs-ML clause detection, with charts | Eval Lab |

See **REPORT_GUIDE.md** for how to present these as research contributions, plus viva questions.

## What's inside

| Area | Features |
|---|---|
| **Library** | Multi-upload (drag & drop) of PDF / DOCX / TXT · OCR fallback for scanned PDFs · duplicate detection · document-type detection (NDA, employment, services, lease, licence, sale, loan) · remove documents · choose which documents are "in scope" |
| **Ask** | Chat with history (saved in your browser) · follow-up questions understood · suggested questions per document type · numbered citations that open a **source viewer with the passage highlighted** · confidence meter · **groundedness check** (each cited claim verified against its source) · abstains when evidence is weak · export chat |
| **Review** | Overall risk score + gauge · plain-English "at a glance" · key facts (parties, dates, term, governing law, fees, notice, liability cap…) each linked to its source · ~20 clause types with Low/Medium/High severity, the reason, and a suggested negotiation point · missing-clause detection · obligations by party · timeline of dates and deadlines · privacy scan + redacted download · legal glossary · export report (.md / .html) |
| **Compare** | True document-to-document comparison: clause alignment, modified/added/removed/unchanged, word-level redline, clause-risk shift, changed key terms, overall verdict |
| **How it works** | Live pipeline explanation, per-question trace (the actual numbers), retrieval settings for ablations (BM25 only / semantic only / hybrid, expansion, rerank, MMR) |

## How the pipeline works

```
Upload → Parse (PyMuPDF/pdfplumber/pypdf, OCR fallback; python-docx)
       → Section-aware chunking (clause & heading detection, page + section metadata)
       → Index: BM25  +  semantic vectors (MiniLM if installed, else TF-IDF+LSA)
Ask    → follow-up rewrite → legal query expansion → BM25 ∥ dense → Reciprocal-Rank Fusion
       → rerank (fused rank, term coverage, phrase, section title, document name) → MMR de-duplication
       → abstain if evidence weak → answer (LLM or extractive, numbered sources only)
       → verify citations (groundedness) → confidence score
```

Review features run on the same chunks: clause patterns with additive risk "signals" (every point has a stated reason),
regex extractors for facts, dates, obligations and PII (incl. India: PAN, Aadhaar, GSTIN, IFSC).

## Run it

```bash
./run.sh          # macOS / Linux  (creates .venv, installs, starts the server)
run.bat           # Windows
```
or manually:
```bash
python -m venv .venv && source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python server.py                                        # → http://127.0.0.1:8000
```
Optional extras: `ML=1 ./run.sh` (neural models) · `EXTRA=1 ./run.sh` (OCR) · `docker compose up` (needs Docker).
Click **Load sample contracts** in the app to try it immediately.

* **No API key needed.** Without one, answers are extractive (the best matching sentences, each cited).
* **Generated answers:** set `OPENAI_API_KEY` (or `ANTHROPIC_API_KEY`) in `.env`. `OPENAI_BASE_URL` lets you point at any
  OpenAI-compatible server. Retrieved passages are sent to the provider — don't use confidential documents with third-party LLMs.
* **Neural semantic search:** `sentence-transformers` is in requirements; the first run downloads the MiniLM model. If it is
  not installed the app automatically falls back to offline TF-IDF+LSA and says so in the sidebar.
* **Scanned PDFs:** install the Tesseract program (`brew install tesseract` / `apt install tesseract-ocr` / the Windows installer),
  plus `poppler` for `pdf2image`. The sidebar shows "OCR" when it is available.
* Documents are stored (as extracted text, not the original files) in `data/legallens.db` (v2/v3 `workspace.json` is imported once). Set `LEGALRAG_PERSIST=0` for the JSON-free in-memory mode used by tests.

## Project layout
```
server.py                 Starlette API + static hosting
static/                   index.html · style.css · app.js  (no build step)
legalrag/ingestion.py     PDF/DOCX/TXT parsing + OCR
legalrag/chunking.py      section-aware chunking
legalrag/retrieval.py     BM25 + dense + RRF + rerank + MMR + query expansion (with traces)
legalrag/answering.py     follow-up rewrite, extractive/LLM answers, abstention, groundedness, confidence
legalrag/llm.py           OpenAI-compatible / Anthropic over HTTPS (no SDK)
legalrag/clauses.py       clause library, risk signals, missing-clause detection
legalrag/insights.py      doc type, key facts, dates, obligations, PII + redaction, glossary, summary
legalrag/compare.py       clause alignment + redline + risk delta
legalrag/report.py        Markdown / HTML export
legalrag/perspective.py   who a clause favours; side-adjusted severity
legalrag/balance.py       Obligation Balance Index
legalrag/playbook.py      editable policy rules + compliance check
legalrag/suggest.py       replacement-clause library + redline
legalrag/qa_check.py      drafting-quality checks
legalrag/keydates.py      key-date calculator + .ics export
legalrag/mlclause.py      trained clause classifier + rules-vs-ML evaluation
legalrag/evaluation.py    shared evaluation code (Eval Lab + scripts)
ml/                       seed data · train_clause_classifier.py · cuad_convert.py · finetune_legalbert.py
legalrag/workspace.py     per-user document store, analysis cache, index
legalrag/db.py            SQLite: users, documents, embedding cache, audit, study
legalrag/auth.py          password hashing, signed sessions, ASGI auth middleware
legalrag/india.py         Indian-law flags; legalrag/caselaw.py curated case pointers; legalrag/hindi.py Hindi bridge
legalrag/graph.py         knowledge graph (SVG); legalrag/draft.py negotiation pack
legalrag/neural.py        optional cross-encoder, NLI model, fine-tuned clause model (lazy, off by default)
legalrag/study.py         user-study storage + paired statistics
eval/                     retrieval ablation · compare_llms.py · benchmark_scale.py · study_tasks.json · question set
sample_docs/              4 fictional sample contracts (+ generator)
tests/                    pytest suite
```

## API (all JSON)
`POST /api/documents` (multipart `files`) · `GET /api/documents` · `DELETE /api/documents/{id}` · `GET /api/documents/{id}/analysis` ·
`GET /api/documents/{id}/redacted` · `GET /api/context?chunk_id=…` · `POST /api/chat` · `POST /api/compare` · `GET /api/report?doc_ids=a,b&format=md|html` · `GET /api/documents/{id}/analysis?perspective=neutral|client|provider` · `POST /api/documents/{id}/playbook` · `GET /api/documents/{id}/calendar.ics` · `GET /api/portfolio` · `GET /api/clauses?name=` · `GET /api/eval` · `GET /api/status` · `GET /api/documents/{id}/india` · `GET /api/documents/{id}/graph` · `POST /api/documents/{id}/draft` · `POST /api/auth/register|login|logout` · `GET /api/auth/me` · `GET /api/audit` · `GET /api/study/tasks|results|export.csv` · `POST /api/study/record|clear`

## Test and evaluate
```bash
python -m pytest -q
python eval/eval_retrieval.py          # Recall@k / MRR ablation over eval/questions.json
python ml/train_clause_classifier.py   # cross-validated classifier vs rule engine
# real data (you download CUAD yourself):
python ml/cuad_convert.py --cuad CUADv1.json --out ml/cuad
python ml/train_clause_classifier.py --train ml/cuad/train.json --test ml/cuad/test.json
python ml/finetune_legalbert.py --train ml/cuad/train.json --test ml/cuad/test.json   # needs requirements-ml.txt, ideally a GPU
python eval/compare_llms.py --providers eval/llm_providers.example.json                 # edit models/keys first
python eval/benchmark_scale.py --sizes 10 100 1000
```
The bundled question set (20 questions) and clause set (116 sentences) are small, partly hand-written and use fictional contracts: they prove the harness works, they are **not** benchmarks.
Use real public contracts (e.g. CUAD) and a held-out test split for your report.

## Known limitations
- Clause/risk detection is pattern-based: it can miss context, negation and jurisdiction-specific meaning, and it flags from a
  neutral standpoint (it does not know which party you are).
- Extractive mode quotes the document and does not reason across clauses; use an LLM key for synthesis and still check citations.
- DOCX/TXT have no fixed pages; page numbers are estimates (shown as ≈).
- Key-fact extraction is regex-based and tuned for English contracts.
- Accounts exist but data is not encrypted at rest and there is no password reset or email verification. Treat it as a prototype before handling real client data.
- The India checks are keyword heuristics; the case list is a short curated set. Neither replaces an Indian advocate.
- The bundled eval sets are synthetic. No result in this repo was measured on CUAD or on real users.

## Ideas for further research
Run the new optional models on real data and report the numbers: cross-encoder vs the heuristic reranker, fine-tuned LegalBERT vs TF-IDF
on CUAD (contract-level split), NLI vs lexical groundedness on a hand-labelled set of faithful/unfaithful answers, local vs hosted LLMs,
a real user study. Also: section-aware vs fixed-window chunking ablation, ANN index for large corpora, fuller Hindi support.
