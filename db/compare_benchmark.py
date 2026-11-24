"""
Neo4j vs PostgreSQL Benchmark Comparison
Context-Aware Retraction Ancestry Tracker
AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)

Reads both benchmark logs and prints a side-by-side comparison table.
Run any time after updating either benchmark_log.csv.

Usage:
    python3 db/compare_benchmark.py
"""

import pandas as pd
from pathlib import Path

NEO4J_LOG    = Path(__file__).parent / "neo4j"    / "benchmark_log.csv"
POSTGRES_LOG = Path(__file__).parent / "postgres" / "benchmark_log.csv"

# Dataset: large_sample_v1_1000 (Oct 2026)
# PostgreSQL and Neo4j were loaded from different snapshots of the same source files:
#   PostgreSQL: 1,057,824 papers | 2,153,961 edges (incl. 66,359 NaN-source edges)
#   Neo4j:      1,132,249 papers | 2,087,602 edges (earlier data snapshot, NaN edges excluded)
# Both instances agree on the 3 benchmark DOI ancestor counts (11 / 7 / 0) and on the
# 8,636 pre-computed HAS_RETRACTED_ANCESTOR / retracted_ancestry rows.
GRAPH_DESC = "PostgreSQL 1,057,824 papers | 1,000 retracted | 2,153,961 edges"

DOI_LABELS = {
    "10.1002/jcp.24162":            "11-ancestor paper",
    "10.1016/j.molcel.2009.08.017": "7-ancestor paper",
    "10.1038/oby.2006.71":          "0-ancestor, 1254-edge control",
}

# Optimized query modes (materialized view / HAS_RETRACTED_ANCESTOR)
OPTIMIZED_MODES = {
    "mode1_graph_only":    "Mode 1 (graph-only)",
    "mode2_context_aware": "Mode 2 (context-aware)",
}

# Baseline CTE modes (PostgreSQL only)
BASELINE_MODES = {
    "baseline_mode1_cte": "Baseline Mode 1 (CTE)",
    "baseline_mode2_cte": "Baseline Mode 2 (CTE)",
}


def load(path: Path, label: str) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path)
    df["db"] = label
    return df


def latest_by(df: pd.DataFrame, keys: list) -> pd.DataFrame:
    """Keep only the most recent run per group key."""
    if df.empty:
        return df
    return (
        df.sort_values("date")
          .groupby(keys, as_index=False)
          .last()
    )


def main():
    neo = latest_by(load(NEO4J_LOG, "Neo4j"), ["db", "doi", "mode"])
    pg  = latest_by(load(POSTGRES_LOG, "PostgreSQL"), ["db", "doi", "mode"])

    # ── Head-to-head comparison (optimized queries) ───────────────────────────
    print("\n" + "=" * 80)
    print("  Neo4j vs PostgreSQL - Optimized Query Latency (median ms, latest run)")
    print(f"  Graph: {GRAPH_DESC}")
    print("=" * 80)

    header = f"  {'Test case':<30} {'Mode':<22} {'Neo4j':>10} {'PostgreSQL':>12} {'Winner':>12}"
    print(header)
    print("  " + "-" * 76)

    for doi, doi_label in DOI_LABELS.items():
        for mode, mode_label in OPTIMIZED_MODES.items():
            neo_row = neo[(neo["doi"] == doi) & (neo["mode"] == mode)]
            pg_row  = pg[(pg["doi"]  == doi) & (pg["mode"] == mode)]

            neo_str = f"{neo_row.iloc[0]['median_ms']:.2f}ms" if not neo_row.empty else "N/A"
            pg_str  = f"{pg_row.iloc[0]['median_ms']:.2f}ms"  if not pg_row.empty  else "N/A"

            winner = ""
            if not neo_row.empty and not pg_row.empty:
                n_ms = neo_row.iloc[0]["median_ms"]
                p_ms = pg_row.iloc[0]["median_ms"]
                if   n_ms < p_ms * 0.9:  winner = f"Neo4j ({p_ms/n_ms:.1f}x)"
                elif p_ms < n_ms * 0.9:  winner = f"PostgreSQL ({n_ms/p_ms:.1f}x)"
                else:                     winner = "tie"

            print(f"  {doi_label:<30} {mode_label:<22} {neo_str:>10} {pg_str:>12} {winner:>12}")
        print()

    # ── PostgreSQL baseline vs optimized ─────────────────────────────────────
    if not pg.empty:
        pg_all = load(POSTGRES_LOG, "PostgreSQL").sort_values(["doi", "mode", "date"])
        if not pg_all.empty:
            print("=" * 80)
            print("  PostgreSQL optimization history (all runs):")
            print(f"  {'Date':<12} {'Test case':<30} {'Mode':<28} {'ms':>8}")
            print("  " + "-" * 76)
            all_modes = {**OPTIMIZED_MODES, **BASELINE_MODES}
            for _, row in pg_all.iterrows():
                label     = DOI_LABELS.get(row["doi"], row["doi"][:28])
                mode_str  = all_modes.get(row["mode"], row["mode"])
                print(f"  {row['date']:<12} {label:<30} {mode_str:<28} {row['median_ms']:>7.2f}ms")
            print()

    # ── Key findings summary ──────────────────────────────────────────────────
    print("=" * 80)
    print("  Key findings:")

    primary_doi = "10.1002/jcp.24162"
    control_doi = "10.1038/oby.2006.71"

    pg_all_df = load(POSTGRES_LOG, "PostgreSQL")
    if not pg_all_df.empty:
        base_m1 = pg_all_df[
            (pg_all_df["doi"] == primary_doi) &
            (pg_all_df["mode"] == "baseline_mode1_cte")
        ]["median_ms"]
        opt_m1 = pg_all_df[
            (pg_all_df["doi"] == primary_doi) &
            (pg_all_df["mode"] == "mode1_graph_only")
        ]["median_ms"]
        base_m2_ctrl = pg_all_df[
            (pg_all_df["doi"] == control_doi) &
            (pg_all_df["mode"] == "baseline_mode2_cte")
        ]["median_ms"]
        opt_m2_ctrl = pg_all_df[
            (pg_all_df["doi"] == control_doi) &
            (pg_all_df["mode"] == "mode2_context_aware")
        ]["median_ms"]

        if not base_m1.empty and not opt_m1.empty:
            bv, ov = base_m1.iloc[0], opt_m1.iloc[-1]
            print(f"  - PostgreSQL Mode 1 (11-ancestor paper):   {bv:.2f}ms → {ov:.2f}ms  ({bv/ov:.0f}x speedup)")
        if not base_m2_ctrl.empty and not opt_m2_ctrl.empty:
            bv, ov = base_m2_ctrl.iloc[0], opt_m2_ctrl.iloc[-1]
            print(f"  - PostgreSQL Mode 2 (0-ancestor control):  {bv:.2f}ms → {ov:.2f}ms  ({bv/ov:.0f}x speedup)")

    if not neo.empty:
        neo_primary = neo[(neo["doi"] == primary_doi) & (neo["mode"] == "mode1_graph_only")]
        if not neo_primary.empty:
            print(f"  - Neo4j optimized (11-ancestor paper):     {neo_primary.iloc[0]['median_ms']:.2f}ms")

    print()

if __name__ == "__main__":
    main()
