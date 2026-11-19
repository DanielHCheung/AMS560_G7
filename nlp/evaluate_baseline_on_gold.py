#!/usr/bin/env python3
"""Evaluate the frozen TF-IDF + logistic-regression baseline on the gold holdout."""

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

from common import LABELS, load_labeled_csv, model_text


def main():
    here = Path(__file__).resolve().parent

    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--gold",
        type=Path,
        default=here / "data" / "gold_holdout.csv",
        help="Gold holdout CSV.",
    )
    ap.add_argument(
        "--model",
        type=Path,
        default=here / "artifacts" / "tfidf_logreg_gold.joblib",
        help="Frozen TF-IDF + logistic-regression model.",
    )
    ap.add_argument(
        "--output-dir",
        type=Path,
        default=here / "artifacts" / "baseline_gold_holdout",
        help="Directory for final holdout metrics and predictions.",
    )
    args = ap.parse_args()

    if not args.gold.exists():
        raise FileNotFoundError(f"Missing gold holdout: {args.gold}")
    if not args.model.exists():
        raise FileNotFoundError(f"Missing frozen baseline model: {args.model}")

    df = load_labeled_csv(args.gold)
    df["model_text"] = model_text(df)

    clf = joblib.load(args.model)

    pred = clf.predict(df["model_text"])
    proba = clf.predict_proba(df["model_text"])

    accuracy = accuracy_score(df["label"], pred)
    macro_f1 = f1_score(
        df["label"], pred, labels=LABELS, average="macro", zero_division=0
    )
    weighted_f1 = f1_score(
        df["label"], pred, labels=LABELS, average="weighted", zero_division=0
    )

    report_dict = classification_report(
        df["label"],
        pred,
        labels=LABELS,
        zero_division=0,
        output_dict=True,
    )
    report_text = classification_report(
        df["label"],
        pred,
        labels=LABELS,
        zero_division=0,
    )

    cm = confusion_matrix(df["label"], pred, labels=LABELS)
    cm_df = pd.DataFrame(cm, index=LABELS, columns=LABELS)

    print(f"Gold holdout rows: {len(df):,}")
    print(f"Accuracy: {accuracy:.4f}")
    print(f"Macro-F1: {macro_f1:.4f}")
    print(f"Weighted-F1: {weighted_f1:.4f}")

    print("\nClassification report:")
    print(report_text)

    print("Confusion matrix (rows=gold label, cols=prediction):")
    print(cm_df)

    args.output_dir.mkdir(parents=True, exist_ok=True)

    predictions = df.copy()
    predictions["predicted_label"] = pred
    predictions["prediction_confidence"] = proba.max(axis=1)

    for i, cls in enumerate(clf.named_steps["classifier"].classes_):
        safe = cls.lower().replace(" ", "_").replace("/", "_")
        predictions[f"p_{safe}"] = proba[:, i]

    pred_path = args.output_dir / "predictions.csv"
    metrics_path = args.output_dir / "metrics.json"
    cm_path = args.output_dir / "confusion_matrix.csv"

    predictions.to_csv(pred_path, index=False)
    cm_df.to_csv(cm_path)

    metrics = {
        "model": str(args.model),
        "gold_file": str(args.gold),
        "rows": int(len(df)),
        "accuracy": float(accuracy),
        "macro_f1": float(macro_f1),
        "weighted_f1": float(weighted_f1),
        "labels": LABELS,
        "classification_report": report_dict,
    }

    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    print(f"\nSaved predictions: {pred_path}")
    print(f"Saved metrics: {metrics_path}")
    print(f"Saved confusion matrix: {cm_path}")
    print(
        "IMPORTANT: This is the one-time final evaluation of the selected "
        "baseline on the untouched gold holdout."
    )


if __name__ == "__main__":
    main()
