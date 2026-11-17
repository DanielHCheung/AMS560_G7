#!/usr/bin/env python3
"""Train the TF-IDF + logistic-regression baseline on Gemini pseudo-labels.

By default this consumes the leakage-safe train/validation files produced by
prepare_gemini_training_data.py. The 600 human-gold citation IDs are therefore
never used for model development.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.pipeline import Pipeline

from common import LABELS, load_labeled_csv, model_text


def main() -> None:
    here = Path(__file__).resolve().parent

    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=Path, default=here / "data" / "gemini_train.csv")
    ap.add_argument("--validation", type=Path, default=here / "data" / "gemini_validation.csv")
    ap.add_argument("--output", type=Path, default=here / "artifacts" / "tfidf_logreg_gemini.joblib")
    ap.add_argument(
        "--validation-predictions",
        type=Path,
        default=here / "artifacts" / "baseline_gemini_validation_predictions.csv",
    )
    ap.add_argument("--seed", type=int, default=560)
    args = ap.parse_args()

    for path in (args.train, args.validation):
        if not path.exists():
            raise FileNotFoundError(
                f"Missing {path}. Run `python nlp/prepare_gemini_training_data.py "
                "--gemini-labels PATH_TO_GEMINI_CSV` first."
            )

    train_df = load_labeled_csv(args.train)
    val_df = load_labeled_csv(args.validation)
    train_df["model_text"] = model_text(train_df)
    val_df["model_text"] = model_text(val_df)

    # Defensive leakage check at citation level.
    if "citation_id" in train_df.columns and "citation_id" in val_df.columns:
        overlap = set(train_df["citation_id"].astype(str)) & set(val_df["citation_id"].astype(str))
        if overlap:
            raise ValueError(f"Train/validation citation_id leakage detected: {len(overlap)} IDs")

    clf = Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    lowercase=True,
                    ngram_range=(1, 2),
                    min_df=2,
                    max_features=50_000,
                    sublinear_tf=True,
                ),
            ),
            (
                "classifier",
                LogisticRegression(
                    max_iter=2_000,
                    class_weight="balanced",
                    random_state=args.seed,
                ),
            ),
        ]
    )

    clf.fit(train_df["model_text"], train_df["label"])
    pred = clf.predict(val_df["model_text"])
    proba = clf.predict_proba(val_df["model_text"])
    macro_f1 = f1_score(val_df["label"], pred, labels=LABELS, average="macro", zero_division=0)

    print(f"Gemini pseudo-labeled train rows: {len(train_df):,}")
    print(f"Gemini pseudo-labeled validation rows: {len(val_df):,}")
    print(f"Validation macro-F1 against Gemini pseudo-labels: {macro_f1:.4f}")
    print("\nClassification report (development only; Gemini is not human gold):")
    print(classification_report(val_df["label"], pred, labels=LABELS, zero_division=0))
    print("Confusion matrix (rows=Gemini label, cols=prediction):")
    print(pd.DataFrame(confusion_matrix(val_df["label"], pred, labels=LABELS), index=LABELS, columns=LABELS))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(clf, args.output)

    out = val_df.copy()
    out["predicted_label"] = pred
    out["prediction_confidence"] = proba.max(axis=1)
    for i, cls in enumerate(clf.named_steps["classifier"].classes_):
        safe = cls.lower().replace(" ", "_").replace("/", "_")
        out[f"p_{safe}"] = proba[:, i]
    out.to_csv(args.validation_predictions, index=False)

    print(f"\nSaved model: {args.output}")
    print(f"Saved validation predictions: {args.validation_predictions}")
    print("IMPORTANT: This score measures imitation of Gemini labels, not final human-gold performance.")


if __name__ == "__main__":
    main()
