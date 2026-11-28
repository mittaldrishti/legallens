import re
from legalrag import answering
from legalrag.chunking import make_chunks
from legalrag.clauses import analyse_chunk, durations
from legalrag.compare import redline
from legalrag.insights import extract_dates, scan_pii, luhn_ok


def test_chunking_is_section_aware_and_keeps_provenance():
    pages = [{"page": 1, "text": "SERVICES AGREEMENT\n1. Term\nThe term is one (1) year.\n2. Fees\nClient shall pay USD 5,000 monthly.\n"}]
    chunks = make_chunks(pages, "d1", "x.pdf")
    titles = [c["section"] for c in chunks]
    assert "1. Term" in titles and "2. Fees" in titles
    assert all(c["document"] == "x.pdf" and c["page"] == 1 and c["chunk_id"].startswith("d1:") for c in chunks)
    fee = next(c for c in chunks if c["section"] == "2. Fees")
    assert "USD 5,000" in fee["text"] and "one (1) year" not in fee["text"]


def test_long_section_is_split():
    pages = [{"page": 1, "text": "1. Big\n" + "\n".join("Sentence number %d is here and has some words in it for padding purposes." % i for i in range(80))}]
    chunks = make_chunks(pages, "d", "x", max_words=60)
    assert len(chunks) > 3 and all(len(c["text"].split()) <= 120 for c in chunks)


def test_durations_numbers_and_words():
    d = durations("thirty (30) days, 2 years and six months")
    assert [x["days"] for x in d] == [30, 730, 180]


def test_risky_termination_is_high_and_mutual_is_low():
    base = dict(document="d", doc_id="1", page=1, section="4. Termination", chunk_id="1:0")
    risky = analyse_chunk(dict(base, text="Provider may terminate this Agreement at its sole discretion without cause and without prior notice."))
    safe = analyse_chunk(dict(base, text="Either party may terminate for material breach if not cured within thirty (30) days of written notice."))
    assert any(f["clause"] == "Termination" and f["severity"] == "high" for f in risky)
    assert all(f["severity"] == "low" for f in safe if f["clause"] == "Termination")


def test_dates_and_pii():
    ch = {"text": "Effective as of January 5, 2025. Pay within thirty (30) days. Mail a@b.co, PAN ABCDE1234F, card 4111 1111 1111 1111, bad card 4111 1111 1111 1112.",
          "chunk_id": "1:0", "page": 1, "section": "s", "document": "d", "doc_id": "1"}
    d = extract_dates([ch])
    assert d["absolute"][0]["iso"] == "2025-01-05" and d["relative"][0]["days"] == 30
    kinds = {p["type"] for p in scan_pii([ch])}
    assert {"Email", "PAN (India)", "Card number"} <= kinds
    assert luhn_ok("4111 1111 1111 1111") and not luhn_ok("4111 1111 1111 1112")
    assert sum(1 for p in scan_pii([ch]) if p["type"] == "Card number") == 1


def test_redline_marks_changes_and_escapes_html():
    r = redline("pay within 30 days <b>", "pay within 10 days <b>")
    assert "<del>30</del>" in r and "<ins>10</ins>" in r and "&lt;b&gt;" in r


def test_sample_documents_are_classified(ws, ids):
    types = {d["name"]: d["type"] for d in ws.list()}
    assert types["Mutual_NDA_Northwind_Bluepeak.docx"] == "Non-Disclosure Agreement"
    assert types["Employment_Agreement_Meera_Nair.pdf"] == "Employment Agreement"


def test_risk_ordering_v2_is_riskier_than_v1(ws, ids):
    v1 = ws.analysis(ids["Master_Services_Agreement_v1.pdf"])["review"]["risk_score"]
    v2 = ws.analysis(ids["Master_Services_Agreement_v2_Draft.docx"])["review"]["risk_score"]
    assert v2 > v1 + 40


def test_retrieval_finds_gold_chunk(ws, ids):
    idx = ws.index()
    res = idx.search("How much notice is needed to end the NDA?", top_k=3)
    assert any("thirty (30) days" in h["text"] and h["document"].startswith("Mutual_NDA") for h in res["hits"])
    only = idx.search("governing law", top_k=3, doc_ids=[ids["Employment_Agreement_Meera_Nair.pdf"]])
    assert only["hits"] and all(h["document"].startswith("Employment") for h in only["hits"])


def test_answer_cites_and_verifies(ws):
    idx = ws.index()
    res = idx.search("What is the monthly fee?", top_k=4)
    a = answering.answer("What is the monthly fee?", res["hits"], res["trace"], use_llm=False)
    assert "USD 12,000" in a["answer"] and re.search(r"\[\d\]", a["answer"])
    assert a["groundedness"]["ratio"] == 1.0 and a["confidence"] > 0.5


def test_abstains_on_unrelated_question(ws):
    idx = ws.index()
    q = "What is the capital of France?"
    res = idx.search(q, top_k=4)
    a = answering.answer(q, res["hits"], res["trace"], use_llm=False)
    assert a["mode"] == "abstained"


def test_followup_rewrite():
    h = [{"role": "user", "content": "What is the notice period?"}]
    assert "notice period" in answering.rewrite_followup("and for the client?", h)
    assert answering.rewrite_followup("What law governs this agreement in detail please?", h).startswith("What law")


def test_compare_alignment(ws, ids):
    r = ws.compare(ids["Master_Services_Agreement_v1.pdf"], ids["Master_Services_Agreement_v2_Draft.docx"])
    assert r["counts"]["modified"] >= 8 and r["risk"]["b"] > r["risk"]["a"]
    assert any(c["clause"] == "Termination" and c["trend"] == "riskier" for c in r["clause_delta"])


def test_duplicate_upload_is_detected(ws):
    from pathlib import Path
    p = next(Path(__file__).resolve().parent.parent.joinpath("sample_docs").glob("*.docx"))
    assert ws.add(p.read_bytes(), p.name)["duplicate"] is True


def test_redaction_removes_pii(ws, ids):
    text = ws.redacted(ids["Mutual_NDA_Northwind_Bluepeak.docx"])
    assert "anita.rao@northwind.example" not in text and "[REDACTED EMAIL]" in text
