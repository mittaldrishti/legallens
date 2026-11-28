# Project Plan and Evaluation (v4)

## Research objective
Investigate whether hybrid lexical-semantic retrieval with legal-aware reranking improves evidence retrieval for
legal-document question answering compared with single-signal retrieval, and whether evidence constraints
(abstention + citation verification) reduce unsupported claims.

## Hypotheses (to be tested, not assumed)
- H1: Hybrid retrieval improves Recall@5 / MRR over dense-only and BM25-only.
- H2: Reranking (term coverage, phrase, section-title, document-name signals) improves MRR on legal queries.
- H3: Abstention + groundedness verification reduce unsupported answer claims.
- H4: Section-aware chunking beats fixed word windows for clause questions (add a fixed-window baseline to test).
- H5: A cross-encoder rerank stage improves MRR over the heuristic reranker (set `LEGALRAG_RERANKER`; run Eval Lab).
- H6: NLI-checked citations flag more unfaithful claims than lexical overlap, especially number/date swaps (`LEGALRAG_NLI`; hand-labelled answers).
- H7: A LegalBERT clause tagger beats TF-IDF+LR and the rules on CUAD under a contract-level split.
- H8: Reviewers using the tool finish faster and find at least as many issues (User study page; paired tests).
- H9: Open-weight local models via Ollama come within a stated margin of hosted models on grounded accuracy (`eval/compare_llms.py`).

## Protocol
1. Collect public/licensed contracts (e.g. CUAD, SEC EDGAR exhibits, template NDAs). Record versions.
2. Write a labelled question set (`eval/questions.json` format: question, doc, gold phrase). Split dev/test.
3. `python eval/eval_retrieval.py` reports Recall@1/3/k and MRR for 5 configurations (ablation).
4. Manually score answers for citation support and unsupported claims (the UI shows an automatic groundedness proxy).
5. For clause detection, label clauses and report precision/recall/F1 per clause type (CUAD is a good source).
6. Error analysis: negation, exceptions, definitions, cross-references, scanned/OCR noise.

## Honest status of the bundled numbers
`eval/questions.json` has 20 synthetic questions over 4 fictional sample contracts. It validates the harness and
shows relative behaviour; it is **not** a benchmark. Replace with real data before reporting results.

## Milestones
M1 ingestion + chunking · M2 hybrid retrieval + citations · M3 clause/risk engine · M4 evaluation + error analysis · M5 UI, report, demo · M6 platform (accounts, DB, audit, Docker/CI) · M7 India layer, graph, negotiation pack · M8 real-data runs (CUAD, user study, LLM comparison)
