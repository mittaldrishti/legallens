import re
from datetime import datetime
from legalrag import mlclause, playbook as pb, keydates, qa_check
from legalrag.perspective import infer_favours, adjust, rescore_review
from legalrag.balance import balance
from legalrag.suggest import suggestion_for
from legalrag.insights import parse_date


def test_perspective_inference():
    assert infer_favours("Provider shall not be liable for any damages whatsoever.")["side"] == "provider"
    assert infer_favours("Client shall indemnify and hold harmless Provider against all losses.")["side"] == "provider"
    assert infer_favours("Provider may terminate at its sole discretion. Client may terminate only for material breach.")["side"] == "provider"
    assert infer_favours("Each Party shall indemnify the other.")["side"] == "mutual"


def test_adjust_severity_by_side():
    assert adjust("high", "provider", "provider") == ("medium", "for_you")
    assert adjust("medium", "provider", "client") == ("high", "against_you")
    assert adjust("high", "mutual", "client")[0] == "high"
    assert adjust("high", "provider", "neutral")[0] == "high"


def test_provider_view_scores_lower_than_client_view_on_provider_friendly_draft(ws, ids):
    base = ws._base(ids["Master_Services_Agreement_v2_Draft.docx"])["review"]
    client = rescore_review(base, "client")["risk_score"]
    provider = rescore_review(base, "provider")["risk_score"]
    assert client >= base["risk_score"] > provider


def test_balance_index(ws, ids):
    v2 = ws._base(ids["Master_Services_Agreement_v2_Draft.docx"])["balance"]
    nda = ws._base(ids["Mutual_NDA_Northwind_Bluepeak.docx"])["balance"]
    assert v2["index"] is not None and v2["index"] < 60 and v2["favours"] == "provider"
    assert nda["index"] is None and "Mutual" in nda["label"]


def test_playbook_passes_balanced_and_fails_one_sided(ws, ids):
    good = ws.analysis(ids["Master_Services_Agreement_v1.pdf"])["playbook"]["summary"]
    bad = ws.analysis(ids["Master_Services_Agreement_v2_Draft.docx"])["playbook"]["summary"]
    assert good["compliance"] >= 90 and bad["compliance"] <= 30


def test_custom_playbook_rule(ws, ids):
    rules = [{"name": "No non-compete", "type": "forbid_regex", "pattern": "competing business"}]
    a = ws.analysis(ids["Employment_Agreement_Meera_Nair.pdf"], "neutral", rules)
    assert a["playbook"]["results"][0]["status"] == "fail" and a["playbook"]["results"][0]["chunk_id"]


def test_keydates_calculation(ws, ids):
    ev = {e["title"]: e["date"] for e in ws._base(ids["Master_Services_Agreement_v1.pdf"])["keydates"]["events"]}
    assert ev["Effective date"] == "2025-01-15" and ev["Initial term ends"] == "2026-01-15"
    assert ev["Last day to give non-renewal notice"] == "2025-12-16"   # 30 days before term end
    ev2 = {e["title"]: e["date"] for e in ws._base(ids["Master_Services_Agreement_v2_Draft.docx"])["keydates"]["events"]}
    assert ev2["Initial term ends"] == "2028-06-01" and ev2["Last day to give non-renewal notice"] == "2028-03-03"


def test_ics_export(ws, ids):
    ev = ws._base(ids["Master_Services_Agreement_v1.pdf"])["keydates"]["events"]
    ics = keydates.to_ics("x.pdf", ev)
    assert ics.startswith("BEGIN:VCALENDAR") and ics.count("BEGIN:VEVENT") == len(ev) and "TRIGGER:-P14D" in ics


def test_add_months_end_of_month():
    assert keydates.add_months(datetime(2025, 1, 31), 1).strftime("%Y-%m-%d") == "2025-02-28"
    assert parse_date("10 April 2025").year == 2025


def test_qa_checker_catches_planted_errors():
    chunks = [
        {"chunk_id": "d:0", "doc_id": "d", "document": "d", "page": 1, "section": "1. Fees", "text": "The Client shall pay within thirty (20) days. See Section 14 for details. The Provider shall act reasonably and promptly.", "idx": 0},
        {"chunk_id": "d:1", "doc_id": "d", "document": "d", "page": 1, "section": "2. Term", "text": "The term is one year. Subject to Section 1.", "idx": 1},
    ]
    r = qa_check.check(chunks, [])
    kinds = {i["kind"] for i in r["issues"]}
    assert "Number mismatch" in kinds and "Broken cross-reference" in kinds
    assert {"reasonable", "promptly"} <= {v["term"] for v in r["vague"]}


def test_qa_no_false_positive_on_compound_numbers():
    c = [{"chunk_id": "d:0", "doc_id": "d", "document": "d", "page": 1, "section": "1. A", "text": "Notify within forty-eight (48) hours and seventy-two (72) hours.", "idx": 0}]
    assert not qa_check.check(c, [])["issues"]


def test_suggestion_has_redline():
    s = suggestion_for("Limitation of Liability", "Provider shall not be liable for any damages.")
    assert "<ins>" in s["redline"] and "shall not exceed" in s["text"]
    assert suggestion_for("Nonexistent", "x") is None


def test_ml_classifier_trains_and_predicts():
    assert mlclause.predict("Either party may terminate this agreement on thirty days written notice.")["label"] == "Termination"
    cv = mlclause.cross_validate(folds=4)
    assert cv["n"] > 100 and cv["accuracy"] > 0.4        # far above the 1/14 chance level
    rules = mlclause.rules_on_seed()
    assert 0 < rules["macro"]["f1"] <= 1


def test_portfolio_and_clause_search(ws, ids):
    p = ws.portfolio(list(ids.values()))
    assert len(p["docs"]) == 4 and any(m["label"] == "Playbook compliance" for m in p["matrix"]) and p["heatmap"]
    hits = ws.clause_search("Termination", list(ids.values()))
    assert hits and hits[0]["severity"] == "high"
