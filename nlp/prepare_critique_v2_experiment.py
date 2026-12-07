#!/usr/bin/env python3
"""Prepare a leakage-checked, reproducible NLP experiment.

Use FIRST-pass, user-approved AI-assisted annotations (not second-pass corrections).
The original 390/60/150 gold split is left unchanged. The new 400 examples
are split approximately 60/15/25 (train/validation/new test), stratified by
label and grouped by normalized context sentence to avoid repeated-text leakage.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

LABELS = ["Reliance", "Mention", "Critique", "Unclear / Insufficient Context"]
ALIASES = {"Unclear": "Unclear / Insufficient Context", "Unclear/Insufficient Context": "Unclear / Insufficient Context"}


def label_counts(frame):
    return {lab: int((frame["label"] == lab).sum()) for lab in LABELS}


def canon_label(x):
    s = str(x).strip()
    return ALIASES.get(s, s)


def context_key(x):
    return re.sub(r"\s+", " ", str(x).strip()).casefold()


def fold_selection(df, splits, wanted_fraction):
    targets = df["label"].value_counts(normalize=True)
    best = None
    for _, test_i in splits:
        picked = df.iloc[test_i]
        frac_pen = abs(len(picked) / len(df) - wanted_fraction) * 6
        class_pen = sum(abs((picked["label"] == k).sum() / len(df) - targets.get(k, 0) * wanted_fraction) for k in LABELS)
        score = frac_pen + class_pen
        if best is None or score < best[0]:
            best = (score, test_i)
    return best[1]


def check_pairs(a, b, a_name, b_name):
    for field in ["citation_id", "candidate_id", "annotation_id"]:
        if field in a.columns and field in b.columns:
            aa = set(a[field].dropna().astype(str))
            bb = set(b[field].dropna().astype(str))
            shared = aa & bb
            if shared:
                raise ValueError(f"{a_name} vs {b_name}: {len(shared)} shared {field} values")
    overlap_context = set(a["context_sentence"].dropna().map(context_key)) & set(b["context_sentence"].dropna().map(context_key))
    if overlap_context:
        raise ValueError(f"{a_name} vs {b_name}: {len(overlap_context)} repeated context sentences across splits")
    if {"source_doi", "cited_doi"}.issubset(a.columns) and {"source_doi", "cited_doi"}.issubset(b.columns):
        def pairs(df):
            v = df.dropna(subset=["source_doi", "cited_doi"])
            v = v[(v.source_doi.astype(str).str.strip() != "") & (v.cited_doi.astype(str).str.strip() != "")]
            return set(zip(v.source_doi.astype(str).str.casefold(), v.cited_doi.astype(str).str.casefold()))
        shared_pairs = pairs(a) & pairs(b)
        if shared_pairs:
            raise ValueError(f"{a_name} vs {b_name}: {len(shared_pairs)} duplicate citation pairs")


def read_gold(path):
    if not path.exists():
        raise FileNotFoundError(f"Missing gold split: {path}. Run prepare_matt_training_data.py and prepare_gold_training_data.py.")
    df = pd.read_csv(path)
    required = {"label", "citation_id", "context_sentence", "cited_title", "source_doi", "cited_doi"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{path.name} missing columns {sorted(missing)}")
    df["label"] = df["label"].map(canon_label)
    return df


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=here / "data" / "critique_v2" / "critique_candidates_AI_annotated_v2_1.csv")
    parser.add_argument("--out-dir", type=Path, default=here / "data" / "critique_v2" / "experiment")
    parser.add_argument("--seed", type=int, default=560)
    args = parser.parse_args()

    incoming = pd.read_csv(args.input)
    needed = {"candidate_id", "citation_id", "source_doi", "cited_doi", "cited_title", "context_sentence", "label"}
    if needed - set(incoming):
        raise ValueError(f"Missing columns: {sorted(needed - set(incoming))}")
    if len(incoming) != 400:
        raise ValueError(f"Expected the 400-row FIRST PASS file, got {len(incoming)}")
    if incoming.candidate_id.duplicated().any() or incoming.citation_id.duplicated().any():
        raise ValueError("Duplicate candidate ID or citation ID")
    incoming["label"] = incoming["label"].map(canon_label)
    if incoming["label"].isna().any() or set(incoming["label"]) - set(LABELS):
        raise ValueError(f"Unexpected labels {set(incoming.label)-set(LABELS)}")
    expected = {"Reliance": 207, "Mention": 83, "Critique": 34, "Unclear / Insufficient Context": 76}
    if label_counts(incoming) != expected:
        raise ValueError("Not the agreed FIRST-PASS annotation distribution. Check that you did not use the second-pass CSV.")
    if incoming[["context_sentence", "cited_title"]].isna().any().any():
        raise ValueError("Missing text input")
    incoming["annotation_id"] = incoming["candidate_id"]
    incoming["annotation_source"] = incoming.get("annotation_source", "AI-assisted, user-approved first pass")
    incoming["source_dataset"] = "new_400_AI_assisted_user_approved"
    incoming["_group"] = incoming.context_sentence.map(context_key)

    old_train = read_gold(here / "data" / "gold_train.csv")
    old_val = read_gold(here / "data" / "gold_validation.csv")
    old_hold = read_gold(here / "data" / "gold_holdout.csv")
    if (len(old_train), len(old_val), len(old_hold)) != (390, 60, 150):
        raise ValueError("Unexpected original 390/60/150 split sizes")

    # The original 600 rows must not leak into the new candidate set.
    for label, df in [("original train", old_train), ("original val", old_val), ("original holdout", old_hold)]:
        check_pairs(incoming, df, "new 400", label)
    for label, df in [("train", old_train), ("validation", old_val), ("holdout", old_hold)]:
        check_pairs(old_train if label != "train" else old_val, df if label != "train" else old_hold, "old split A", "old split B")

    sgkf = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=args.seed)
    test_pos = fold_selection(incoming, sgkf.split(incoming, incoming.label, groups=incoming._group), 0.25)
    new_test = incoming.iloc[test_pos].copy()
    development = incoming.drop(incoming.index[test_pos]).copy()
    sgkf2 = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=args.seed + 1)
    validation_pos = fold_selection(development, sgkf2.split(development, development.label, groups=development._group), 0.20)
    new_val = development.iloc[validation_pos].copy()
    new_train = development.drop(development.index[validation_pos]).copy()

    parts = {"new_train": new_train, "new_validation": new_val, "new_test": new_test}
    for aname, bname in [("new_train", "new_validation"), ("new_train", "new_test"), ("new_validation", "new_test")]:
        check_pairs(parts[aname], parts[bname], aname, bname)
    all_new_ids = pd.concat(parts.values()).candidate_id.tolist()
    if len(all_new_ids) != 400 or len(set(all_new_ids)) != 400:
        raise RuntimeError("New rows missing or duplicated across splits")

    for df in parts.values():
        df.drop(columns=["_group"], inplace=True)
    old_train["source_dataset"] = "original_gold_390_train"
    old_val["source_dataset"] = "original_gold_60_validation"
    expanded_train = pd.concat([old_train, new_train], ignore_index=True, sort=False)
    expanded_val = pd.concat([old_val, new_val], ignore_index=True, sort=False)
    check_pairs(expanded_train, expanded_val, "expanded train", "expanded validation")
    check_pairs(expanded_train, new_test, "expanded train", "new test")
    check_pairs(expanded_val, new_test, "expanded validation", "new test")
    check_pairs(old_hold, expanded_train, "original holdout", "expanded train")
    check_pairs(old_hold, expanded_val, "original holdout", "expanded validation")
    check_pairs(old_hold, new_test, "original holdout", "new test")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in {**parts, "expanded_train": expanded_train, "expanded_validation": expanded_val}.items():
        out_path = args.out_dir / (name + ".csv")
        df.to_csv(out_path, index=False)
        print(f"{name:20s} {len(df):4d} rows | {label_counts(df)}")
    manifest = {
        "input": str(args.input), "seed": args.seed,
        "annotation_basis": "First-pass AI-assisted labels reviewed/accepted by project member, NOT independently double-human adjudicated",
        "split_policy": "Approx. 60% new train, 15% new validation, 25% new test; stratified grouped CV keeps identical context sentences in one partition",
        "new_test_rule": "Use once, after model choice and development; do not inspect its labels or optimize on its performance",
        "original_holdout_rule": "Original 150-row gold_holdout.csv not used in training, development or primary comparison",
        "source_rows": len(incoming), "new_split_counts": {k: label_counts(v) for k,v in parts.items()},
        "missing_source_doi": int(incoming.source_doi.isna().sum()),
        "duplicate_contexts": int(incoming.context_sentence.map(context_key).duplicated().sum()),
    }
    with (args.out_dir / "split_manifest.json").open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print("\nOriginal 150-row holdout untouched. New test labels are frozen; do not use for model tuning.")
    print(f"Saved: {args.out_dir}")


if __name__ == "__main__":
    main()
