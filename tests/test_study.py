import pytest
from legalrag import study


def rows():
    out = []
    # 8 participants: tool is faster and slightly more accurate
    for i in range(8):
        out.append({"participant": f"P{i}", "condition": "tool", "task": "A", "seconds": 150 + 10 * i, "found": 5, "total": 5, "notes": ""})
        out.append({"participant": f"P{i}", "condition": "manual", "task": "B", "seconds": 420 + 15 * i + (i % 3) * 20, "found": 4 if i % 2 else 5, "total": 5, "notes": ""})
    return out


def test_paired_analysis_detects_faster_tool():
    a = study.analyse(rows())
    assert a["paired"] == 8
    t = next(m for m in a["metrics"] if m["metric"] == "Time to finish")
    assert t["mean_diff"] < -200 and t["p_ttest"] < 0.001 and t["cohens_dz"] < -1 and t["ci95_diff"][1] < 0
    acc = next(m for m in a["metrics"] if m["metric"].startswith("Accuracy"))
    assert acc["mean_diff"] > 0


def test_incomplete_participants_are_listed_and_small_n_warned():
    r = rows()[:4] + [{"participant": "Z", "condition": "tool", "task": "A", "seconds": 100, "found": 5, "total": 5, "notes": ""}]
    a = study.analyse(r)
    assert a["incomplete"] == ["Z"] and any("exploratory" in n for n in a["notes"])


def test_validation_rejects_bad_rows():
    for bad in ({"participant": "", "condition": "tool", "seconds": 5, "found": 1, "total": 5},
                {"participant": "a", "condition": "both", "seconds": 5, "found": 1, "total": 5},
                {"participant": "a", "condition": "tool", "seconds": 0, "found": 1, "total": 5},
                {"participant": "a", "condition": "tool", "seconds": 5, "found": 9, "total": 5}):
        with pytest.raises(ValueError):
            study.validate(bad)
    assert study.validate({"participant": " p1 ", "condition": "manual", "seconds": "61.5", "found": "3", "total": "5"})["participant"] == "p1"


def test_csv_has_accuracy_column():
    c = study.to_csv(rows()[:2]).splitlines()
    assert c[0].startswith("participant,condition") and c[1].split(",")[6] == "1.0"


def test_task_file_is_valid():
    t = study.tasks()["tasks"]
    assert len(t) == 2 and all(len(x["key"]) == 5 for x in t)
