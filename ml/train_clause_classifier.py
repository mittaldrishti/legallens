"""Train/evaluate the clause classifier and compare it with the rule engine.

  python ml/train_clause_classifier.py                       # bundled seed set, 5-fold CV (small, synthetic)
  python ml/train_clause_classifier.py --data labels.json    # your own labels, 5-fold CV
  python ml/train_clause_classifier.py --train ml/cuad/train.json --test ml/cuad/test.json   # contract-level hold-out
  add --save to write the model used by the app (ml/clause_model.joblib is NOT used; the app retrains from the seed file,
  or uses a fine-tuned transformer via LEGALRAG_CLAUSE_MODEL).
Data format: {"Termination": ["sentence", ...], "Indemnification": [...], "Other": [...]}"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from legalrag import mlclause

ap = argparse.ArgumentParser()
ap.add_argument("--data", default=None)
ap.add_argument("--train", default=None)
ap.add_argument("--test", default=None)
ap.add_argument("--folds", type=int, default=5)
ap.add_argument("--json", action="store_true", help="print results as JSON")
a = ap.parse_args()

if a.train and a.test:
    ml = mlclause.holdout(a.train, a.test)
    ru = mlclause.rules_on_seed(a.test)
    title = f"hold-out: train {ml['train']} / test {ml['test']} sentences (split by contract)"
    acc_ml = ml["accuracy"]
else:
    ml = mlclause.cross_validate(a.data, a.folds)
    ru = mlclause.rules_on_seed(a.data)
    title = f"{ml['n']} labelled sentences, {a.folds}-fold CV"
    acc_ml = ml["accuracy"]
if a.json:
    print(json.dumps({"ml": ml, "rules": ru}, indent=1)); sys.exit()
print(title + "\n")
print(f"{'class':28s} {'ML F1':>7s} {'Rules F1':>9s} {'support':>8s}")
rmap = {r["label"]: r for r in ru["per_class"]}
for m in ml["per_class"]:
    r = rmap.get(m["label"], {"f1": float("nan")})
    print(f"{m['label']:28s} {m['f1']:7.2f} {r['f1']:9.2f} {m['support']:8d}")
print(f"\nMacro P/R/F1   ML: {ml['macro']}\n               Rules: {ru['macro']}")
print(f"Accuracy  ML {acc_ml}   Rules {ru['accuracy']}")
print("Note: rules are only defined for the 14 LegalLens classes; classes outside that set score 0 for rules.")
