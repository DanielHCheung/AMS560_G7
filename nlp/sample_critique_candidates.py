#!/usr/bin/env python3
"""Make blind annotation worksheets for a new AMS 560 Critique pilot.

Reads the populated local PostgreSQL citation_contexts and papers tables.
Uses keyword heuristics *only to find candidate examples*, never as labels.
Excludes citation pairs that appear in the original 600-item gold set.
Generates independent blank worksheets and an internal sampling manifest.

Dependencies: pandas, psycopg2-binary.
Example:
  python nlp/sample_critique_candidates.py --explicit 250 --hard 100 --random 50
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import pandas as pd
import psycopg2
from psycopg2.extras import RealDictCursor

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GOLD = ROOT / "annotation" / "gold_set_600.csv"
DEFAULT_OUTPUT_DIR = ROOT / "nlp" / "data" / "critique_v2"

# Recall-biased search expressions. They are not classification rules.
EXPLICIT = (
    r"contrary to|in contrast to|contradict|inconsistent with|"
    r"failed to replicate|fail(ed)? to reproduce|could not replicate|"
    r"did not reproduce|not supported by|could not confirm|"
    r"challeng(e|es|ed|ing)|discrepanc(y|ies)|disagree|"
    r"conflict(s|ed|ing)? with|at odds with|refut(e|ed|ing)|"
    r"unlike (the )?(results|findings|report)|"
    r"differ(s|ed|ing)? from (those|the results|the findings)"
)
HARD = (
    r"however|although|whereas|despite|\mbut\M|"
    r"unlike|limitations?|in contrast|previous studies|"
    r"not consistent|on the other hand|nevertheless|compared with"
)


def clean_doi(value: object) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip().lower()


def existing_pairs(gold_path: Path) -> set[tuple[str, str]]:
    if not gold_path.exists():
        raise FileNotFoundError(f"Original gold CSV not found: {gold_path}")
    gold = pd.read_csv(gold_path, dtype={"citation_id": "string"})
    for col in ("source_doi", "cited_doi"):
        if col not in gold:
            raise ValueError(f"Missing {col} in gold CSV")
    return {
        (clean_doi(a), clean_doi(b))
        for a, b in zip(gold["source_doi"], gold["cited_doi"])
    }


def fetch_pool(connection, *, bucket: str, limit: int, percent: int, seed: str):
    filters = {
        "explicit": "c.context_sentence ~* %s",
        "hard": "c.context_sentence ~* %s AND NOT (c.context_sentence ~* %s)",
        "random": "TRUE",
    }
    if bucket not in filters:
        raise ValueError(f"Unknown bucket: {bucket}")

    # TABLESAMPLE is only a candidate-discovery strategy. The resulting set is
    # deliberately enriched and MUST NOT be called a representative population sample.
    sql = f"""
        SELECT c.id AS db_context_id,
               c.citation_id,
               c.source_doi,
               c.cited_doi,
               COALESCE(p.title, '') AS cited_title,
               c.context_sentence
        FROM citation_contexts AS c TABLESAMPLE SYSTEM ({percent}) REPEATABLE (560)
        JOIN papers AS p ON p.doi = c.cited_doi
        WHERE CHAR_LENGTH(c.context_sentence) BETWEEN 65 AND 1600
          AND c.source_doi <> c.cited_doi
          AND {filters[bucket]}
        ORDER BY md5(c.id::text || %s)
        LIMIT %s
    """
    params = []
    if bucket == "explicit":
        params = [EXPLICIT]
    elif bucket == "hard":
        params = [HARD, EXPLICIT]
    params.extend([seed + bucket, limit])
    with connection.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--explicit", type=int, default=250,
                        help="Rows containing potential direct critique cues")
    parser.add_argument("--hard", type=int, default=100,
                        help="Contrast/negation hard negatives")
    parser.add_argument("--random", type=int, default=50,
                        help="Unfiltered control contexts")
    parser.add_argument("--sample-percent", type=int, default=70,
                        help="PostgreSQL SYSTEM TABLESAMPLE percentage (1..100)")
    parser.add_argument("--seed", default="560-critique-v2")
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    if not 1 <= args.sample_percent <= 100:
        parser.error("--sample-percent must be 1..100")
    if any(n < 0 for n in (args.explicit, args.hard, args.random)):
        parser.error("Candidate counts must be nonnegative")

    blocked = existing_pairs(args.gold)
    seen = set(blocked)
    selected = []

    conn = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "55432")),
        dbname=os.getenv("PGDATABASE", "retractgraph"),
        user=os.getenv("PGUSER", "meet"),
        password=os.getenv("PGPASSWORD", ""),
    )
    try:
        for bucket, count in (
            ("explicit", args.explicit),
            ("hard", args.hard),
            ("random", args.random),
        ):
            if count == 0:
                continue
            # Fetch extra rows to account for exclusion of original gold and
            # multiple contexts from a single citation edge.
            # Wider scan for rare explicit cues; smaller reproducible block
            # samples for common hard-negative and random control sentences.
            bucket_percent = (
                args.sample_percent if bucket == "explicit"
                else min(args.sample_percent, 15) if bucket == "hard"
                else min(args.sample_percent, 2)
            )
            pool = fetch_pool(
                conn,
                bucket=bucket,
                limit=max(count * 8, 500),
                percent=bucket_percent,
                seed=args.seed,
            )
            accepted = 0
            for row in pool:
                pair = (clean_doi(row["source_doi"]), clean_doi(row["cited_doi"]))
                if not all(pair) or pair in seen:
                    continue
                seen.add(pair)
                row["sampling_bucket"] = bucket
                selected.append(row)
                accepted += 1
                if accepted >= count:
                    break
            print(f"{bucket}: requested {count}, selected {accepted} unique new citation pairs")
            if accepted < count:
                print(f"WARNING: Short by {count - accepted} rows in {bucket} bucket. "
                      "Try --sample-percent 100 or less restrictive quotas.")
    finally:
        conn.close()

    if not selected:
        raise RuntimeError("No candidates returned. Check database connection and query filters.")

    args.out.mkdir(parents=True, exist_ok=True)
    meta = pd.DataFrame(selected)
    meta.insert(0, "candidate_id", [f"NEW-{i:05d}" for i in range(1, len(meta) + 1)])
    meta["cited_title"] = meta["cited_title"].fillna("")

    # Don't expose sampling heuristics or anything resembling a predicted label
    # to annotators, to reduce confirmation bias.
    worksheet_cols = [
        "candidate_id", "citation_id", "source_doi", "cited_doi",
        "cited_title", "context_sentence",
    ]
    worksheet = meta[worksheet_cols].copy()
    worksheet["label"] = ""
    worksheet["confidence"] = ""
    worksheet["reason"] = ""

    for reviewer in ("MR", "MT"):
        worksheet.to_csv(args.out / f"critique_candidates_{reviewer}.csv", index=False)
    meta.to_csv(args.out / "candidate_sampling_manifest.csv", index=False)

    print(f"\nCreated {len(worksheet)} candidates in: {args.out}")
    print("Worksheets: critique_candidates_MR.csv, critique_candidates_MT.csv")
    print("Sampling provenance (not for annotators): candidate_sampling_manifest.csv")
    print(f"Cited title available for {(meta['cited_title'].str.strip() != '').sum()} / {len(meta)} rows")
    print("IMPORTANT: Only annotator labels count; sampling keywords are not ground truth.")
    print("IMPORTANT: Keep all new labels separate from the previously opened 150-row holdout.")


if __name__ == "__main__":
    main()

