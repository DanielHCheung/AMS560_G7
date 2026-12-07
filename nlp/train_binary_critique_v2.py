#!/usr/bin/env python3
"""One frozen development-only experiment: binary Critique detection.

- Uses the already-prepared expanded_train.csv (390 original + 240 new first-pass rows).
- Evaluates ONLY new_validation.csv (60 rows); does not open new_test.csv or
  the original 150-row gold holdout.
- Compares predictions of the original and expanded 4-class classifiers
  with a dedicated binary TF-IDF/logistic-regression model.
- The labels are AI-assisted and user-approved, not independent human gold.

Run from repo root:
    python .\nlp\train_binary_critique_v2.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, confusion_matrix,
                             precision_recall_fscore_support)
from sklearn.pipeline import Pipeline

from common import load_labeled_csv, model_text

CRITIQUE = "Critique"
SEED = 560


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def context_key(value: object) -> str:
    return re.sub(r"\s+", " ", str(value).strip()).casefold()


def assert_no_leakage(train: pd.DataFrame, valid: pd.DataFrame) -> None:
    for col in ("citation_id", "candidate_id", "annotation_id"):
        if col in train.columns and col in valid.columns:
            common = set(train[col].dropna().astype(str)) & set(valid[col].dropna().astype(str))
            if common:
                raise ValueError(f"Train / validation share {len(common)} {col} values")
    repeated = set(train.context_sentence.map(context_key)) & set(valid.context_sentence.map(context_key))
    if repeated:
        raise ValueError(f"Train / validation share {len(repeated)} context sentences")
    if {"source_doi", "cited_doi"}.issubset(train.columns) and {"source_doi", "cited_doi"}.issubset(valid.columns):
        def pairs(frame: pd.DataFrame):
            tmp = frame.dropna(subset=["source_doi", "cited_doi"])
            return set(zip(tmp.source_doi.astype(str).str.strip().str.lower(),
                           tmp.cited_doi.astype(str).str.strip().str.lower()))
        common = pairs(train) & pairs(valid)
        if common:
            raise ValueError(f"Train / validation share {len(common)} citation pairs")


def binary_metrics(y_true: pd.Series, predicted: pd.Series, score: object = None) -> dict:
    p, r, f1, _ = precision_recall_fscore_support(y_true, predicted, labels=[1],
                                                  zero_division=0)
    tn, fp, fn, tp = confusion_matrix(y_true, predicted, labels=[0, 1]).ravel()
    out = {
        "precision": round(float(p[0]), 4),
        "recall": round(float(r[0]), 4),
        "f1": round(float(f1[0]), 4),
        "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
        "predicted_critique": int(tp + fp),
        "actual_critique": int(tp + fn),
    }
    if score is not None and len(set(y_true)) > 1:
        out["average_precision"] = round(float(average_precision_score(y_true, score)), 4)
    return out


def main() -> None:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train", type=Path, default=here / "data/critique_v2/experiment/expanded_train.csv")
    ap.add_argument("--validation", type=Path, default=here / "data/critique_v2/experiment/new_validation.csv")
    ap.add_argument("--reference", type=Path, default=here / "artifacts/tfidf_logreg_gold_reference.joblib")
    ap.add_argument("--expanded", type=Path, default=here / "artifacts/tfidf_logreg_critique_v2.joblib")
    ap.add_argument("--output", type=Path, default=here / "artifacts/binary_critique_v2.joblib")
    ap.add_argument("--results", type=Path, default=here / "artifacts/binary_critique_v2_dev")
    ap.add_argument("--threshold", type=float, default=0.5,
                    help="Preselected probability cutoff (default 0.50). Avoid tuning after seeing final test.")
    args = ap.parse_args()
    if not 0 < args.threshold < 1:
        ap.error("--threshold must be between 0 and 1")

    # All four input artifacts must already exist; never produce or read a held-out test file.
    for path in (args.train, args.validation, args.reference, args.expanded):
        if not path.is_file():
            ap.error(f"File not found: {path}")

    train = load_labeled_csv(args.train)
    valid = load_labeled_csv(args.validation)
    if len(train) != 630 or len(valid) != 60:
        ap.error(f"Expected 630 training / 60 new validation rows, got {len(train)} / {len(valid)}")
    if (train.label == CRITIQUE).sum() != 26 or (valid.label == CRITIQUE).sum() != 5:
        ap.error("Unexpected Critique distribution; check first-pass files and frozen splits")
    if "source_dataset" not in valid.columns or not valid.source_dataset.eq("new_400_AI_assisted_user_approved").all():
        ap.error("Expected the frozen 60-row new first-pass validation dataset")
    assert_no_leakage(train, valid)

    x_train = model_text(train)
    x_val = model_text(valid)
    y_train = (train.label == CRITIQUE).astype(int)
    y_val = (valid.label == CRITIQUE).astype(int)

    detector = Pipeline([
        ("tfidf", TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=2,
                                  max_features=50_000, sublinear_tf=True)),
        ("classifier", LogisticRegression(max_iter=2000, class_weight="balanced",
                                          random_state=SEED)),
    ])
    detector.fit(x_train, y_train)
    p_critique = detector.predict_proba(x_val)[:, list(detector.classes_).index(1)]
    binary_pred = (p_critique >= args.threshold).astype(int)

    ref = joblib.load(args.reference)
    expanded = joblib.load(args.expanded)
    ref_pred = (ref.predict(x_val) == CRITIQUE).astype(int)
    expanded_pred = (expanded.predict(x_val) == CRITIQUE).astype(int)

    metrics = {
        "reference_four_class_argmax": binary_metrics(y_val, ref_pred),
        "expanded_four_class_argmax": binary_metrics(y_val, expanded_pred),
        "dedicated_binary": binary_metrics(y_val, binary_pred, p_critique),
    }
    print("Development-only comparison (60 NEW validation rows; Critique support = 5)")
    print("The 100-row new test and original 150-row holdout are NOT read.")
    print("Labels: AI-assisted, user-approved. Not independent human-gold truth.\n")
    for name, report in metrics.items():
        print(f"{name:29s} P={report['precision']:.3f} R={report['recall']:.3f} "
              f"F1={report['f1']:.3f}  TP={report['tp']} FP={report['fp']} "
              f"FN={report['fn']} TN={report['tn']}")
    print("\nBinary detector is designed for detecting critiques, NOT predicting all four labels.")
    print("A 60-row validation set with only five critiques cannot establish reliable precision.")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.results.mkdir(parents=True, exist_ok=True)
    joblib.dump(detector, args.output)
    row_preds = valid.copy()
    row_preds["is_critique_gold"] = y_val
    row_preds["p_binary_critique"] = p_critique
    row_preds["reference_pred_critique"] = ref_pred
    row_preds["expanded_pred_critique"] = expanded_pred
    row_preds["binary_pred_critique"] = binary_pred
    row_preds.to_csv(args.results / "validation_predictions.csv", index=False)

    summary = {
        "experiment": "Dedicated binary Critique detector, development only",
        "annotation_basis": "First-pass AI-assisted, project-member-approved labels; NOT independent human-gold test",
        "train_rows": len(train), "train_critique": int(y_train.sum()),
        "validation_rows": len(valid), "validation_critique": int(y_val.sum()),
        "probability_threshold": args.threshold,
        "training_csv_sha256": file_sha256(args.train),
        "validation_csv_sha256": file_sha256(args.validation),
        "original_test_untouched": True,
        "existing_new_test_not_read": True,
        "metrics": metrics,
    }
    (args.results / "dev_metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nSaved model: {args.output}")
    print(f"Saved validation results: {args.results}")
    print("STOP here for model comparison. For any final binary-model claim, collect a NEW frozen test set.")


if __name__ == "__main__":
    main()
