import json
import pytest
from legalrag import answering, neural, mlclause
from legalrag.text import tokens

CUAD_FIXTURE = {"data": [
    {"title": f"CONTRACT{i}", "paragraphs": [{"context": (
        "This Agreement is made between the parties for software services. "
        "Either party may terminate this Agreement for convenience upon thirty days written notice to the other party. "
        "This Agreement shall be governed by and construed in accordance with the laws of the State of New York. "
        "The Supplier shall provide the services in a professional and workmanlike manner at all times."),
        "qas": [
            {"id": f"CONTRACT{i}__Termination For Convenience", "answers": [{"text": "Either party may terminate this Agreement for convenience upon thirty days written notice to the other party.", "answer_start": 70}], "is_impossible": False},
            {"id": f"CONTRACT{i}__Governing Law", "answers": [{"text": "This Agreement shall be governed by and construed in accordance with the laws of the State of New York.", "answer_start": 180}], "is_impossible": False},
            {"id": f"CONTRACT{i}__Non-Compete", "answers": [], "is_impossible": True},
        ]}]} for i in range(30)]}


def test_cuad_converter_maps_labels_and_splits_by_contract():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("cuad_convert", pathlib.Path(__file__).resolve().parent.parent / "ml" / "cuad_convert.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    res, stats = m.convert(CUAD_FIXTURE)
    assert set(res["train"]) >= {"Termination", "Governing Law", "Other"}
    assert stats["contracts"]["train"] + stats["contracts"]["test"] == 30 and stats["contracts"]["test"] > 0
    # no contract's side changes: the same title always lands in the same split
    assert {m.side(f"CONTRACT{i}") for i in range(30)} == {"train", "test"}
    # annotated sentences must not leak into "Other"
    assert not any("terminate this Agreement for convenience" in s for s in res["train"]["Other"])
    native, _ = m.convert(CUAD_FIXTURE, labels="native")
    assert "Termination For Convenience" in native["train"]


def test_holdout_eval_runs(tmp_path):
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("cuad_convert", pathlib.Path(__file__).resolve().parent.parent / "ml" / "cuad_convert.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    res, _ = m.convert(CUAD_FIXTURE)
    for sp in ("train", "test"):
        (tmp_path / f"{sp}.json").write_text(json.dumps(res[sp]))
    r = mlclause.holdout(tmp_path / "train.json", tmp_path / "test.json")
    assert r["train"] > 0 and r["test"] > 0 and 0 <= r["macro"]["f1"] <= 1


class FakeCE:
    """Scores candidates in reverse order, so the cross-encoder stage must visibly change the ranking."""
    def predict(self, pairs):
        return [float(i) for i in range(len(pairs))]


def test_cross_encoder_stage_changes_ranking(ws):
    idx = ws.index()
    q = "how long does the agreement last"
    base = idx.search(q, top_k=3, cross=False)
    neural.set_cross_encoder(FakeCE())
    try:
        with_ce = idx.search(q, top_k=3, cross=True)
        assert any(s["name"] == "Cross-encoder" for s in with_ce["trace"]["steps"])
        assert with_ce["hits"][0]["chunk_id"] != base["hits"][0]["chunk_id"]
        assert not any(s["name"] == "Cross-encoder" for s in base["trace"]["steps"])
    finally:
        neural.reset()


class FakeNLI:
    """Entails only when the claim's numbers all appear in the premise."""
    def predict(self, pairs):
        import re
        out = []
        for prem, hyp in pairs:
            ok = set(re.findall(r"\d+", hyp)) <= set(re.findall(r"\d+", prem))
            out.append([0.0, 4.0, 0.0] if ok else [4.0, 0.0, 0.0])
        return out


def test_nli_catches_changed_number_that_lexical_check_misses():
    hits = [{"text": "Either party may terminate on thirty (30) days written notice to the other party."}]
    claim = "Either party may terminate on thirty (90) days written notice to the other party. [1]"
    assert answering.verify(claim, hits)["ratio"] == 1.0          # lexical overlap is fooled
    neural.set_nli(FakeNLI())
    try:
        g = answering.verify(claim, hits)
        assert g["method"] == "nli+citation" and g["ratio"] == 0.0 and g["weak_entailment"]
        good = answering.verify("Either party may terminate on thirty (30) days written notice to the other party. [1]", hits)
        assert good["ratio"] == 1.0
    finally:
        neural.reset()


def test_external_clause_model_is_used():
    neural.set_clause_model(lambda t: {"label": "Indemnification", "prob": 0.99})
    try:
        assert mlclause.predict("anything at all here")["label"] == "Indemnification"
        assert "fine-tuned" in mlclause.backend()
    finally:
        neural.reset()
    assert mlclause.predict("The Supplier shall indemnify the Client against all losses.")["label"]


def test_neural_status_reports_unconfigured():
    s = neural.status()
    assert s["reranker"] is False and s["nli"] is False
