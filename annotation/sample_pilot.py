#!/usr/bin/env python3
"""
Generate a reproducible pilot annotation sample from contexts_sentences.csv.

Design:
- 50 annotation items total by default.
- Balanced pilot: 25 hop-1 + 25 hop-2 by default.
- One sampled context per citation_id.
- Exact context-text deduplication.
- Cap number of sampled contexts per source paper.
- Exclude blank / obviously unusable context strings.
- Preserve citation metadata for traceability.
- Hide upstream Semantic Scholar intent / influence metadata from annotators.
- Fixed random seed for reproducibility.

Expected layout:

annotation/
├─ sample_pilot.py
└─ data/
   └─ contexts_sentences.csv

Usage:
    python sample_pilot.py

Optional:
    python sample_pilot.py --n-total 50 --seed 560 --max-per-source 2
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pandas as pd


DEFAULT_SEED = 560
DEFAULT_TOTAL = 50
DEFAULT_MAX_PER_SOURCE = 2
DEFAULT_CHUNKSIZE = 200_000


def clean_text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def looks_usable(text: str) -> bool:
    """
    Conservative quality filter.

    We exclude:
    - blank contexts,
    - extremely short fragments,
    - contexts with almost no alphabetic content.

    We intentionally do NOT over-filter scientific fragments here; the pilot is
    partly meant to discover what should count as insufficient context.
    """
    text = clean_text(text)

    if not text:
        return False

    if len(text) < 25:
        return False

    alpha_chars = sum(ch.isalpha() for ch in text)
    if alpha_chars < 15:
        return False

    return True


def load_candidates(path: Path, chunksize: int) -> pd.DataFrame:
    required = [
        "hop",
        "source_doi",
        "cited_doi",
        "cited_title",
        "context_sentence",
        "source_corpusid",
        "cited_corpusid",
        "citation_id",
    ]

    chunks = []

    for chunk in pd.read_csv(
        path,
        usecols=required,
        chunksize=chunksize,
        dtype=str,
        low_memory=False,
    ):
        chunk["context_sentence"] = (
            chunk["context_sentence"]
            .map(clean_text)
        )

        chunk = chunk[
            chunk["context_sentence"].map(looks_usable)
        ].copy()

        chunks.append(chunk)

    if not chunks:
        raise ValueError("No usable rows found.")

    df = pd.concat(chunks, ignore_index=True)

    # Normalize hop.
    df["hop"] = pd.to_numeric(df["hop"], errors="coerce")
    df = df[df["hop"].isin([1, 2])].copy()
    df["hop"] = df["hop"].astype(int)

    # Require a citation identifier so we can enforce one item per citation.
    df["citation_id"] = df["citation_id"].map(clean_text)
    df = df[df["citation_id"] != ""].copy()

    # Exact text dedupe across the entire candidate pool.
    # Keep the first occurrence deterministically.
    df = df.drop_duplicates(
        subset=["context_sentence"],
        keep="first",
    )

    return df.reset_index(drop=True)


def one_context_per_citation(
    df: pd.DataFrame,
    seed: int,
) -> pd.DataFrame:
    """
    Reproducibly choose one context row per citation_id.

    We shuffle first with a fixed seed, then keep the first row for each
    citation_id.
    """
    shuffled = df.sample(
        frac=1,
        random_state=seed,
    ).reset_index(drop=True)

    return (
        shuffled
        .drop_duplicates(
            subset=["citation_id"],
            keep="first",
        )
        .reset_index(drop=True)
    )


def sample_with_source_cap(
    df: pd.DataFrame,
    n: int,
    seed: int,
    max_per_source: int,
) -> pd.DataFrame:
    """
    Reproducibly sample n rows while limiting representation from a single
    source paper.

    Preferred source identifier:
      source_corpusid
    fallback:
      source_doi
    fallback:
      <MISSING_SOURCE>
    """
    work = df.copy()

    work["_source_key"] = (
        work["source_corpusid"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    missing = work["_source_key"].eq("")
    work.loc[missing, "_source_key"] = (
        work.loc[missing, "source_doi"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    work.loc[
        work["_source_key"].eq(""),
        "_source_key",
    ] = "<MISSING_SOURCE>"

    work = work.sample(
        frac=1,
        random_state=seed,
    ).reset_index(drop=True)

    selected_indices = []
    source_counts: dict[str, int] = {}

    for idx, row in work.iterrows():
        source = row["_source_key"]

        if source_counts.get(source, 0) >= max_per_source:
            continue

        selected_indices.append(idx)
        source_counts[source] = source_counts.get(source, 0) + 1

        if len(selected_indices) == n:
            break

    if len(selected_indices) < n:
        raise ValueError(
            f"Could only select {len(selected_indices)} of requested {n} rows "
            f"under max_per_source={max_per_source}. "
            "Increase --max-per-source or inspect the candidate pool."
        )

    return (
        work.loc[selected_indices]
        .drop(columns=["_source_key"])
        .reset_index(drop=True)
    )


def build_pilot(
    contexts_path: Path,
    n_total: int,
    seed: int,
    max_per_source: int,
    chunksize: int,
) -> pd.DataFrame:
    if n_total <= 0:
        raise ValueError("--n-total must be positive.")

    if n_total % 2 != 0:
        raise ValueError(
            "--n-total must be even so the pilot can be balanced across hop 1 and hop 2."
        )

    candidates = load_candidates(
        contexts_path,
        chunksize,
    )

    candidates = one_context_per_citation(
        candidates,
        seed,
    )

    n_per_hop = n_total // 2

    hop1_pool = candidates[candidates["hop"] == 1].copy()
    hop2_pool = candidates[candidates["hop"] == 2].copy()

    hop1_sample = sample_with_source_cap(
        hop1_pool,
        n=n_per_hop,
        seed=seed,
        max_per_source=max_per_source,
    )

    hop2_sample = sample_with_source_cap(
        hop2_pool,
        n=n_per_hop,
        seed=seed + 1,
        max_per_source=max_per_source,
    )

    pilot = pd.concat(
        [hop1_sample, hop2_sample],
        ignore_index=True,
    )

    # Deterministic display order without groupby.apply().
    # groupby.apply() can drop the grouping column in newer pandas versions.
    hop1_display = hop1_sample.sample(
        frac=1,
        random_state=seed + 1,
    )
    hop2_display = hop2_sample.sample(
        frac=1,
        random_state=seed + 2,
    )

    pilot = pd.concat(
        [hop1_display, hop2_display],
        ignore_index=True,
    )

    pilot.insert(
        0,
        "annotation_id",
        [
            f"PILOT-{i:03d}"
            for i in range(1, len(pilot) + 1)
        ],
    )

    # Annotation fields.
    pilot["label"] = ""
    pilot["confidence"] = ""
    pilot["reason"] = ""
    pilot["rule_needed"] = ""

    output_columns = [
        "annotation_id",
        "citation_id",
        "hop",
        "source_doi",
        "cited_doi",
        "cited_title",
        "source_corpusid",
        "cited_corpusid",
        "context_sentence",
        "label",
        "confidence",
        "reason",
        "rule_needed",
    ]

    return pilot[output_columns]


def parse_args(argv=None):
    here = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--input",
        type=Path,
        default=here / "data" / "contexts_sentences.csv",
        help="Path to contexts_sentences.csv.",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=here / "pilot_sample.csv",
        help="Output CSV path.",
    )

    parser.add_argument(
        "--n-total",
        type=int,
        default=DEFAULT_TOTAL,
        help=f"Total pilot size (default: {DEFAULT_TOTAL}). Must be even.",
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Random seed (default: {DEFAULT_SEED}).",
    )

    parser.add_argument(
        "--max-per-source",
        type=int,
        default=DEFAULT_MAX_PER_SOURCE,
        help=(
            "Maximum sampled contexts from one source paper "
            f"(default: {DEFAULT_MAX_PER_SOURCE})."
        ),
    )

    parser.add_argument(
        "--chunksize",
        type=int,
        default=DEFAULT_CHUNKSIZE,
        help=f"Rows per CSV chunk (default: {DEFAULT_CHUNKSIZE:,}).",
    )

    args = parser.parse_args(argv)

    if args.max_per_source <= 0:
        parser.error("--max-per-source must be positive.")

    if args.chunksize <= 0:
        parser.error("--chunksize must be positive.")

    return args


def main(argv=None) -> int:
    args = parse_args(argv)

    contexts_path = args.input.resolve()
    output_path = args.output.resolve()

    if not contexts_path.exists():
        raise FileNotFoundError(contexts_path)

    pilot = build_pilot(
        contexts_path=contexts_path,
        n_total=args.n_total,
        seed=args.seed,
        max_per_source=args.max_per_source,
        chunksize=args.chunksize,
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    pilot.to_csv(
        output_path,
        index=False,
    )

    print(f"Input:  {contexts_path}")
    print(f"Output: {output_path}")
    print(f"Rows:   {len(pilot)}")
    print(f"Seed:   {args.seed}")
    print()
    print("Hop counts:")
    print(pilot["hop"].value_counts().sort_index().to_string())
    print()
    print(
        "Unique citation IDs:",
        pilot["citation_id"].nunique(),
    )
    print(
        "Unique context strings:",
        pilot["context_sentence"].nunique(),
    )
    print(
        "Max rows from one source Corpus ID:",
        pilot["source_corpusid"]
        .fillna("")
        .value_counts()
        .max(),
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
