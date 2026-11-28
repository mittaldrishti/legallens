"""Convert CUAD v1 (SQuAD-style JSON, CUADv1.json) into the sentence-label files this project trains on.

  python ml/cuad_convert.py --cuad CUADv1.json --out ml/cuad            # our 13 clause classes + Other
  python ml/cuad_convert.py --cuad CUADv1.json --out ml/cuad --labels native   # keep CUAD's 41 category names

Writes <out>/train.json and <out>/test.json as {label: [sentence, ...]}.
The split is BY CONTRACT (hash of the title, ~80/20): sentences from one contract never appear in both files,
which is what avoids the inflated scores you get from a random sentence-level split.
'Other' sentences are sampled from contract text that overlaps no annotated span.
Download CUAD from https://www.atticusprojectai.org/cuad (CC BY 4.0). Not bundled: this repo ships no CUAD data."""
import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from legalrag.text import sentences

# CUAD category -> LegalLens class. Categories without a sensible target are skipped (not forced into a class).
MAP = {
    "Termination For Convenience": "Termination", "Post-Termination Services": "Termination",
    "Notice Period To Terminate Renewal": "Auto-Renewal", "Renewal Term": "Auto-Renewal",
    "Cap On Liability": "Limitation of Liability", "Uncapped Liability": "Limitation of Liability",
    "Liquidated Damages": "Limitation of Liability",
    "Governing Law": "Governing Law",
    "Non-Compete": "Non-Compete", "Competitive Restriction Exception": "Non-Compete", "No-Solicit Of Customers": "Non-Compete",
    "No-Solicit Of Employees": "Non-Compete", "Exclusivity": "Non-Compete",
    "Ip Ownership Assignment": "Intellectual Property", "Joint Ip Ownership": "Intellectual Property",
    "License Grant": "Intellectual Property", "Irrevocable Or Perpetual License": "Intellectual Property",
    "Source Code Escrow": "Intellectual Property", "Affiliate License-Licensor": "Intellectual Property",
    "Affiliate License-Licensee": "Intellectual Property", "Unlimited/All-You-Can-Eat-License": "Intellectual Property",
    "Warranty Duration": "Warranties & Disclaimers",
    "Minimum Commitment": "Payment Terms", "Revenue/Profit Sharing": "Payment Terms", "Price Restrictions": "Payment Terms",
    "Volume Restriction": "Payment Terms",
    "Covenant Not To Sue": "Dispute Resolution",
}
SKIP_NATIVE = {"Document Name", "Parties", "Agreement Date", "Effective Date", "Expiration Date"}


def norm(t):
    return re.sub(r"\s+", " ", t).strip().lower()


def side(title):
    return "test" if int(hashlib.sha1(title.encode()).hexdigest(), 16) % 5 == 0 else "train"


def convert(data, labels="ours", other_per_contract=6, seed=7):
    rng = random.Random(seed)
    out = {"train": {}, "test": {}}
    stats = {"contracts": {"train": 0, "test": 0}, "skipped_categories": {}}
    for art in data["data"]:
        title = art["title"]
        sp = side(title)
        stats["contracts"][sp] += 1
        pos_texts = []
        for para in art["paragraphs"]:
            for qa in para["qas"]:
                cat = qa["id"].split("__")[-1].replace("_", " ").strip()
                for a in qa.get("answers", []):
                    txt = re.sub(r"\s+", " ", a["text"]).strip()
                    if len(txt.split()) < 4:
                        continue
                    pos_texts.append(norm(txt))
                    if labels == "native":
                        lab = None if cat in SKIP_NATIVE else cat
                    else:
                        lab = MAP.get(cat)
                    if lab is None:
                        stats["skipped_categories"][cat] = stats["skipped_categories"].get(cat, 0) + 1
                        continue
                    out[sp].setdefault(lab, []).append(txt[:500])
        pool = []
        for para in art["paragraphs"]:
            for s in sentences(para["context"]):
                n = norm(s)
                if 8 <= len(s.split()) <= 80 and not any(n[:60] in p or p[:60] in n for p in pos_texts):
                    pool.append(s[:500])
        rng.shuffle(pool)
        out[sp].setdefault("Other", []).extend(pool[:other_per_contract])
    for sp in out:
        for lab in out[sp]:
            out[sp][lab] = list(dict.fromkeys(out[sp][lab]))
    return out, stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cuad", required=True)
    ap.add_argument("--out", default="ml/cuad")
    ap.add_argument("--labels", choices=["ours", "native"], default="ours")
    ap.add_argument("--other-per-contract", type=int, default=6)
    a = ap.parse_args()
    data = json.loads(Path(a.cuad).read_text())
    res, stats = convert(data, a.labels, a.other_per_contract)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    for sp in ("train", "test"):
        (Path(a.out) / f"{sp}.json").write_text(json.dumps(res[sp], indent=1))
        print(sp, {k: len(v) for k, v in sorted(res[sp].items())})
    print("contracts:", stats["contracts"])
    if stats["skipped_categories"]:
        print("CUAD categories not mapped (skipped):", ", ".join(sorted(stats["skipped_categories"])))
