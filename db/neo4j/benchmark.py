"""
Latency Benchmark - Context-Aware Retraction Ancestry Tracker (Neo4j)
AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)

Queries the pre-computed HAS_RETRACTED_ANCESTOR relationships (Phase 2 optimization).
Run every week to record the latency curve. Results appended to benchmark_log.csv.

Usage:
    python3 db/neo4j/benchmark.py
"""

import time
import csv
import statistics
from datetime import date
from pathlib import Path
from neo4j import GraphDatabase

NEO4J_URI      = "bolt://localhost:7687"
NEO4J_USER     = "neo4j"
NEO4J_PASSWORD = "retractgraph2026"

LOG_FILE = Path(__file__).parent / "benchmark_log.csv"
RUNS_PER_QUERY = 10                  # run each query 10x, take median

# Test DOIs - large_sample_v1_1000 (Oct 2026)
TEST_DOIS = [
    "10.1002/jcp.24162",            # 18 retracted ancestors (5 hop-1, 13 hop-2) - primary
    "10.1016/j.molcel.2009.08.017", # 17 retracted ancestors - secondary
    "10.1038/oby.2006.71",          # 0 retracted ancestors, 1254 edges - worst-case control
]

MODE1_QUERY = """
MATCH (t:Paper {doi: $doi})-[r:HAS_RETRACTED_ANCESTOR]->(ancestor:Paper)
RETURN ancestor.doi AS retracted_doi, r.hop AS hop
ORDER BY r.hop
"""

MODE2_QUERY = """
MATCH (t:Paper {doi: $doi})-[r:HAS_RETRACTED_ANCESTOR]->(ancestor:Paper)
WHERE r.classified_intent IS NULL OR r.classified_intent <> 'Critique'
RETURN ancestor.doi AS retracted_doi, r.hop AS hop, r.classified_intent AS intent
ORDER BY r.hop
"""

def time_query(session, query: str, doi: str, runs: int) -> dict:
    latencies = []
    result_count = 0
    for i in range(runs):
        t0 = time.perf_counter()
        result = session.run(query, doi=doi)
        rows = result.data()
        elapsed_ms = (time.perf_counter() - t0) * 1000
        latencies.append(elapsed_ms)
        result_count = len(rows)

    return {
        "median_ms": round(statistics.median(latencies), 2),
        "min_ms":    round(min(latencies), 2),
        "max_ms":    round(max(latencies), 2),
        "results":   result_count,
    }

def get_graph_stats(session) -> dict:
    papers = session.run(
        "MATCH (p:Paper) RETURN count(p) AS n, "
        "sum(CASE WHEN p.is_retracted THEN 1 ELSE 0 END) AS retracted"
    ).single()
    edges = session.run(
        "MATCH ()-[r:CITES]->() RETURN count(r) AS n, "
        "sum(CASE WHEN r.classified_intent IS NOT NULL THEN 1 ELSE 0 END) AS with_intent"
    ).single()
    return {
        "total_papers":   papers["n"],
        "retracted":      papers["retracted"],
        "total_edges":    edges["n"],
        "edges_w_intent": edges["with_intent"],
    }

def main():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    today = str(date.today())

    write_header = not LOG_FILE.exists()
    log_rows = []

    with driver.session() as session:
        stats = get_graph_stats(session)
        print(f"\nGraph: {stats['total_papers']:,} papers | "
              f"{stats['retracted']:,} retracted | "
              f"{stats['total_edges']:,} edges | "
              f"{stats['edges_w_intent']:,} with intent\n")

        for doi in TEST_DOIS:
            for mode, query in [("mode1_graph_only", MODE1_QUERY),
                                 ("mode2_context_aware", MODE2_QUERY)]:
                print(f"  Timing {mode} on {doi} ({RUNS_PER_QUERY} runs)...", end=" ")
                r = time_query(session, query, doi, RUNS_PER_QUERY)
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

    driver.close()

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
