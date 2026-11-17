#!/usr/bin/env python3
"""Evaluate a trained transformer on a finalized human-gold CSV.

This script is intentionally separate from training so the reserved 600-item
human set cannot accidentally be used for optimization.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import torch
from sklearn.metrics import accuracy_score, classification_report, cohen_kappa_score, confusion_matrix, f1_score
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from common import LABELS, load_labeled_csv


class GoldDataset(Dataset):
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


def main() -> None:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", type=Path, required=True, help="Final adjudicated human-gold CSV.")
    ap.add_argument("--model-dir", type=Path, default=here / "artifacts" / "distilbert_gemini")
    ap.add_argument("--output-dir", type=Path, default=here / "artifacts" / "human_gold_evaluation")
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--max-length", type=int, default=256)
    args = ap.parse_args()

    gold = load_labeled_csv(args.gold)
    tokenizer = AutoTokenizer.from_pretrained(args.model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(args.model_dir)
    id2label = {int(k): v for k, v in model.config.id2label.items()}

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device).eval()
    loader = DataLoader(GoldDataset(gold, tokenizer, args.max_length), batch_size=args.batch_size, shuffle=False)

    preds, confs = [], []
    with torch.no_grad():
        for batch in loader:
            batch = {k: v.squeeze(1).to(device) for k, v in batch.items()}
            probs = torch.softmax(model(**batch).logits, dim=-1)
            conf, pred = probs.max(dim=-1)
            preds.extend(id2label[int(i)] for i in pred.cpu().tolist())
            confs.extend(conf.cpu().tolist())

    y = gold["label"].tolist()
    report = classification_report(y, preds, labels=LABELS, output_dict=True, zero_division=0)
    matrix = confusion_matrix(y, preds, labels=LABELS)
    metrics = {
        "accuracy": float(accuracy_score(y, preds)),
        "macro_f1": float(f1_score(y, preds, labels=LABELS, average="macro", zero_division=0)),
        "weighted_f1": float(f1_score(y, preds, labels=LABELS, average="weighted", zero_division=0)),
        "cohen_kappa_model_vs_gold": float(cohen_kappa_score(y, preds, labels=LABELS)),
        "classification_report": report,
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    out = gold.copy()
    out["predicted_label"] = preds
    out["prediction_confidence"] = confs
    out.to_csv(args.output_dir / "gold_predictions.csv", index=False)
    pd.DataFrame(matrix, index=LABELS, columns=LABELS).to_csv(args.output_dir / "confusion_matrix.csv")
    with (args.output_dir / "metrics.json").open("w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    print(classification_report(y, preds, labels=LABELS, zero_division=0))
    print(f"Accuracy: {metrics['accuracy']:.4f}")
    print(f"Macro-F1: {metrics['macro_f1']:.4f}")
    print(f"Weighted-F1: {metrics['weighted_f1']:.4f}")
    print(f"Cohen kappa (model vs gold): {metrics['cohen_kappa_model_vs_gold']:.4f}")
    print(f"Saved evaluation to {args.output_dir}")


if __name__ == "__main__":
    main()
