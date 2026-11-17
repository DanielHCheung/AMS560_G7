#!/usr/bin/env python3
"""Prepare reproducible train/validation/holdout splits from Matt's annotations.

The default source is annotation/annotation_set_600_MT.csv.  The 600 rows are
unique citation relationships, so splitting rows is equivalent to splitting by
citation_id in the current file.

The holdout split is intentionally kept out of model development.  After Mahin
finishes independent annotation and disagreements are adjudicated, final model
metrics should be computed only on the reserved holdout citation IDs (or on a
new external gold set), not on examples used for training/validation.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

from common import LABELS, load_labeled_csv


def counts(df: pd.DataFrame) -> dict[str, int]:
    vc = df["label"].value_counts()
    return {label: int(vc.get(label, 0)) for label in LABELS}


def main() -> None:
    here = Path(__file__).resolve().parent
    repo = here.parent

    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--annotations",
        type=Path,
        default=repo / "annotation" / "annotation_set_600_MT.csv",
        help="Matt's completed annotation CSV.",
    )
    ap.add_argument("--output-dir", type=Path, default=here / "data")
    ap.add_argument("--holdout-fraction", type=float, default=0.25)
    ap.add_argument(
        "--validation-fraction-total",
        type=float,
        default=0.10,
        help="Fraction of the full labeled set allocated to validation.",
    )
    ap.add_argument("--seed", type=int, default=560)
    args = ap.parse_args()

    df = load_labeled_csv(args.annotations)
    if "citation_id" not in df.columns:
        raise ValueError("Matt annotation file must contain citation_id")
    if df["citation_id"].duplicated().any():
        dupes = int(df["citation_id"].duplicated().sum())
        raise ValueError(
            f"Expected one row per citation_id in Matt annotations; found {dupes} duplicate rows."
        )

    if not 0 < args.holdout_fraction < 1:
        raise ValueError("--holdout-fraction must be between 0 and 1")
    if not 0 < args.validation_fraction_total < 1 - args.holdout_fraction:
        raise ValueError(
            "--validation-fraction-total must be > 0 and leave non-empty training data"
        )

    # First freeze an untouched holdout set.
    development, holdout = train_test_split(
        df,
        test_size=args.holdout_fraction,
        random_state=args.seed,
        stratify=df["label"],
    )

    # Allocate the requested fraction of the original 600 to validation.
    validation_fraction_of_development = args.validation_fraction_total / (1 - args.holdout_fraction)
    train, validation = train_test_split(
        development,
        test_size=validation_fraction_of_development,
        random_state=args.seed,
        stratify=development["label"],
    )

    # Defensive citation-level overlap checks.
    split_ids = {
        "train": set(train["citation_id"].astype(str)),
        "validation": set(validation["citation_id"].astype(str)),
        "holdout": set(holdout["citation_id"].astype(str)),
    }
    for a, b in (("train", "validation"), ("train", "holdout"), ("validation", "holdout")):
        overlap = split_ids[a] & split_ids[b]
        if overlap:
            raise RuntimeError(f"citation_id leakage between {a} and {b}: {len(overlap)}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    train_path = args.output_dir / "matt_train.csv"
    validation_path = args.output_dir / "matt_validation.csv"
    holdout_path = args.output_dir / "matt_holdout.csv"
    manifest_path = args.output_dir / "matt_split_manifest.json"

    train.sort_values("annotation_id").to_csv(train_path, index=False)
    validation.sort_values("annotation_id").to_csv(validation_path, index=False)
    holdout.sort_values("annotation_id").to_csv(holdout_path, index=False)

    manifest = {
        "source": str(args.annotations),
        "seed": args.seed,
        "split_policy": "stratified by Matt label; citation IDs are unique and disjoint across splits",
        "holdout_fraction": args.holdout_fraction,
        "validation_fraction_total": args.validation_fraction_total,
        "rows": {
            "all": int(len(df)),
            "train": int(len(train)),
            "validation": int(len(validation)),
            "holdout": int(len(holdout)),
        },
        "label_counts": {
            "all": counts(df),
            "train": counts(train),
            "validation": counts(validation),
            "holdout": counts(holdout),
        },
        "important": (
            "Do not use matt_holdout.csv for hyperparameter tuning. After independent human "
            "annotation/adjudication, final model evaluation should use only the reserved holdout "
            "citation IDs or a new external gold set."
        ),
    }
    with manifest_path.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"Source labeled rows: {len(df):,}")
    print(f"Train:      {len(train):,} -> {train_path}")
    print(f"Validation: {len(validation):,} -> {validation_path}")
    print(f"Holdout:    {len(holdout):,} -> {holdout_path}")
    print("\nLabel counts:")
    for name, part in (("train", train), ("validation", validation), ("holdout", holdout)):
        print(f"\n{name}")
        print(part["label"].value_counts().reindex(LABELS, fill_value=0).to_string())
    print(f"\nSaved manifest: {manifest_path}")
    print("IMPORTANT: keep matt_holdout.csv untouched during model development.")


if __name__ == "__main__":
    main()
