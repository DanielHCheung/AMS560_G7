#!/usr/bin/env python3
"""Run the saved TF-IDF baseline on all ancestry contexts and aggregate to DB edges.

This is intended as an end-to-end integration smoke test. Final graph labels
should come from the selected final classifier, not necessarily this baseline.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import pandas as pd

from common import model_text


def aggregate_edge(group: pd.DataFrame) -> pd.Series:
    critiques = group[group["predicted_label"] == "Critique"]
    if not critiques.empty:
        chosen = critiques.loc[critiques["prediction_confidence"].idxmax()]
        label = "Critique"
    else:
        valid = group[group["predicted_label"] != "Unclear / Insufficient Context"]
        if valid.empty:
            chosen = group.loc[group["prediction_confidence"].idxmax()]
            label = None
        else:
            chosen = valid.loc[valid["prediction_confidence"].idxmax()]
            label = chosen["predicted_label"]
    return pd.Series({
        "classified_intent": label,
        "prediction_confidence": float(chosen["prediction_confidence"]),
        "n_contexts": int(len(group)),
        "citation_ids": ";".join(str(x) for x in sorted(group["citation_id"].dropna().unique())),
    })


def main():
    here = Path(__file__).resolve().parent
    repo = here.parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, default=repo / "annotation" / "ancestry_edges.csv")
    ap.add_argument("--model", type=Path, default=here / "artifacts" / "tfidf_logreg_gemini.joblib")
    ap.add_argument("--row-output", type=Path, default=here / "artifacts" / "baseline_ancestry_context_predictions.csv")
    ap.add_argument("--edge-output", type=Path, default=here / "artifacts" / "baseline_ancestry_edge_predictions.csv")
    args = ap.parse_args()

    df = pd.read_csv(args.input)
    clf = joblib.load(args.model)
    text = model_text(df)
    pred = clf.predict(text)
    prob = clf.predict_proba(text)

    out = df.copy()
    out["predicted_label"] = pred
    out["prediction_confidence"] = prob.max(axis=1)
    args.row_output.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.row_output, index=False)

    edge = (
        out.groupby(["source_doi", "cited_doi"], dropna=False, sort=False)
        .apply(aggregate_edge, include_groups=False)
        .reset_index()
    )
    edge.to_csv(args.edge_output, index=False)

    print(f"Context predictions: {len(out):,}")
    print(f"Unique DB edges: {len(edge):,}")
    print("\nContext label counts:")
    print(out["predicted_label"].value_counts().to_string())
    print("\nAggregated edge label counts:")
    print(edge["classified_intent"].fillna("NULL").value_counts().to_string())
    print(f"\nSaved: {args.row_output}")
    print(f"Saved: {args.edge_output}")


if __name__ == "__main__":
    main()
