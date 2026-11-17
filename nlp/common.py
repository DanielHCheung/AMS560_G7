from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

LABELS = [
    "Reliance",
    "Mention",
    "Critique",
    "Unclear / Insufficient Context",
]
LABEL_TO_ID = {label: i for i, label in enumerate(LABELS)}
ID_TO_LABEL = {i: label for label, i in LABEL_TO_ID.items()}

ALIASES = {
    "reliance": "Reliance",
    "mention": "Mention",
    "critique": "Critique",
    "unclear": "Unclear / Insufficient Context",
    "unclear / insufficient context": "Unclear / Insufficient Context",
    "unclear/insufficient context": "Unclear / Insufficient Context",
}


def canonicalize_label(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in LABEL_TO_ID:
        return text
    return ALIASES.get(text.lower())


def load_labeled_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    required = {"context_sentence", "label"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{path} is missing columns: {sorted(missing)}")

    df = df.copy()
    df["label"] = df["label"].map(canonicalize_label)
    df = df[df["label"].notna()].reset_index(drop=True)
    if df.empty:
        raise ValueError(f"{path} contains no usable labels")
    return df


def model_text(df: pd.DataFrame) -> pd.Series:
    """Create one deterministic model input from title + citation context."""
    title = (
        df["cited_title"].fillna("").astype(str)
        if "cited_title" in df.columns
        else pd.Series([""] * len(df), index=df.index)
    )
    context = df["context_sentence"].fillna("").astype(str)
    return "CITED TITLE: " + title + "\nCITATION CONTEXT: " + context


def validate_label_set(labels: Iterable[str]) -> None:
    unknown = sorted(set(labels) - set(LABELS))
    if unknown:
        raise ValueError(f"Unknown labels: {unknown}")
