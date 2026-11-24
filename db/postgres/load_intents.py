"""
Load classifier edge labels into citation_edges.classified_intent
Context-Aware Retraction Ancestry Tracker - AMS 560 Group 7

Input is the edge-level CSV written by nlp/predict_baseline.py
(columns: source_doi, cited_doi, classified_intent; blank = NULL).
All existing labels are cleared first, so the database reflects exactly one
prediction file. The retracted_ancestry view is refreshed afterwards.

Usage:
    python db/postgres/load_intents.py nlp/artifacts/gold_ancestry_edge_predictions.csv
"""

import argparse
import csv
import io
import os
from pathlib import Path

import psycopg2

DB_CONFIG = {
    "dbname": os.getenv("PGDATABASE", "retractgraph"),
    "user":   os.getenv("PGUSER", "meet"),
    "host":   os.getenv("PGHOST", "localhost"),
    "port":   int(os.getenv("PGPORT", "5432")),
}

VALID = {"Reliance", "Mention", "Critique"}


def read_labels(path: Path):
    rows = []
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            intent = (r["classified_intent"] or "").strip() or None
            if intent is not None and intent not in VALID:
                raise ValueError(f"Unexpected label {intent!r} for {r['source_doi']} -> {r['cited_doi']}")
            rows.append((r["source_doi"].strip().lower(), r["cited_doi"].strip().lower(), intent))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("predictions", type=Path)
    args = ap.parse_args()

    rows = read_labels(args.predictions)
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    buf.seek(0)

    conn = psycopg2.connect(**DB_CONFIG)
    with conn, conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE edge_labels (source_doi TEXT, cited_doi TEXT, intent TEXT) ON COMMIT DROP")
        cur.copy_expert("COPY edge_labels FROM STDIN WITH (FORMAT csv)", buf)
        cur.execute("UPDATE citation_edges SET classified_intent = NULL WHERE classified_intent IS NOT NULL")
        cur.execute("""
            UPDATE citation_edges e
            SET classified_intent = l.intent
            FROM edge_labels l
            WHERE e.source_doi = l.source_doi AND e.cited_doi = l.cited_doi
        """)
        matched = cur.rowcount
        cur.execute("SELECT classified_intent, count(*) FROM citation_edges "
                    "WHERE classified_intent IS NOT NULL GROUP BY 1 ORDER BY 2 DESC")
        counts = cur.fetchall()

    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY retracted_ancestry")
    conn.close()

    print(f"Prediction rows: {len(rows):,}  |  matched DB edges: {matched:,}")
    for label, n in counts:
        print(f"  {label:<9} {n:,}")
    if matched < len(rows):
        print(f"WARNING: {len(rows) - matched:,} prediction rows matched no citation_edges row")
    print("retracted_ancestry refreshed.")


if __name__ == "__main__":
    main()
