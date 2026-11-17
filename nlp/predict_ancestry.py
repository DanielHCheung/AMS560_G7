#!/usr/bin/env python3
"""Run a saved Hugging Face classifier on all ancestry contexts and aggregate to DB edges.

DB integration contract
-----------------------
The PostgreSQL citation_edges table is UNIQUE(source_doi, cited_doi), while the
ancestry CSV contains 4,102 citation_ids but 4,100 unique source->cited pairs.
Therefore the final edge output is grouped by (source_doi, cited_doi).

Aggregation follows the current db/README policy:
1. If any context for an edge is predicted Critique, the edge is Critique and
   the highest-confidence Critique row supplies the confidence.
2. Otherwise choose the highest-confidence non-Unclear prediction.
3. If every context is Unclear, classified_intent is blank/NULL for the DB.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
import torch
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from common import LABELS


class InferenceDataset(Dataset):
    def __init__(self, df, tokenizer, max_length):
        self.df = df.reset_index(drop=True)
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self):
        return len(self.df)

    def __getitem__(self, idx):
        row = self.df.iloc[idx]
        return self.tokenizer(
            str(row.get("cited_title", "") or ""),
            str(row["context_sentence"]),
            truncation=True,
            max_length=self.max_length,
            padding="max_length",
            return_tensors="pt",
        )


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
    ap.add_argument("--model-dir", type=Path, default=here / "artifacts" / "distilbert_gemini")
    ap.add_argument("--row-output", type=Path, default=here / "artifacts" / "ancestry_context_predictions.csv")
    ap.add_argument("--edge-output", type=Path, default=here / "artifacts" / "ancestry_edge_predictions.csv")
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--max-length", type=int, default=256)
    args = ap.parse_args()

    df = pd.read_csv(args.input)
    required = {"citation_id", "source_doi", "cited_doi", "context_sentence"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Input is missing columns: {sorted(missing)}")

    tokenizer = AutoTokenizer.from_pretrained(args.model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(args.model_dir)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device).eval()

    ds = InferenceDataset(df, tokenizer, args.max_length)
    loader = DataLoader(ds, batch_size=args.batch_size, shuffle=False)
    pred_ids, confs = [], []
    with torch.no_grad():
        for batch in loader:
            batch = {k: v.squeeze(1).to(device) for k, v in batch.items()}
            probs = torch.softmax(model(**batch).logits, dim=-1)
            conf, pred = probs.max(dim=-1)
            pred_ids.extend(pred.cpu().tolist())
            confs.extend(conf.cpu().tolist())

    id2label = {int(k): v for k, v in model.config.id2label.items()}
    df = df.copy()
    df["predicted_label"] = [id2label[i] for i in pred_ids]
    df["prediction_confidence"] = confs

    args.row_output.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.row_output, index=False)

    edge = (
        df.groupby(["source_doi", "cited_doi"], dropna=False, sort=False)
        .apply(aggregate_edge, include_groups=False)
        .reset_index()
    )
    edge.to_csv(args.edge_output, index=False)

    print(f"Context predictions: {len(df):,} -> {args.row_output}")
    print(f"Unique DB edges: {len(edge):,} -> {args.edge_output}")
    print("Edge label counts:")
    print(edge["classified_intent"].fillna("NULL").value_counts().to_string())


if __name__ == "__main__":
    main()
