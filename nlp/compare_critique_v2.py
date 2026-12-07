#!/usr/bin/env python3
"""Compare original vs expanded TF-IDF model on the SAME new split.

The reference model is never retrained here. Use --split validation during
development; --split test exactly once when the model is frozen. The labels
are AI-assisted/user-approved, NOT independent human ground truth.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

from common import LABELS, load_labeled_csv, model_text


def assess(model_path, test, text, output_dir, tag):
    model = joblib.load(model_path)
    pred = model.predict(text)
    proba = model.predict_proba(text)
    y = test.label
    print(f"\n==== {tag} ====", f"\nModel: {model_path}")
    print(classification_report(y, pred, labels=LABELS, zero_division=0))
    print(f"Accuracy: {accuracy_score(y, pred):.3f}  Macro-F1: {f1_score(y, pred, labels=LABELS, average='macro', zero_division=0):.3f}  Weighted-F1: {f1_score(y, pred, labels=LABELS, average='weighted', zero_division=0):.3f}")
    cm = pd.DataFrame(confusion_matrix(y,pred,labels=LABELS), index=LABELS, columns=LABELS)
    cm.to_csv(output_dir / f"{tag}_confusion_matrix.csv")
    results = test.copy()
    results["predicted_label"] = pred
    results["prediction_confidence"] = proba.max(axis=1)
    results["correct"] = results.label == results.predicted_label
    results.to_csv(output_dir / f"{tag}_evaluation_predictions.csv", index=False)
    report = classification_report(y, pred, labels=LABELS, output_dict=True, zero_division=0)
    metrics = {"model_path": str(model_path), "accuracy":float(accuracy_score(y,pred)),
        "macro_f1":float(f1_score(y,pred,labels=LABELS,average="macro",zero_division=0)),
        "weighted_f1":float(f1_score(y,pred,labels=LABELS,average="weighted",zero_division=0)),
        "critique_precision":float(report["Critique"]["precision"]),
        "critique_recall":float(report["Critique"]["recall"]),
        "critique_f1":float(report["Critique"]["f1-score"]),
        "critique_support":int(report["Critique"]["support"]),
        "predicted_critique":int((pd.Series(pred)=="Critique").sum())}
    return metrics, results


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", type=Path, default=here / "artifacts" / "tfidf_logreg_gold_reference.joblib")
    parser.add_argument("--expanded", type=Path, default=here / "artifacts" / "tfidf_logreg_critique_v2.joblib")
    parser.add_argument("--split", choices=["validation", "test"], default="validation")
    parser.add_argument("--data", type=Path, help="Optional path override for chosen split")
    parser.add_argument("--out-dir", type=Path, help="Optional output directory")
    args=parser.parse_args()
    path = args.data or here / "data" / "critique_v2" / "experiment" / f"new_{args.split}.csv"
    args.out_dir = args.out_dir or here / "artifacts" / "critique_v2_comparison" / args.split
    test = load_labeled_csv(path)
    if "source_dataset" not in test.columns or not test.source_dataset.eq("new_400_AI_assisted_user_approved").all():
        raise ValueError("Expected only the new AI-assisted annotation split")
    if "citation_id" not in test or test.citation_id.duplicated().any():
        raise ValueError("Evaluation citation_id missing/duplicated")
    text = model_text(test)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    print(f"{args.split.upper()} SET: counts",test.label.value_counts().to_dict())
    print("Important: these labels are AI-assisted and user approved, not an independent human-gold benchmark.")
    reference, ref_predictions = assess(args.reference,test,text,args.out_dir,"reference")
    expanded, exp_predictions = assess(args.expanded,test,text,args.out_dir,"expanded")
    summary={"evaluation_set":f"new {args.split} annotations, FIRST PASS, 400-candidate enrichment sample", "n":len(test),
      "limitation":"AI-assisted/user-accepted labels; small Critique support; enriched sampling not natural prevalence",
      "reference":reference,"expanded":expanded,
      "delta_expanded_minus_reference":{key:expanded[key]-reference[key] for key in ["accuracy","macro_f1","weighted_f1","critique_precision","critique_recall","critique_f1"]}}
    (args.out_dir/"comparison.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    joined=ref_predictions[["candidate_id","label","predicted_label","correct"]].rename(columns={"predicted_label":"reference_prediction","correct":"reference_correct"}).merge(
      exp_predictions[["candidate_id","predicted_label","correct"]].rename(columns={"predicted_label":"expanded_prediction","correct":"expanded_correct"}),on="candidate_id",validate="one_to_one")
    joined.to_csv(args.out_dir / "paired_predictions.csv",index=False)
    print("\nSaved paired predictions and metrics:",args.out_dir)
    if args.split == "test":
        print("NOTE: This is the one-time FINAL test. Do not tune on its results; later model changes require another fresh test.")
    else:
        print("Development validation only. Do not describe this as final test performance.")

if __name__ == "__main__":
    main()
