from legalrag import india, graph, draft, hindi
from legalrag.text import tokens


def mk(texts):
    return [{"chunk_id": f"x:{i}", "doc_id": "x", "document": "t", "page": 1, "section": f"{i}. S", "text": t} for i, t in enumerate(texts)]


def ids(chunks, dt="General Contract", facts=()):
    return {f["id"]: f for f in india.check(chunks, dt, list(facts))["flags"]}


def test_s27_post_termination_noncompete_is_high():
    f = ids(mk(["The Employee shall not compete with the Company for a period of two years after termination of employment."]))
    assert f["s27"]["severity"] == "high" and f["s27"]["cases"]


def test_s27_during_term_only_is_low():
    f = ids(mk(["During the term of this Agreement the Consultant shall not compete with the Company."]))
    assert "s27" not in f and f["s27_in"]["severity"] == "low"


def test_s74_penalty():
    assert "s74" in ids(mk(["The Contractor shall pay liquidated damages of Rs. 50,000 per day of delay."]))


def test_arbitrator_unilateral():
    f = ids(mk(["Disputes shall go to a sole arbitrator to be appointed by the Company."]))
    assert f["arb125"]["severity"] == "high"


def test_lease_over_one_year_needs_registration():
    f = ids(mk(["This lease of the premises between the Landlord and the Tenant is for a term of 3 years at monthly rent of Rs. 40,000."]), "Lease Agreement")
    assert "reg17" in f


def test_short_licence_not_flagged_for_registration():
    f = ids(mk(["Leave and licence of the premises by the Landlord to the Tenant for a term of 11 months."]), "Lease Agreement")
    assert "reg17" not in f


def test_stamp_hint_and_none_when_mentioned():
    assert "stamp" in ids(mk(["Payment is due in 30 days."]))
    assert "stamp" not in ids(mk(["This agreement is executed on stamp paper of Rs. 500."]))


def test_dpdp_flag_when_personal_data():
    assert "dpdp" in ids(mk(["The Vendor will process personal data of customers."]))


def test_hindi_tokens_and_bridge():
    assert hindi.is_hindi("भुगतान की अवधि क्या है") and not hindi.is_hindi("payment term")
    assert "payment" in hindi.to_english_terms("भुगतान की अवधि")
    assert "भुगतान" in tokens("भुगतान की अवधि")


def test_graph_and_draft_on_analysis(ws):
    ws = ws
    did = next(d for d in ws.docs if "v2_Draft" in ws.docs[d]["name"])
    a = ws.analysis(did)
    g = graph.build(a, ws.docs[did]["chunks"])
    assert any(n["kind"] == "party" for n in g["nodes"]) and "<svg" in graph.to_svg(g)
    dr = draft.build(a)
    assert dr["count"] > 0 and "Dear" in dr["email"]


def test_legal_check_flags_assignment_but_not_contracts(ws):
    from legalrag import legalcheck
    assert all(d["legal"]["level"] == "ok" for d in ws.list())
    essay = "Assignment 3: Photosynthesis. Chlorophyll absorbs light in the chloroplast. Results are shown in Table 1. In conclusion, light affects growth. " * 8
    assert legalcheck.check(essay)["level"] == "not"
    from legalrag.workspace import Workspace
    w = Workspace(persist=False)
    w.docs.clear()
    d = w.add(essay.encode(), "assignment.txt")
    assert d["legal"]["level"] == "not" and "legal document" in d["legal"]["note"]


def test_missing_pdf_engines_gives_install_hint(monkeypatch):
    from legalrag import ingestion
    def boom(data):
        raise ModuleNotFoundError("No module named 'pypdf'")
    monkeypatch.setattr(ingestion, "_pdf_pages_fitz", boom)
    monkeypatch.setattr(ingestion, "_pdf_pages_pdfplumber", boom)
    monkeypatch.setattr(ingestion, "_pdf_pages_pypdf", boom)
    import pytest
    with pytest.raises(ValueError, match="pip install"):
        ingestion.parse_pdf(b"%PDF-1.4")
