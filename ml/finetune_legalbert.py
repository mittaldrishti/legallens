"""Fine-tune a transformer (default: LegalBERT) as a clause tagger on {label: [sentences]} JSON files.

  pip install -r requirements-ml.txt
  python ml/cuad_convert.py --cuad CUADv1.json --out ml/cuad
  python ml/finetune_legalbert.py --train ml/cuad/train.json --test ml/cuad/test.json --out models/clause-legalbert
  export LEGALRAG_CLAUSE_MODEL=models/clause-legalbert     # the app then uses it as the clause classifier

Needs a GPU for CUAD-sized data (a few thousand sentences; minutes on a modern GPU, hours on CPU).
Uses the same contract-level split as the TF-IDF baseline so the two are directly comparable.
STATUS: written against the Hugging Face Trainer API; it has not been run in the project's sandbox (no GPU, no model download)."""
import argparse, json, sys
from pathlib import Path


def load(path):
    d = json.loads(Path(path).read_text())
    return [(t, l) for l, items in d.items() for t in items]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", required=True)
    ap.add_argument("--test", required=True)
    ap.add_argument("--out", default="models/clause-legalbert")
    ap.add_argument("--model", default="nlpaueb/legal-bert-base-uncased")
    ap.add_argument("--epochs", type=float, default=4)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--max-len", type=int, default=256)
    a = ap.parse_args()

    import numpy as np
    from datasets import Dataset
    from sklearn.metrics import accuracy_score, precision_recall_fscore_support
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, Trainer, TrainingArguments

    tr, te = load(a.train), load(a.test)
    labels = sorted({l for _, l in tr} | {l for _, l in te})
    l2i = {l: i for i, l in enumerate(labels)}
    tok = AutoTokenizer.from_pretrained(a.model)

    def enc(rows):
        ds = Dataset.from_dict({"text": [t for t, _ in rows], "label": [l2i[l] for _, l in rows]})
        return ds.map(lambda b: tok(b["text"], truncation=True, max_length=a.max_len), batched=True)

    dtr, dte = enc(tr), enc(te)
    model = AutoModelForSequenceClassification.from_pretrained(a.model, num_labels=len(labels), id2label=dict(enumerate(labels)), label2id=l2i)

    def metrics(p):
        pred = np.argmax(p.predictions, axis=1)
        pr, rc, f1, _ = precision_recall_fscore_support(p.label_ids, pred, average="macro", zero_division=0)
        return {"accuracy": accuracy_score(p.label_ids, pred), "macro_precision": pr, "macro_recall": rc, "macro_f1": f1}

    args = TrainingArguments(output_dir=a.out + "/checkpoints", num_train_epochs=a.epochs, per_device_train_batch_size=a.batch,
                             per_device_eval_batch_size=64, learning_rate=a.lr, eval_strategy="epoch", save_strategy="no",
                             logging_steps=50, report_to=[], seed=7)
    trainer = Trainer(model=model, args=args, train_dataset=dtr, eval_dataset=dte, tokenizer=tok, compute_metrics=metrics)
    trainer.train()
    res = trainer.evaluate()
    print(json.dumps(res, indent=1))
    trainer.save_model(a.out)
    tok.save_pretrained(a.out)
    Path(a.out, "eval_results.json").write_text(json.dumps(res, indent=1))
    print("saved to", a.out, "- set LEGALRAG_CLAUSE_MODEL to this folder to use it in the app")


if __name__ == "__main__":
    sys.exit(main())
