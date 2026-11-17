#!/usr/bin/env python3
"""Compare two independent annotation files and export disagreements."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from sklearn.metrics import cohen_kappa_score, confusion_matrix

from common import LABELS, canonicalize_label


def read(path: Path, suffix: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    if "annotation_id" not in df or "label" not in df:
        raise ValueError(f"{path} must contain annotation_id and label")
    keep = [c for c in ["annotation_id", "citation_id", "context_sentence", "cited_title", "label", "confidence", "reason"] if c in df.columns]
    df = df[keep].copy()
    df["label"] = df["label"].map(canonicalize_label)
    return df.rename(columns={c: f"{c}_{suffix}" for c in df.columns if c not in {"annotation_id", "citation_id", "context_sentence", "cited_title"}})


def main() -> None:
    here = Path(__file__).resolve().parent
    repo = here.parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", type=Path, default=repo / "annotation" / "annotation_set_600_MT.csv")
    ap.add_argument("--b", type=Path, required=True, help="Second annotator CSV (your completed file).")
    ap.add_argument("--a-name", default="MT")
    ap.add_argument("--b-name", default="MR")
    ap.add_argument("--output", type=Path, default=here / "artifacts" / "annotation_disagreements.csv")
    args = ap.parse_args()

    a = read(args.a, args.a_name)
    b = read(args.b, args.b_name)
    keys = [c for c in ["annotation_id", "citation_id"] if c in a.columns and c in b.columns]
    merged = a.merge(b, on=keys, how="inner", suffixes=("_a", "_b"))

    la, lb = f"label_{args.a_name}", f"label_{args.b_name}"
    usable = merged[merged[la].notna() & merged[lb].notna()].copy()
    if usable.empty:
        raise ValueError("No rows have labels from both annotators")

    agreement = (usable[la] == usable[lb]).mean()
    kappa = cohen_kappa_score(usable[la], usable[lb], labels=LABELS)
    print(f"Rows compared: {len(usable)}")
    print(f"Exact agreement: {agreement:.3%}")
    print(f"Cohen's kappa: {kappa:.4f}")
    print("\nConfusion matrix:")
    print(pd.DataFrame(confusion_matrix(usable[la], usable[lb], labels=LABELS), index=LABELS, columns=LABELS))

    disagreements = usable[usable[la] != usable[lb]].copy()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    disagreements.to_csv(args.output, index=False)
    print(f"\nDisagreements: {len(disagreements)}")
    print(f"Saved: {args.output}")


if __name__ == "__main__":
    main()
