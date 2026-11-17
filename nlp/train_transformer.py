#!/usr/bin/env python3
"""Fine-tune DistilBERT on leakage-safe Gemini Flash pseudo-labels.

Human-gold citation IDs are excluded upstream by prepare_gemini_training_data.py.
The validation split is also citation-group disjoint from training. Final model
quality must later be measured on the independently adjudicated human gold set.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

from common import ID_TO_LABEL, LABELS, LABEL_TO_ID, load_labeled_csv


class CitationDataset(Dataset):
    def __init__(self, df: pd.DataFrame, tokenizer, max_length: int):
        self.df = df.reset_index(drop=True)
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self):
        return len(self.df)

    def __getitem__(self, idx):
        row = self.df.iloc[idx]
        encoded = self.tokenizer(
            str(row.get("cited_title", "") or ""),
            str(row["context_sentence"]),
            truncation=True,
            max_length=self.max_length,
            padding="max_length",
            return_tensors="pt",
        )
        item = {k: v.squeeze(0) for k, v in encoded.items()}
        item["labels"] = torch.tensor(LABEL_TO_ID[row["label"]], dtype=torch.long)
        return item


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def evaluate(model, loader, device):
    model.eval()
    ys, preds, probs = [], [], []
    with torch.no_grad():
        for batch in loader:
            labels = batch.pop("labels").to(device)
            batch = {k: v.to(device) for k, v in batch.items()}
            logits = model(**batch).logits
            p = torch.softmax(logits, dim=-1)
            ys.extend(labels.cpu().tolist())
            preds.extend(p.argmax(dim=-1).cpu().tolist())
            probs.extend(p.max(dim=-1).values.cpu().tolist())
    return np.array(ys), np.array(preds), np.array(probs)


def main() -> None:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=Path, default=here / "data" / "gemini_train.csv")
    ap.add_argument("--validation", type=Path, default=here / "data" / "gemini_validation.csv")
    ap.add_argument("--model-name", default="distilbert-base-uncased")
    ap.add_argument("--output-dir", type=Path, default=here / "artifacts" / "distilbert_gemini")
    ap.add_argument("--epochs", type=int, default=5)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--learning-rate", type=float, default=2e-5)
    ap.add_argument("--weight-decay", type=float, default=0.01)
    ap.add_argument("--max-length", type=int, default=256)
    ap.add_argument("--seed", type=int, default=560)
    args = ap.parse_args()

    for path in (args.train, args.validation):
        if not path.exists():
            raise FileNotFoundError(
                f"Missing {path}. Run `python nlp/prepare_gemini_training_data.py "
                "--gemini-labels PATH_TO_GEMINI_CSV` first."
            )

    seed_everything(args.seed)
    train_df = load_labeled_csv(args.train)
    val_df = load_labeled_csv(args.validation)

    if "citation_id" in train_df.columns and "citation_id" in val_df.columns:
        overlap = set(train_df["citation_id"].astype(str)) & set(val_df["citation_id"].astype(str))
        if overlap:
            raise ValueError(f"Train/validation citation_id leakage detected: {len(overlap)} IDs")

    tokenizer = AutoTokenizer.from_pretrained(args.model_name)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.model_name,
        num_labels=len(LABELS),
        id2label=ID_TO_LABEL,
        label2id=LABEL_TO_ID,
    )

    train_ds = CitationDataset(train_df, tokenizer, args.max_length)
    val_ds = CitationDataset(val_df, tokenizer, args.max_length)
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)

    counts = train_df["label"].value_counts()
    weights = torch.tensor(
        [len(train_df) / (len(LABELS) * counts.get(label, 1)) for label in LABELS],
        dtype=torch.float,
        device=device,
    )
    loss_fn = torch.nn.CrossEntropyLoss(weight=weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=args.weight_decay)
    total_steps = len(train_loader) * args.epochs
    scheduler = get_linear_schedule_with_warmup(
        optimizer,
        num_warmup_steps=max(1, int(0.1 * total_steps)),
        num_training_steps=total_steps,
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    best_f1 = -1.0

    print(f"Device: {device}")
    print(f"Gemini train rows: {len(train_df):,}; validation rows: {len(val_df):,}")
    print("Train label counts:")
    print(train_df["label"].value_counts().reindex(LABELS, fill_value=0).to_string())

    for epoch in range(1, args.epochs + 1):
        model.train()
        running = 0.0
        for batch in train_loader:
            labels = batch.pop("labels").to(device)
            batch = {k: v.to(device) for k, v in batch.items()}
            logits = model(**batch).logits
            loss = loss_fn(logits, labels)

            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()
            running += loss.item()

        y, pred, _ = evaluate(model, val_loader, device)
        macro_f1 = f1_score(y, pred, labels=list(range(len(LABELS))), average="macro", zero_division=0)
        print(
            f"Epoch {epoch}: train_loss={running / max(1, len(train_loader)):.4f} "
            f"gemini_validation_macro_f1={macro_f1:.4f}"
        )

        if macro_f1 > best_f1:
            best_f1 = macro_f1
            model.save_pretrained(args.output_dir)
            tokenizer.save_pretrained(args.output_dir)

    model = AutoModelForSequenceClassification.from_pretrained(args.output_dir).to(device)
    y, pred, conf = evaluate(model, val_loader, device)
    true_labels = [ID_TO_LABEL[i] for i in y]
    pred_labels = [ID_TO_LABEL[i] for i in pred]

    report = classification_report(true_labels, pred_labels, labels=LABELS, output_dict=True, zero_division=0)
    matrix = confusion_matrix(true_labels, pred_labels, labels=LABELS)
    print("\nBest-checkpoint report against Gemini validation pseudo-labels:")
    print(classification_report(true_labels, pred_labels, labels=LABELS, zero_division=0))
    print("Confusion matrix (rows=Gemini label, cols=prediction):")
    print(pd.DataFrame(matrix, index=LABELS, columns=LABELS))

    out = val_df.copy()
    out["true_pseudo_label"] = true_labels
    out["predicted_label"] = pred_labels
    out["prediction_confidence"] = conf
    out.to_csv(args.output_dir / "gemini_validation_predictions.csv", index=False)

    with (args.output_dir / "metrics.json").open("w", encoding="utf-8") as f:
        json.dump(
            {
                "best_gemini_validation_macro_f1": float(best_f1),
                "classification_report": report,
                "labels": LABELS,
                "training_source": "Gemini Flash pseudo-labels with all human-gold citation IDs excluded",
                "final_human_gold_evaluation_complete": False,
            },
            f,
            indent=2,
        )

    print(f"\nSaved best model and development metrics to {args.output_dir}")
    print("IMPORTANT: Gemini-validation performance is development performance, not human-gold performance.")


if __name__ == "__main__":
    main()
