# Final-year report & viva guide — LegalLens AI

## Suggested title
**LegalLens AI: An Explainable, Perspective-Aware Hybrid RAG Framework for Contract Review and Clause-Risk Screening**

## Abstract (draft — fill in your measured numbers)
Reviewing contracts is slow and error-prone. We present LegalLens AI, a retrieval-augmented system that (i) answers questions with
verifiable citations using hybrid lexical-semantic retrieval, legal-aware reranking and abstention, (ii) screens clauses with an explainable
rule engine complemented by a trained classifier, and (iii) introduces perspective-aware risk scoring, an Obligation Balance Index,
a key-date calculator and a drafting-quality checker. On <N> questions over <M> contracts, hybrid retrieval with reranking improved
MRR from <x> (BM25) to <y>; …

## Problem statement and objectives
1. Retrieve the right clause for a plain-English question (Recall@k, MRR).
2. Never state something the document does not say (abstention + citation verification).
3. Make risk *explainable* and *relative to the user's side*.
4. Surface things a reviewer must otherwise compute or notice by hand (dates, inconsistencies, one-sidedness).

## Original contributions (what is yours)
| # | Contribution | Method (one line) | How to evaluate it |
|---|---|---|---|
| C1 | **Perspective-aware risk** | Infer which side a sentence favours from its subject role and verb class (right / burden / protection / restriction), then shift severity one level for the chosen side | Hand-label ~100 clauses with "favours provider / client / mutual"; report accuracy; show score shifts on sample contracts |
| C2 | **Obligation Balance Index** | `OBI = 100·(1 − |tilt|)`, `tilt = (benefit_P + burden_C − benefit_C − burden_P) / total` over party-subject sentences | Correlate OBI with lawyer-rated "one-sidedness" on 20–30 contracts (Spearman ρ) |
| C3 | **Key-date calculator** | effective date + term → end date; end − notice → last non-renewal date; exported as `.ics` | Check against dates computed by hand on N contracts (exact-match accuracy) |
| C4 | **Drafting-quality checker** | numeral-vs-words mismatch, dangling `Section n` references, undefined-term candidates, vagueness lexicon, readability | Seed contracts with known planted errors; report precision/recall (a planted-error test is in `tests/`) |
| C5 | **Document-aware hybrid reranker** | RRF of BM25 + dense, then rerank on term coverage, phrase match, section-title and document-name match, then MMR | Ablation in Eval Lab (also add *no document-name signal*) |
| C6 | **Grounded answering** | Abstain when query-term coverage < 34 %; per-claim lexical support check; confidence score | Manual citation-support rate; unsupported-claim rate with/without abstention |
| C7 | **Rules + learned classifier** | High-precision rules, plus a TF-IDF word+char logistic-regression "second opinion" | Precision/recall/F1 on a held-out labelled set (use CUAD) |

| C8 | **Entailment-checked citations** | A cited claim must be entailed by its sources (NLI), not just share words with them | Hand-label ~100 answers as faithful/unfaithful (include number-swap cases); report precision/recall of NLI vs lexical check |
| C9 | **India-aware review layer** | Pattern flags tied to Contract Act s.27/s.74/s.28, Arbitration Act s.12(5), Registration Act s.17, DPDP Act, plus Hindi query bridge | Have a lawyer or law student label ~30 contracts; report precision/recall of each flag, and Hindi-vs-English retrieval accuracy |
| C10 | **Negotiation pack + knowledge graph** | Playbook failures → counter-clauses and email; parties/obligations/dates/amounts graph | Usefulness rating in the user study; graph extraction accuracy against a hand-built graph |

## Platform and engineering evidence
SQLite storage, accounts with PBKDF2 + signed sessions, per-user isolation, audit log, embedding cache, Docker, CI, scale benchmark
(`eval/benchmark_scale.py`; sandbox run: 1,000 synthetic contracts / 11.4k chunks → index 1.6 s, query p50 23 ms on 2 CPUs).
Say plainly that exact search is O(chunks) and that FAISS/HNSW would be the next step; FAISS was not implemented.

## Architecture
`Upload → Parse (PDF/DOCX/TXT, OCR) → Section-aware chunking → BM25 + dense index`
`Question → follow-up rewrite → legal query expansion → BM25 ∥ dense → RRF → rerank → MMR → abstain? → answer → verify → confidence`
`Document → clause engine (signals) → perspective adjust → risk score · facts · dates · obligations · PII · QA · playbook · suggestions`

## Key formulas
* **BM25**: `Σ idf(t)·f·(k1+1) / (f + k1(1 − b + b·|d|/avgdl))`, k1 = 1.5, b = 0.75
* **RRF**: `score(d) = Σ_r 1/(k + rank_r(d))`, k = 60
* **Rerank**: `0.40·fused + 0.28·coverage + 0.14·phrase + 0.08·section + 0.10·doc-name`
* **MMR**: `0.75·relevance − 0.25·max-similarity-to-selected`
* **Risk score**: `pts = 14·high + 6·medium + Σ missing(10/5/2)`, `score = 100·(1 − e^(−pts/55))`
* **OBI**: see C2 · **Flesch**: `206.835 − 1.015·ASL − 84.6·ASW`

## Evaluation plan (do this properly — it is what examiners reward)
1. **Data**: CUAD (510 contracts, 41 clause types) or SEC EDGAR exhibits; record versions and licences. Split dev/test (e.g. 70/30). Never tune on test.
2. **Retrieval**: write ≥ 100 questions with gold passages; run the five configurations; report Recall@1/3/5, MRR, latency; add a paired bootstrap or sign test for significance.
3. **Chunking ablation**: compare section-aware vs fixed 220-word windows (the original v1 baseline).
4. **Answer quality**: 50 questions, two annotators, score *correct / partially / wrong* and *citation supports claim?*; report Cohen's κ.
5. **Clause detection**: precision/recall/F1 per clause type, rules vs ML vs union. Use `ml/train_clause_classifier.py --data your.json`.
6. **Perspective & OBI**: see the table above.
7. **Error analysis**: negation ("shall not be liable"), exceptions, cross-references, defined terms, OCR noise, DOCX without pages.
8. **User study**: use the *User study* page: ≥ 8 participants, within-subject, counterbalanced order and task↔condition (see `eval/study_tasks.json`). Report mean difference, 95 % CI and effect size dz, not only p. The page runs paired t and Wilcoxon.
9. **CUAD**: `ml/cuad_convert.py` then `ml/train_clause_classifier.py --train … --test …` (contract-level split), then `ml/finetune_legalbert.py`. Report macro-F1 and per-class F1 for rules, TF-IDF and LegalBERT on the same test contracts.
10. **Cross-encoder and NLI**: set `LEGALRAG_RERANKER` / `LEGALRAG_NLI` and re-run the Eval Lab; compare with and without on your real question set.
11. **LLMs**: `eval/compare_llms.py` for local vs hosted models; add human grading, since the script's `gold_recall` is only a proxy.

## What the bundled results do and don't show
`eval/questions.json` (20 questions, 4 fictional contracts) and `ml/seed_clauses.json` (116 sentences, partly written by the developer who also wrote the rules)
validate the harness and show relative behaviour. In v4 the CUAD converter, fine-tuning script, cross-encoder, NLI check, LLM comparison and study analysis were
exercised only with tiny fixtures, fake models or mock servers: **the code paths work, but no real-data result exists yet. Do not quote any number for them until you run them.**
Earlier: reranking raised MRR from 0.64 (hybrid) to 0.79–0.81, and rules were more precise while the classifier
generalised across wording. **They are not benchmarks. Re-run on real data and report those numbers.**

## Limitations (say them before the examiner does)
Pattern rules miss context and negation · extractive mode quotes rather than reasons · DOCX/TXT page numbers are estimates · English only ·
the perspective model is a heuristic over subject + verb · OBI measures structure, not commercial fairness · accounts are prototype-grade (no encryption at rest, no reset flow) · India flags are heuristics and the case list is short and unverified · not legal advice.

## Ethics and data
Use public or licensed contracts only; do not upload client data to third-party LLM providers; the privacy scanner reduces but does not remove risk;
the system supports, and does not replace, a lawyer.

## Future work
Real-data runs of the v4 models · ANN index (FAISS/HNSW) · party-specific obligation extraction · fuller Hindi/Indic support and Hindi contracts ·
live case-law retrieval from a licensed database · full contract generation (not just counter-proposals) · encryption at rest and SSO.

## Likely viva questions (with the short answer)
* **Why hybrid retrieval?** BM25 nails exact legal terms/numbers; dense handles paraphrase; RRF fuses without score calibration.
* **Why not just ChatGPT?** No guarantee of grounding; here every claim carries a citation, is checked against the source, and the system abstains.
* **How do you prevent hallucination?** Numbered-source prompt, abstention threshold, per-claim support check, confidence score, extractive fallback.
* **Why rules AND ML?** Rules are precise and explainable; ML generalises wording but needs data. We measure both and show they are complementary.
* **How does perspective-aware risk work?** Subject role → side; verb class → burden/benefit; severity shifts one level for the user's side.
* **What if the contract is scanned?** Tesseract OCR per page when no text layer exists; quality depends on scan quality.
* **How would you scale it?** Embeddings are already cached in SQLite; next is an ANN index (FAISS/pgvector) and async ingestion workers. Per-user isolation exists; tenant-level encryption does not.
* **What is the weakest part?** The bundled evaluation data is small; extractive answers can't reason across clauses — both are listed as limitations.

## 5-minute demo script
1. Load samples → ask "Can the provider terminate without notice?" → click a citation → show highlighted source.
2. Ask an unrelated question → show **abstention**. Open "How this answer was produced".
3. Review `Master_Services_Agreement_v2_Draft` → switch *View as* client ↔ provider → watch the score change.
4. Show **Balance Index**, **Playbook** failures, a **replacement clause with redline**.
5. Dates tab → **non-renewal deadline** → download `.ics`.
6. Drafting QA → vague terms and readability. 7. Compare v1 vs v2 → redline + verdict. 8. Portfolio heatmap. 9. Eval Lab → ablation charts.
10. Review → **India law** tab (flags + case pointers) → **Graph** → **Negotiate** (email draft). 11. Ask in Hindi: "देयता की सीमा क्या है".
12. Run with `LEGALRAG_AUTH=1`: two users, show isolation and the audit log. 13. User study page: show the paired analysis on pilot data.
