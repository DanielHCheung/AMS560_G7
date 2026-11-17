#!/usr/bin/env python3
"""Prepare Gemini Flash pseudo-labels for classifier development without gold-set leakage.

The 600 human-annotation citation IDs are reserved completely for later gold
validation. Every ancestry context belonging to one of those citation IDs is
removed from the pseudo-labeled training pool, not only the one sentence shown
in the human worksheet.

Expected input is the row-level Gemini annotation export (8,210 rows). The
script accepts several common label/confidence column names so it can consume
the existing project export without requiring a manual rename.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from common import LABELS, canonicalize_label

LABEL_CANDIDATES = [
    "label",
    "classified_intent",
    "predicted_label",
    "intent",
    "gemini_label",
]
CONFIDENCE_CANDIDATES = [
    "confidence",
    "prediction_confidence",
    "gemini_confidence",
    "score",
]


def first_present(columns: list[str], candidates: list[str]) -> str | None:
    for name in candidates:
        if name in columns:
            return name
    return None


def main() -> None:
    here = Path(__file__).resolve().parent
    repo = here.parent

    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--gemini-labels",
        type=Path,
        default=repo / "ancestry_edges_annotated.csv",
        help="Row-level Gemini Flash annotation export for ancestry contexts.",
    )
    ap.add_argument(
        "--human-reserve",
        type=Path,
        default=repo / "annotation" / "annotation_set_600.csv",
        help="600-item human annotation worksheet; citation IDs here are fully reserved.",
    )
    ap.add_argument(
        "--ancestry",
        type=Path,
        default=repo / "annotation" / "ancestry_edges.csv",
        help="Canonical ancestry contexts used to verify coverage and counts.",
    )
    ap.add_argument("--output-dir", type=Path, default=here / "data")
    ap.add_argument("--validation-size", type=float, default=0.15)
    ap.add_argument("--seed", type=int, default=560)
    args = ap.parse_args()

    if not args.gemini_labels.exists():
        raise FileNotFoundError(
            f"Gemini annotation file not found: {args.gemini_labels}\n"
            "The repository README refers to ancestry_edges_annotated.csv, but that file is not "
            "present in the supplied ZIP. Add/export the completed Gemini Flash row-level labels "
            "and rerun this command (or pass --gemini-labels PATH)."
        )

    gem = pd.read_csv(args.gemini_labels)
    human = pd.read_csv(args.human_reserve)
    ancestry = pd.read_csv(args.ancestry)

    required = {"citation_id", "context_sentence"}
    missing = required - set(gem.columns)
    if missing:
        raise ValueError(f"Gemini file is missing columns: {sorted(missing)}")
    if "citation_id" not in human.columns:
        raise ValueError("Human reserve file must contain citation_id")

    label_col = first_present(gem.columns.tolist(), LABEL_CANDIDATES)
    if label_col is None:
        raise ValueError(
            "Could not find a Gemini label column. Expected one of: " + ", ".join(LABEL_CANDIDATES)
        )
    confidence_col = first_present(gem.columns.tolist(), CONFIDENCE_CANDIDATES)

    gem = gem.copy()
    gem["label"] = gem[label_col].map(canonicalize_label)
    before = len(gem)
    unusable_labels = int(gem["label"].isna().sum())
    gem = gem[gem["label"].notna()].reset_index(drop=True)

    # Normalize citation IDs as strings solely for robust matching across CSV dtypes.
    gem["_citation_key"] = gem["citation_id"].astype(str)
    human_keys = set(human["citation_id"].dropna().astype(str))
    ancestry_keys = ancestry["citation_id"].astype(str)

    reserve_mask = gem["_citation_key"].isin(human_keys)
    reserved = gem.loc[reserve_mask].copy()
    development = gem.loc[~reserve_mask].copy()

    # Group-aware split prevents contexts from the same citation relationship appearing
    # in both train and validation sets.
    splitter = GroupShuffleSplit(
        n_splits=1,
        test_size=args.validation_size,
        random_state=args.seed,
    )
    train_idx, val_idx = next(
        splitter.split(development, groups=development["_citation_key"])
    )
    train = development.iloc[train_idx].copy()
    val = development.iloc[val_idx].copy()

    for frame in (train, val, reserved, development):
        frame.drop(columns=["_citation_key"], inplace=True, errors="ignore")
        if confidence_col and confidence_col != "pseudo_label_confidence":
            frame.rename(columns={confidence_col: "pseudo_label_confidence"}, inplace=True)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    train_path = args.output_dir / "gemini_train.csv"
    val_path = args.output_dir / "gemini_validation.csv"
    dev_path = args.output_dir / "gemini_development_all.csv"
    reserved_path = args.output_dir / "gemini_reserved_human_ids.csv"
    manifest_path = args.output_dir / "gemini_split_manifest.json"

    train.to_csv(train_path, index=False)
    val.to_csv(val_path, index=False)
    development.to_csv(dev_path, index=False)
    reserved.to_csv(reserved_path, index=False)

    ancestry_reserved_rows = int(ancestry_keys.isin(human_keys).sum())
    manifest = {
        "source_file": str(args.gemini_labels),
        "source_rows": int(before),
        "usable_pseudolabeled_rows": int(len(gem)),
        "rows_with_unusable_or_missing_labels": unusable_labels,
        "human_reserved_citation_ids": int(len(human_keys)),
        "canonical_ancestry_rows_on_reserved_ids": ancestry_reserved_rows,
        "gemini_rows_removed_for_human_reserve": int(len(reserved)),
        "development_rows_after_reserve": int(len(development)),
        "development_unique_citation_ids": int(development["citation_id"].nunique()),
        "train_rows": int(len(train)),
        "train_unique_citation_ids": int(train["citation_id"].nunique()),
        "validation_rows": int(len(val)),
        "validation_unique_citation_ids": int(val["citation_id"].nunique()),
        "validation_fraction_requested": args.validation_size,
        "seed": args.seed,
        "label_counts_development": {
            label: int((development["label"] == label).sum()) for label in LABELS
        },
        "leakage_check": {
            "reserved_ids_in_train": int(
                train["citation_id"].astype(str).isin(human_keys).sum()
            ),
            "reserved_ids_in_validation": int(
                val["citation_id"].astype(str).isin(human_keys).sum()
            ),
            "citation_ids_shared_between_train_and_validation": int(
                len(set(train["citation_id"].astype(str)) & set(val["citation_id"].astype(str)))
            ),
        },
    }
    with manifest_path.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"Gemini source rows: {before:,}")
    print(f"Usable pseudo-labeled rows: {len(gem):,}")
    print(f"Human-reserved citation IDs: {len(human_keys):,}")
    print(f"Canonical ancestry contexts on those IDs: {ancestry_reserved_rows:,}")
    print(f"Gemini rows removed by reserve: {len(reserved):,}")
    print(f"Development rows remaining: {len(development):,}")
    print(f"Train rows: {len(train):,}; validation rows: {len(val):,}")
    print("Development label counts:")
    print(development["label"].value_counts().reindex(LABELS, fill_value=0).to_string())
    print(f"\nWrote: {train_path}")
    print(f"Wrote: {val_path}")
    print(f"Wrote: {reserved_path}")
    print(f"Wrote: {manifest_path}")


if __name__ == "__main__":
    main()
