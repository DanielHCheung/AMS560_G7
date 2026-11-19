from pathlib import Path

import pandas as pd


REPO_ROOT = Path(__file__).resolve().parent.parent
ANNOTATION_DIR = REPO_ROOT / "annotation"
NLP_DATA_DIR = REPO_ROOT / "nlp" / "data"

GOLD_FILE = ANNOTATION_DIR / "gold_set_600.csv"

SPLITS = {
    "train": {
        "manifest": NLP_DATA_DIR / "matt_train.csv",
        "output": NLP_DATA_DIR / "gold_train.csv",
        "expected_rows": 390,
    },
    "validation": {
        "manifest": NLP_DATA_DIR / "matt_validation.csv",
        "output": NLP_DATA_DIR / "gold_validation.csv",
        "expected_rows": 60,
    },
    "holdout": {
        "manifest": NLP_DATA_DIR / "matt_holdout.csv",
        "output": NLP_DATA_DIR / "gold_holdout.csv",
        "expected_rows": 150,
    },
}

VALID_LABELS = {"Reliance", "Mention", "Critique", "Unclear"}


def normalize_label(value: str) -> str:
    value = str(value).strip()
    aliases = {
        "Unclear / Insufficient Context": "Unclear",
        "Unclear/Insufficient Context": "Unclear",
    }
    return aliases.get(value, value)


def main():
    if not GOLD_FILE.exists():
        raise FileNotFoundError(
            f"Missing gold set:\n{GOLD_FILE}\n"
            "Copy gold_set_600.csv into the annotation folder first."
        )

    gold = pd.read_csv(GOLD_FILE)

    required_gold = {
        "annotation_id",
        "gold_label",
        "label",
        "cited_title",
        "context_sentence",
    }
    missing = required_gold - set(gold.columns)
    if missing:
        raise ValueError(
            f"Gold set is missing required columns: {sorted(missing)}"
        )

    if len(gold) != 600:
        raise ValueError(
            f"Gold set has {len(gold)} rows; expected exactly 600."
        )

    if gold["annotation_id"].duplicated().any():
        dupes = gold.loc[
            gold["annotation_id"].duplicated(),
            "annotation_id",
        ].tolist()
        raise ValueError(
            f"Duplicate annotation IDs in gold set: {dupes[:10]}"
        )

    gold = gold.copy()
    gold["gold_label"] = gold["gold_label"].map(normalize_label)

    bad_labels = sorted(
        set(gold["gold_label"].dropna()) - VALID_LABELS
    )
    if bad_labels:
        raise ValueError(
            f"Unexpected gold labels: {bad_labels}"
        )

    gold_indexed = gold.set_index("annotation_id", drop=False)

    all_split_ids = []
    created = []

    for split_name, cfg in SPLITS.items():
        manifest_path = cfg["manifest"]
        output_path = cfg["output"]
        expected_rows = cfg["expected_rows"]

        if not manifest_path.exists():
            raise FileNotFoundError(
                f"Missing existing Matt split manifest:\n{manifest_path}\n"
                "Run the existing Matt data-preparation step first. "
                "This script intentionally reuses the old split IDs so "
                "the gold-label experiment is directly comparable."
            )

        manifest = pd.read_csv(manifest_path)

        if "annotation_id" not in manifest.columns:
            raise ValueError(
                f"{manifest_path.name} has no annotation_id column."
            )

        if len(manifest) != expected_rows:
            raise ValueError(
                f"{manifest_path.name} has {len(manifest)} rows; "
                f"expected {expected_rows}."
            )

        ids = manifest["annotation_id"].astype(str).tolist()

        if len(ids) != len(set(ids)):
            raise ValueError(
                f"{manifest_path.name} contains duplicate annotation IDs."
            )

        missing_ids = [
            aid for aid in ids if aid not in gold_indexed.index
        ]
        if missing_ids:
            raise ValueError(
                f"{manifest_path.name} contains IDs absent from gold set: "
                f"{missing_ids[:10]}"
            )

        # Keep the exact same row order and columns as the Matt split so the
        # existing training scripts remain compatible.
        out = manifest.copy()

        # Replace the old training target with the adjudicated gold target.
        out["label"] = [
            gold_indexed.at[aid, "gold_label"]
            for aid in ids
        ]

        # If these source columns exist in the manifest, refresh them from
        # gold_set_600.csv so the exported split is self-consistent.
        for col in [
            "citation_id",
            "source_doi",
            "cited_doi",
            "cited_title",
            "context_sentence",
            "hop",
        ]:
            if col in out.columns and col in gold_indexed.columns:
                out[col] = [
                    gold_indexed.at[aid, col]
                    for aid in ids
                ]

        output_path.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(output_path, index=False)

        all_split_ids.extend(ids)
        created.append(output_path)

        print("=" * 70)
        print(
            f"{split_name.upper()}: {len(out)} rows -> {output_path}"
        )
        print(out["label"].value_counts().to_string())
        print()

    # Cross-split validation.
    if len(all_split_ids) != 600:
        raise ValueError(
            f"Split manifests total {len(all_split_ids)} rows; expected 600."
        )

    if len(set(all_split_ids)) != 600:
        raise ValueError(
            "The existing train/validation/holdout manifests overlap."
        )

    if set(all_split_ids) != set(
        gold["annotation_id"].astype(str)
    ):
        missing_from_splits = sorted(
            set(gold["annotation_id"].astype(str))
            - set(all_split_ids)
        )
        extra_in_splits = sorted(
            set(all_split_ids)
            - set(gold["annotation_id"].astype(str))
        )
        raise ValueError(
            "Split IDs do not exactly cover the gold set.\n"
            f"Missing from splits: {missing_from_splits[:10]}\n"
            f"Extra in splits: {extra_in_splits[:10]}"
        )

    print("=" * 70)
    print("Gold split preparation complete.")
    print("Exact original Matt split membership was preserved:")
    print("  train      = 390")
    print("  validation = 60")
    print("  holdout    = 150")
    print()
    print("Created:")
    for path in created:
        print(f"  {path}")
    print("=" * 70)


if __name__ == "__main__":
    main()
