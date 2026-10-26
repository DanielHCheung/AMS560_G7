"""
PostgreSQL Import Script - Context-Aware Retraction Ancestry Tracker
AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)

Updated for large_sample_v1_1000 (1,000 retracted roots, ~1M papers, 2.35M edges).
Key changes from small_sample version:
  - Reads top_n_papers.csv instead of retraction_watch.csv
  - Handles new edge columns: citation_id, source_corpusid, cited_corpusid
  - Chunked reading for k2 (2.3M rows) and contexts (1.84M rows)
  - Vectorized tuple building - no row-by-row Python iteration

Load order:
  1. top_n_papers.csv   -> papers (is_retracted=True, severity, retraction metadata)
  2. k1_edges.csv       -> papers stubs + citation_edges (hop=1)
  3. k2_edges.csv       -> papers stubs + citation_edges (hop=2)  [chunked]
  4. contexts_sentences.csv -> citation_contexts                   [chunked]

Setup:
  pip install psycopg2-binary pandas
  psql -U meet -d postgres -c "CREATE DATABASE retractgraph;"
  psql -U meet -d retractgraph -f db/postgres/schema.sql
  python3 db/postgres/import_data.py
"""

import pandas as pd
import numpy as np
import time
from pathlib import Path
import psycopg2
from psycopg2.extras import execute_values

# ── Config ────────────────────────────────────────────────────────────────────
DB_CONFIG = {
    "dbname":   "retractgraph",
    "user":     "meet",
    "host":     "localhost",
    "port":     5432,
}
BATCH_SIZE  = 5000   # rows per execute_values call
CHUNK_SIZE  = 100_000  # rows per pd.read_csv chunk for large files

DATA_DIR = Path(__file__).parent.parent.parent / "data" / "large_sample_v1_1000"

# ── Helpers ───────────────────────────────────────────────────────────────────
def get_severity(reason: str) -> str:
    if not reason or pd.isna(reason):
        return "UNKNOWN"
    r = reason.lower()
    if any(x in r for x in ["fabricat", "falsif", "paper mill", "compromised peer review"]):
        return "HIGH"
    if any(x in r for x in ["plagiarism", "duplication of/in article", "duplication of/in image"]):
        return "MEDIUM"
    if any(x in r for x in ["error in data", "error in image", "error in text", "error in analysis"]):
        return "LOW"
    return "MEDIUM"


def to_nullable_bigint(series) -> list:
    """Convert a pandas Series to list of Python int or None (for BIGINT columns)."""
    floats = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    return [None if np.isnan(x) else int(x) for x in floats]


def to_bool_list(series) -> list:
    """Convert is_influential column (TRUE/FALSE strings or bool) to Python bool list."""
    return series.map({"TRUE": True, "FALSE": False, True: True, False: False}).fillna(False).tolist()


def clean_text(series) -> list:
    """Return list of str or None (converts NaN to None)."""
    return [None if pd.isna(x) else str(x) for x in series]


# ── Step 1: top_n_papers → papers table (retracted roots) ────────────────────
def load_top_n_papers(conn):
    print("Loading top_n_papers.csv ...")
    t0 = time.time()

    df = pd.read_csv(DATA_DIR / "top_n_papers.csv")
    df = df.dropna(subset=["clean_doi"])
    df["clean_doi"] = df["clean_doi"].str.strip().str.lower()

    # Deduplicate by clean_doi - keep most-severe retraction
    severity_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "UNKNOWN": 3}
    best = {}
    for _, row in df.iterrows():
        doi = row["clean_doi"]
        sev = get_severity(str(row["Reason"]) if pd.notna(row.get("Reason")) else "")
        if doi not in best or severity_rank[sev] < severity_rank[best[doi][4]]:
            best[doi] = (
                doi,
                None,                                                          # paper_id
                int(row["corpusid"]) if pd.notna(row.get("corpusid")) else None,  # corpusid
                str(row["Title"]) if pd.notna(row.get("Title")) else "",       # title
                sev,                                                           # severity (used for rank check)
                True,                                                          # is_retracted
                str(row["RetractionDate"]) if pd.notna(row.get("RetractionDate")) else None,
                str(row["Reason"]) if pd.notna(row.get("Reason")) else None,
                sev,
                str(row["Journal"]) if pd.notna(row.get("Journal")) else None,
                str(row["Subject"]) if pd.notna(row.get("Subject")) else None,
            )

    rows = [
        (doi, pid, corpusid, title, is_ret, ret_date, reason, sev, journal, subject)
        for doi, pid, corpusid, title, _sev_rank, is_ret, ret_date, reason, sev, journal, subject
        in best.values()
    ]

    with conn.cursor() as cur:
        execute_values(cur, """
            INSERT INTO papers
                (doi, paper_id, corpusid, title, is_retracted,
                 retraction_date, retraction_reason, retraction_severity, journal, subject)
            VALUES %s
            ON CONFLICT (doi) DO UPDATE SET
                corpusid           = EXCLUDED.corpusid,
                is_retracted       = EXCLUDED.is_retracted,
                retraction_date    = EXCLUDED.retraction_date,
                retraction_reason  = EXCLUDED.retraction_reason,
                retraction_severity = EXCLUDED.retraction_severity,
                journal            = EXCLUDED.journal,
                subject            = EXCLUDED.subject
        """, rows, page_size=BATCH_SIZE)
    conn.commit()
    print(f"  {len(rows):,} retracted root papers loaded  ({time.time()-t0:.1f}s)")


# ── Steps 2 & 3: k1 / k2 edges → paper stubs + citation_edges ────────────────
def load_edges(conn, filepath: Path, hop: int):
    print(f"Loading {filepath.name} (hop={hop}) ...")
    t0 = time.time()
    total_papers = 0
    total_edges  = 0

    with conn.cursor() as cur:
        for chunk in pd.read_csv(filepath, chunksize=CHUNK_SIZE):
            chunk = chunk.dropna(subset=["cited_doi"])
            chunk["source_doi"] = chunk["source_doi"].str.strip().str.lower()
            chunk["cited_doi"]  = chunk["cited_doi"].str.strip().str.lower()

            # ── Paper stubs (source side) ──────────────────────────────────────
            src = (
                chunk[["source_doi", "source_corpusid"]]
                .drop_duplicates("source_doi")
                .rename(columns={"source_doi": "doi", "source_corpusid": "corpusid"})
            )
            src_rows = list(zip(
                src["doi"].tolist(),
                to_nullable_bigint(src["corpusid"]),
            ))

            # ── Paper stubs (cited side - includes title) ─────────────────────
            cit = (
                chunk[["cited_doi", "cited_paper_id", "cited_title", "cited_corpusid"]]
                .drop_duplicates("cited_doi")
            )
            cit_rows = list(zip(
                cit["cited_doi"].tolist(),
                to_nullable_bigint(cit["cited_corpusid"]),
                clean_text(cit["cited_paper_id"]),
                clean_text(cit["cited_title"]),
            ))

            execute_values(cur, """
                INSERT INTO papers (doi, corpusid, is_retracted)
                VALUES %s
                ON CONFLICT (doi) DO NOTHING
            """, [(d, c, False) for d, c in src_rows], page_size=BATCH_SIZE)

            execute_values(cur, """
                INSERT INTO papers (doi, corpusid, paper_id, title, is_retracted)
                VALUES %s
                ON CONFLICT (doi) DO NOTHING
            """, [(d, c, pid, t, False) for d, c, pid, t in cit_rows], page_size=BATCH_SIZE)

            total_papers += len(src_rows) + len(cit_rows)

            # ── Citation edges ─────────────────────────────────────────────────
            edge_rows = list(zip(
                chunk["source_doi"].tolist(),
                chunk["cited_doi"].tolist(),
                [hop] * len(chunk),
                to_bool_list(chunk["is_influential"]),
                clean_text(chunk["intents"]),
                [None] * len(chunk),   # classified_intent - populated by NLP classifier
                [None] * len(chunk),   # risk_score - populated by scoring component
                to_nullable_bigint(chunk["citation_id"]),
                to_nullable_bigint(chunk["source_corpusid"]),
                to_nullable_bigint(chunk["cited_corpusid"]),
            ))

            execute_values(cur, """
                INSERT INTO citation_edges
                    (source_doi, cited_doi, hop, is_influential, raw_intent,
                     classified_intent, risk_score,
                     citation_id, source_corpusid, cited_corpusid)
                VALUES %s
                ON CONFLICT (source_doi, cited_doi) DO NOTHING
            """, edge_rows, page_size=BATCH_SIZE)

            total_edges += len(edge_rows)
            conn.commit()

    elapsed = time.time() - t0
    print(f"  {total_edges:,} edges | ~{total_papers:,} paper stubs  ({elapsed:.0f}s)")


# ── Step 4: contexts_sentences → citation_contexts table ─────────────────────
def load_contexts(conn):
    print("Loading contexts_sentences.csv ...")
    t0 = time.time()
    total = 0

    with conn.cursor() as cur:
        for chunk in pd.read_csv(DATA_DIR / "contexts_sentences.csv", chunksize=CHUNK_SIZE):
            chunk = chunk.dropna(subset=["cited_doi", "context_sentence"])
            chunk["source_doi"] = chunk["source_doi"].str.strip().str.lower()
            chunk["cited_doi"]  = chunk["cited_doi"].str.strip().str.lower()

            rows = list(zip(
                chunk["source_doi"].tolist(),
                chunk["cited_doi"].tolist(),
                chunk["context_sentence"].tolist(),
                to_nullable_bigint(chunk["citation_id"]),
            ))

            execute_values(cur, """
                INSERT INTO citation_contexts (source_doi, cited_doi, context_sentence, citation_id)
                VALUES %s
            """, rows, page_size=BATCH_SIZE)
            total += len(rows)
            conn.commit()

    print(f"  {total:,} context sentences loaded  ({time.time()-t0:.0f}s)")


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    print(f"Connecting to PostgreSQL ({DB_CONFIG['dbname']}) ...")
    conn = psycopg2.connect(**DB_CONFIG)
    t_total = time.time()

    load_top_n_papers(conn)
    load_edges(conn, DATA_DIR / "k1_edges.csv", hop=1)
    load_edges(conn, DATA_DIR / "k2_edges.csv", hop=2)
    load_contexts(conn)

    elapsed = time.time() - t_total
    print(f"\nAll done in {elapsed:.0f}s ({elapsed/60:.1f} min)")

    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                (SELECT count(*) FROM papers)                           AS total_papers,
                (SELECT count(*) FROM papers WHERE is_retracted = TRUE) AS retracted,
                (SELECT count(*) FROM citation_edges)                   AS total_edges,
                (SELECT count(*) FROM citation_edges WHERE hop = 1)     AS hop1_edges,
                (SELECT count(*) FROM citation_edges WHERE hop = 2)     AS hop2_edges,
                (SELECT count(*) FROM citation_contexts)                AS total_contexts
        """)
        r = cur.fetchone()
    print(f"\n=== Database Summary ===")
    print(f"  Total papers   : {r[0]:,}")
    print(f"  Retracted      : {r[1]:,}")
    print(f"  Hop-1 edges    : {r[3]:,}")
    print(f"  Hop-2 edges    : {r[4]:,}")
    print(f"  Total edges    : {r[2]:,}")
    print(f"  Context rows   : {r[5]:,}")

    conn.close()


if __name__ == "__main__":
    main()
