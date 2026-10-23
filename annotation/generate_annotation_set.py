#!/usr/bin/env python3
"""
Generate a 600-item citation-context annotation set.

Design:
- 450 representative/random contexts.
- 150 targeted contexts enriched for likely rare/difficult citation relations.
- One context per citation_id.
- Exact context-text deduplication.
- Source-paper cap.
- Basic quality filtering to remove obvious bibliography fragments and broken extraction.
- Fixed random seed for reproducibility.
- Targeting metadata is NOT written to the annotation worksheet.

Important:
The targeted portion is only a sampling strategy. It does not determine the gold label.

Expected layout:
annotation/
├─ generate_annotation_set_v7.py
└─ data/
   └─ contexts_sentences.csv

Usage:
    python generate_annotation_set_v7.py
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pandas as pd


DEFAULT_SEED = 560
DEFAULT_TOTAL = 600
DEFAULT_REPRESENTATIVE = 450
DEFAULT_TARGETED = 150
DEFAULT_MAX_PER_SOURCE = 3
DEFAULT_CHUNKSIZE = 200_000


YEAR_RE = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")
INITIAL_RE = re.compile(r"\b[A-Z]\.")
DOI_RE = re.compile(r"\b10\.\d{4,9}/\S+\b", re.I)

# Used only for enrichment, never as labels.
TARGET_PATTERNS = [
    r"\bin contrast\b",
    r"\bcontrary to\b",
    r"\bhowever\b",
    r"\bfailed to\b",
    r"\bdid not\b",
    r"\bnot consistent\b",
    r"\binconsistent with\b",
    r"\bcontradict",
    r"\bdisagree",
    r"\blimit(?:ed|ation|ations)?\b",
    r"\bweakness",
    r"\bshortcoming",
    r"\boverestimat",
    r"\bunderestimat",
    r"\bcannot confirm\b",
    r"\bcould not confirm\b",
    r"\bno significant\b",
    r"\bno association\b",
    r"\bno effect\b",
    r"\bwas not observed\b",
    r"\bnot observed\b",
    r"\bfailed\b",
    r"\bquestion(?:ed|s|ing)?\b",
]

TARGET_RE = re.compile("|".join(TARGET_PATTERNS), re.I)


def clean_text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def word_count(text: str) -> int:
    return len(WORD_RE.findall(text))


def alpha_ratio(text: str) -> float:
    if not text:
        return 0.0
    return sum(ch.isalpha() for ch in text) / len(text)


def looks_like_reference_entry(text: str) -> bool:
    """
    Heuristics for bibliography/reference-list leakage.

    Conservative goal:
    reject strings that look like citation metadata rather than prose, while
    preserving short but complete scientific statements.
    """
    t = clean_text(text)
    wc = word_count(t)
    lowered = t.lower()

    # Starts with a bracketed reference number, then author-list-like material.
    if re.match(r"^\s*\[\d+\]\s+", t):
        return True

    # DOI-heavy short strings.
    if DOI_RE.search(t) and wc < 20:
        return True

    initials = len(INITIAL_RE.findall(t))
    commas = t.count(",")
    semicolons = t.count(";")
    has_year = bool(YEAR_RE.search(t))

    # Journal citation patterns such as 32(2):205-11 or 2016;32:205.
    if re.search(r"\b\d{1,4}\s*\(\d+\)\s*:\s*\d+", t):
        return True
    if re.search(r"\b(?:19|20)\d{2}\s*;\s*\d+\s*[:(]\s*\d+", t):
        return True

    # Parenthetical citation-only fragments.
    if wc <= 10 and re.fullmatch(
        r"\(?\s*[A-Za-z][A-Za-z .,'&-]+(?:19|20)\d{2}[a-z]?"
        r"(?:\s*;\s*[A-Za-z][A-Za-z .,'&-]+(?:19|20)\d{2}[a-z]?)*\s*\)?\.?",
        t
    ):
        return True

    prose_markers = (
        " is ", " are ", " was ", " were ", " has ", " have ", " had ",
        " showed ", " found ", " reported ", " demonstrated ", " observed ",
        " suggests ", " suggest ", " associated ", " using ", " according ",
        " compared ", " increased ", " decreased ", " reduced ", " causes ",
        " caused ", " induces ", " induced ", " activates ", " inhibits ",
        " revealed ", " indicates ", " indicate ",
    )

    # Short author/year/list-like entries with little prose.
    if wc <= 16 and (commas >= 2 or semicolons >= 1) and (initials >= 2 or has_year):
        if not any(marker in lowered for marker in prose_markers):
            return True

    # Very short name lists.
    if wc <= 9 and commas >= 2 and t.endswith("."):
        return True

    return False

def looks_like_broken_fragment(text: str) -> bool:
    """
    Reject obvious extraction artifacts, table/reference leakage, and truncated
    contexts while preserving concise complete scientific statements.
    """
    t = clean_text(text)
    wc = word_count(t)
    lowered = t.lower()

    if not t or wc < 6:
        return True

    # Known extraction/header artifacts.
    artifact_phrases = (
        "a uthor m anuscript",
        "author manuscript",
        "reagent or resource",
        "experimental models:",
        "organisms/strains",
        "adapted from reference",
        "frontiers in aging neuroscience",
        "www.frontiersin.org",
        "edited by:",
        "reviewed by:",
        "volume ",
        "article ",
    )
    if any(p in lowered for p in artifact_phrases):
        return True

    # Reagent/resource-list style entries are not meaningful citation contexts.
    reagent_markers = (
        "received from ",
        "obtained from ",
        "purchased from ",
        "kindly provided by ",
        "addgene",
        "pcdna",
        "plasmid",
        "catalog no.",
        "catalogue no.",
        "rrid:",
    )
    reagent_hits = sum(marker in lowered for marker in reagent_markers)
    if reagent_hits >= 2:
        return True

    # Ellipsis-prefixed/suffixed snippets are usually cropped mid-sentence.
    if t.startswith(("…", "...")) or t.endswith(("…", "...")):
        return True

    # Starts with punctuation or obvious continuation material.
    if re.match(r"^[,;:)\]]", t):
        return True

    # Stray single capital followed by normal prose, e.g. "R Furthermore..."
    # Do not reject legitimate articles "A ..." or "I ...".
    if re.match(r"^[B-HJ-Z]\s+[A-Z]", t):
        return True

    bad_starts = (
        "and two ", "and three ", "and four ",
        "or two ", "or three ",
        "respectively,", "whereas,",
        "beta subunit)", "alpha subunit)",
        "gamma subunit)", "delta subunit)",
        "and contractile ", "and regulatory ",
        "and structural ", "and functional ",
    )
    if wc < 18 and lowered.startswith(bad_starts):
        return True

    # Lowercase-leading continuations are usually mid-sentence extraction.
    first_alpha = re.search(r"[A-Za-z]", t)
    if first_alpha and first_alpha.group(0).islower():
        allowed_lowercase_starts = (
            "p53 ", "p21 ", "p27 ", "p38 ", "akt ", "erk ", "mtor ",
            "mir-", "microrna ", "rna ", "dna ", "mrna ", "trna ",
            "egfr ", "vegf ", "tnf ", "il-", "nf-", "hif", "foxo",
        )
        if not lowered.startswith(allowed_lowercase_starts):
            return True

    # Obvious affiliation/address lines.
    affiliation_terms = (
        "department of ",
        "division of ",
        "school of ",
        "faculty of ",
        "institute of ",
        "university of ",
        "college of ",
        "medical center,",
    )
    if wc <= 24 and any(term in lowered for term in affiliation_terms):
        return True

    # Table/list-like strings: many numeric/citation chunks but little prose.
    numeric_chunks = len(re.findall(r"\b\d+(?:\.\d+)?\b", t))
    citation_chunks = len(re.findall(r"\[[^\]]+\]|\([^)]*\d+[^)]*\)", t))
    if wc <= 18 and numeric_chunks >= 5:
        return True
    if wc <= 16 and citation_chunks >= 3:
        return True

    # Dense semicolon / odds-ratio / stage-like rows are often table exports.
    table_markers = (
        " or = ", " vs. ", " stage ", " months ", " questionnaire ",
        " n = ", " risk of ", " cct ",
    )
    marker_hits = sum(marker in lowered for marker in table_markers)
    if marker_hits >= 3 and numeric_chunks >= 4:
        return True

    # Broken species/chemical-name truncation, e.g. "... pretreatment of O."
    if wc < 18 and re.search(r"\bof\s+[A-Z]\.$", t):
        return True

    # Obvious incomplete endings.
    bad_endings = (
        "reviewed in ref.", "reviewed in ref",
        "see ref.", "see ref",
        "references therein",
        " set between",
        " or as",
        " and the",
        " and a",
        " and an",
        " with the",
        " in the",
        " of the",
    )
    if wc < 24 and any(lowered.endswith(x) for x in bad_endings):
        return True

    if re.search(r"[A-Za-z]{2,}-$", t):
        return True

    # Ends with an open clause/preposition, regardless of length.
    if re.search(
        r"\b(and|or|of|in|on|with|between|from|to|for|by|as|than|that|which)$",
        lowered
    ):
        return True

    # Ends in suspiciously truncated alphanumeric text.
    if wc < 30 and not re.search(r"[.!?][\"')\]]?$", t):
        # Preserve complete-looking parenthetical endings.
        if not re.search(r"\([^)]*\)$|\[[^\]]*\]$", t):
            return True

    # Severe bracket/parenthesis imbalance.
    if abs(t.count("(") - t.count(")")) >= 1:
        return True
    if abs(t.count("[") - t.count("]")) >= 1:
        return True

    return False

def looks_usable(text: str) -> bool:
    t = clean_text(text)

    if not t:
        return False
    if word_count(t) < 6:
        return False
    if len(t) < 30:
        return False
    if alpha_ratio(t) < 0.45:
        return False
    if looks_like_reference_entry(t):
        return False
    if looks_like_broken_fragment(t):
        return False

    # Very short contexts should at least look sentence-complete.
    if word_count(t) < 10 and not re.search(r"[.!?][\"')\]]?$", t):
        return False

    # Extremely short lines should not be mostly citation/metadata punctuation.
    if word_count(t) < 12 and (t.count(",") + t.count(";")) >= 3:
        return False

    # Extremely long extraction dumps are poor annotation units.
    if word_count(t) > 120:
        return False

    return True


def load_candidates(path: Path, chunksize: int) -> pd.DataFrame:
    cols = [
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
        usecols=cols,
        chunksize=chunksize,
        dtype=str,
        low_memory=False,
    ):
        chunk["context_sentence"] = chunk["context_sentence"].map(clean_text)
        chunk = chunk[chunk["context_sentence"].map(looks_usable)].copy()
        chunks.append(chunk)

    if not chunks:
        raise ValueError("No usable citation contexts found.")

    df = pd.concat(chunks, ignore_index=True)

    df["hop"] = pd.to_numeric(df["hop"], errors="coerce")
    df = df[df["hop"].isin([1, 2])].copy()
    df["hop"] = df["hop"].astype(int)

    df["citation_id"] = df["citation_id"].map(clean_text)
    df = df[df["citation_id"] != ""].copy()

    # Avoid exact text duplicates across the pool.
    df = df.drop_duplicates(
        subset=["context_sentence"],
        keep="first",
    )

    return df.reset_index(drop=True)


def one_context_per_citation(df: pd.DataFrame, seed: int) -> pd.DataFrame:
    shuffled = df.sample(frac=1, random_state=seed).reset_index(drop=True)
    return (
        shuffled
        .drop_duplicates(subset=["citation_id"], keep="first")
        .reset_index(drop=True)
    )


def add_source_key(df: pd.DataFrame) -> pd.DataFrame:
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

    still_missing = work["_source_key"].eq("")
    work.loc[still_missing, "_source_key"] = (
        "<MISSING_SOURCE>:" + work.loc[still_missing, "citation_id"].astype(str)
    )

    return work


def capped_sample(
    df: pd.DataFrame,
    n: int,
    seed: int,
    max_per_source: int,
) -> pd.DataFrame:
    work = add_source_key(df)
    work = work.sample(frac=1, random_state=seed).reset_index(drop=True)

    selected = []
    source_counts = {}

    for idx, row in work.iterrows():
        source = row["_source_key"]

        if source_counts.get(source, 0) >= max_per_source:
            continue

        selected.append(idx)
        source_counts[source] = source_counts.get(source, 0) + 1

        if len(selected) == n:
            break

    if len(selected) < n:
        raise ValueError(
            f"Could only select {len(selected)} of requested {n} rows "
            f"with max_per_source={max_per_source}."
        )

    return (
        work.loc[selected]
        .drop(columns=["_source_key"])
        .reset_index(drop=True)
    )


def build_annotation_set(
    contexts_path: Path,
    representative_n: int,
    targeted_n: int,
    seed: int,
    max_per_source: int,
    chunksize: int,
) -> tuple[pd.DataFrame, dict]:
    candidates = load_candidates(contexts_path, chunksize)
    candidates = one_context_per_citation(candidates, seed)

    # Targeted pool: contexts containing critique/contrast/negative-result cues.
    targeted_mask = candidates["context_sentence"].str.contains(
        TARGET_RE,
        na=False,
    )
    targeted_pool = candidates[targeted_mask].copy()

    targeted = capped_sample(
        targeted_pool,
        targeted_n,
        seed + 100,
        max_per_source,
    )

    # Representative pool excludes anything selected into targeted.
    used_ids = set(targeted["citation_id"])
    remaining = candidates[~candidates["citation_id"].isin(used_ids)].copy()

    # Keep representative portion roughly balanced across hops.
    rep_h1_n = representative_n // 2
    rep_h2_n = representative_n - rep_h1_n

    rep_h1 = capped_sample(
        remaining[remaining["hop"] == 1].copy(),
        rep_h1_n,
        seed + 200,
        max_per_source,
    )

    used_after_h1 = used_ids | set(rep_h1["citation_id"])
    remaining_h2 = remaining[
        ~remaining["citation_id"].isin(used_after_h1)
        & remaining["hop"].eq(2)
    ].copy()

    rep_h2 = capped_sample(
        remaining_h2,
        rep_h2_n,
        seed + 300,
        max_per_source,
    )

    representative = pd.concat([rep_h1, rep_h2], ignore_index=True)

    combined = pd.concat(
        [representative, targeted],
        ignore_index=True,
    )

    # Shuffle final order so annotators cannot infer sample stratum.
    combined = combined.sample(
        frac=1,
        random_state=seed + 999,
    ).reset_index(drop=True)

    combined.insert(
        0,
        "annotation_id",
        [f"ANN-{i:04d}" for i in range(1, len(combined) + 1)],
    )

    combined["label"] = ""
    combined["confidence"] = ""
    combined["reason"] = ""
    combined["rule_needed"] = ""
    combined["annotator"] = ""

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
        "annotator",
    ]

    stats = {
        "total": len(combined),
        "representative": len(representative),
        "targeted": len(targeted),
        "hop1": int((combined["hop"] == 1).sum()),
        "hop2": int((combined["hop"] == 2).sum()),
        "targeted_pool_size": len(targeted_pool),
        "unique_citation_ids": combined["citation_id"].nunique(),
        "unique_contexts": combined["context_sentence"].nunique(),
    }

    return combined[output_columns], stats


def parse_args(argv=None):
    here = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--input",
        type=Path,
        default=here / "data" / "contexts_sentences.csv",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=here / "annotation_set_600.csv",
    )
    parser.add_argument(
        "--representative",
        type=int,
        default=DEFAULT_REPRESENTATIVE,
    )
    parser.add_argument(
        "--targeted",
        type=int,
        default=DEFAULT_TARGETED,
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
    )
    parser.add_argument(
        "--max-per-source",
        type=int,
        default=DEFAULT_MAX_PER_SOURCE,
    )
    parser.add_argument(
        "--chunksize",
        type=int,
        default=DEFAULT_CHUNKSIZE,
    )

    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)

    if args.representative <= 0 or args.targeted <= 0:
        raise ValueError("Representative and targeted sample sizes must be positive.")

    contexts_path = args.input.resolve()
    output_path = args.output.resolve()

    if not contexts_path.exists():
        raise FileNotFoundError(contexts_path)

    annotation_set, stats = build_annotation_set(
        contexts_path=contexts_path,
        representative_n=args.representative,
        targeted_n=args.targeted,
        seed=args.seed,
        max_per_source=args.max_per_source,
        chunksize=args.chunksize,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    annotation_set.to_csv(output_path, index=False)

    lengths = annotation_set["context_sentence"].map(word_count)

    print(f"Input:  {contexts_path}")
    print(f"Output: {output_path}")
    print(f"Seed:   {args.seed}")
    print()
    print("Set composition:")
    print(f"  Total: {stats['total']}")
    print(f"  Representative: {stats['representative']}")
    print(f"  Targeted: {stats['targeted']}")
    print(f"  Hop 1: {stats['hop1']}")
    print(f"  Hop 2: {stats['hop2']}")
    print()
    print("Quality checks:")
    print(f"  Targeted candidate pool: {stats['targeted_pool_size']}")
    print(f"  Unique citation IDs: {stats['unique_citation_ids']}")
    print(f"  Unique context strings: {stats['unique_contexts']}")
    print(f"  Minimum context words: {int(lengths.min())}")
    print(f"  Median context words: {float(lengths.median())}")
    print(f"  Mean context words: {round(float(lengths.mean()), 2)}")
    print(f"  Contexts < 10 words: {int((lengths < 10).sum())}")
    print()
    print("Targeting information is intentionally omitted from the output CSV.")
    print("Targeting is a sampling strategy only, not a label.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
