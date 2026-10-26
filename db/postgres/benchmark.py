"""
Latency Benchmark - Context-Aware Retraction Ancestry Tracker (PostgreSQL)
AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)

Run every week to record query latency.
Results appended to benchmark_log.csv - this is your latency curve for Prof. Liu.
Compare results with db/neo4j/benchmark_log.csv for the DB comparison story.

Usage:
    python benchmark.py
"""

import time
import csv
import statistics
import argparse
from datetime import date
from pathlib import Path
import psycopg2

DB_CONFIG = {
    "dbname": "retractgraph",
    "user":   "meet",
    "host":   "localhost",
    "port":   5432,
}

LOG_FILE       = Path(__file__).parent / "benchmark_log.csv"
RUNS_PER_QUERY = 10

# Updated for large_sample_v1_1000 (Oct 2026)
# Old DOIs (small_sample_10): 10.1371/journal.pone.0319898, 10.1177/1559325820949797
TEST_DOIS = [
    "10.1002/jcp.24162",            # 5 hop-1 + 13 hop-2 = 18 retracted ancestors (primary)
    "10.1016/j.molcel.2009.08.017", # 3 hop-1 retracted ancestors (secondary)
    "10.1038/oby.2006.71",          # 0 retracted ancestors, 1254 edges (control/stress)
]

# ── Optimized queries (Phase 3+) - single index scan on retracted_ancestry ───
MODE1_QUERY = """
SELECT hop, retracted_doi, retracted_title, severity, reason, retracted_on, via_doi
FROM retracted_ancestry
WHERE source_doi = %s
ORDER BY
    CASE severity WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
    hop;
"""

MODE2_QUERY = """
SELECT hop, retracted_doi, retracted_title, severity, reason,
       classified_intent, via_intent, via_doi
FROM retracted_ancestry
WHERE source_doi = %s
  AND (classified_intent IS NULL OR classified_intent <> 'Critique')
  AND (via_intent      IS NULL OR via_intent      <> 'Critique')
ORDER BY
    CASE severity WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
    hop;
"""

# ── Baseline queries (pre-Phase-3) - raw 2-hop CTE traversal ─────────────────
BASELINE_MODE1_QUERY = """
WITH hop1 AS NOT MATERIALIZED (
    SELECT cited_doi, 1 AS hop, raw_intent, classified_intent, is_influential,
           NULL::TEXT AS via_doi
    FROM citation_edges WHERE source_doi = %s
),
hop2 AS NOT MATERIALIZED (
    SELECT e2.cited_doi, 2 AS hop, e2.raw_intent, e2.classified_intent, e2.is_influential,
           h1.cited_doi AS via_doi
    FROM citation_edges e2 JOIN hop1 h1 ON e2.source_doi = h1.cited_doi
),
ancestry AS NOT MATERIALIZED (
    SELECT * FROM hop1 UNION ALL SELECT * FROM hop2
)
SELECT a.hop, p.doi AS retracted_doi, p.title AS retracted_title,
       p.retraction_severity AS severity, p.retraction_reason AS reason,
       p.retraction_date AS retracted_on, a.via_doi
FROM ancestry a
JOIN papers p ON a.cited_doi = p.doi
WHERE p.is_retracted = TRUE
ORDER BY
    CASE p.retraction_severity WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
    a.hop;
"""

BASELINE_MODE2_QUERY = """
WITH hop1 AS NOT MATERIALIZED (
    SELECT cited_doi, 1 AS hop, classified_intent, NULL::TEXT AS via_doi,
           NULL::TEXT AS via_intent
    FROM citation_edges
    WHERE source_doi = %s
      AND (classified_intent IS NULL OR classified_intent <> 'Critique')
),
hop2 AS NOT MATERIALIZED (
    SELECT e2.cited_doi, 2 AS hop, e2.classified_intent, h1.cited_doi AS via_doi,
           h1.classified_intent AS via_intent
    FROM citation_edges e2 JOIN hop1 h1 ON e2.source_doi = h1.cited_doi
    WHERE (e2.classified_intent IS NULL OR e2.classified_intent <> 'Critique')
),
ancestry AS NOT MATERIALIZED (
    SELECT * FROM hop1 UNION ALL SELECT * FROM hop2
)
SELECT a.hop, p.doi AS retracted_doi, p.title AS retracted_title,
       p.retraction_severity AS severity, p.retraction_reason AS reason,
       a.classified_intent, a.via_intent, a.via_doi
FROM ancestry a
JOIN papers p ON a.cited_doi = p.doi
WHERE p.is_retracted = TRUE
ORDER BY
    CASE p.retraction_severity WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
    a.hop;
"""

def time_query(conn, query: str, doi: str, runs: int) -> dict:
    latencies = []
    result_count = 0
    for _ in range(runs):
        with conn.cursor() as cur:
            t0 = time.perf_counter()
            cur.execute(query, (doi,))
            rows = cur.fetchall()
            elapsed_ms = (time.perf_counter() - t0) * 1000
        latencies.append(elapsed_ms)
        result_count = len(rows)
    return {
        "median_ms": round(statistics.median(latencies), 2),
        "min_ms":    round(min(latencies), 2),
        "max_ms":    round(max(latencies), 2),
        "results":   result_count,
    }

def get_graph_stats(conn) -> dict:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                (SELECT count(*) FROM papers)                              AS total_papers,
                (SELECT count(*) FROM papers WHERE is_retracted = TRUE)    AS retracted,
                (SELECT count(*) FROM citation_edges)                      AS total_edges,
                (SELECT count(*) FROM citation_edges
                 WHERE classified_intent IS NOT NULL)                      AS edges_w_intent
        """)
        r = cur.fetchone()
    return {
        "total_papers":   r[0],
        "retracted":      r[1],
        "total_edges":    r[2],
        "edges_w_intent": r[3],
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true",
                        help="Use raw CTE queries (before materialized view). "
                             "Run this BEFORE applying Phase 3 in optimize.sql.")
    args = parser.parse_args()

    conn  = psycopg2.connect(**DB_CONFIG)
    today = str(date.today())

    if args.baseline:
        query_pairs = [
            ("baseline_mode1_cte",   BASELINE_MODE1_QUERY),
            ("baseline_mode2_cte",   BASELINE_MODE2_QUERY),
        ]
        print("Mode: BASELINE (raw CTE traversal, no materialized view)")
    else:
        query_pairs = [
            ("mode1_graph_only",     MODE1_QUERY),
            ("mode2_context_aware",  MODE2_QUERY),
        ]
        print("Mode: OPTIMIZED (materialized view)")

    write_header = not LOG_FILE.exists()
    log_rows = []

    stats = get_graph_stats(conn)
    print(f"\nGraph: {stats['total_papers']:,} papers | "
          f"{stats['retracted']:,} retracted | "
          f"{stats['total_edges']:,} edges | "
          f"{stats['edges_w_intent']:,} with intent\n")

    for doi in TEST_DOIS:
        for mode, query in query_pairs:
            print(f"  Timing {mode} on {doi} ({RUNS_PER_QUERY} runs)...", end=" ", flush=True)
            r = time_query(conn, query, doi, RUNS_PER_QUERY)
            print(f"median={r['median_ms']}ms  results={r['results']}")
            log_rows.append({
                "date":           today,
                "doi":            doi,
                "mode":           mode,
                "median_ms":      r["median_ms"],
                "min_ms":         r["min_ms"],
                "max_ms":         r["max_ms"],
                "results_found":  r["results"],
                "total_papers":   stats["total_papers"],
                "total_edges":    stats["total_edges"],
                "edges_w_intent": stats["edges_w_intent"],
            })

    conn.close()

    fieldnames = ["date", "doi", "mode", "median_ms", "min_ms", "max_ms",
                  "results_found", "total_papers", "total_edges", "edges_w_intent"]
    with open(LOG_FILE, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerows(log_rows)

    print(f"\nResults appended to {LOG_FILE}")

if __name__ == "__main__":
    main()
