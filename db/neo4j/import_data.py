"""
Neo4j Import Script - Context-Aware Retraction Ancestry Tracker
AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)

Updated for large_sample_v1_1000 (1,000 retracted roots, ~1M papers, 2.35M edges).
Key changes from small_sample version:
  - Reads top_n_papers.csv instead of retraction_watch.csv
  - Handles new edge columns: citation_id, source_corpusid, cited_corpusid
  - Chunked reading for k2 (2.3M rows)
  - Contexts skipped for Neo4j - 1.84M sentences as relationship arrays would
    require ~47 min of MATCH+SET; traversal benchmark does not require them.
    Load contexts into PostgreSQL only.

Load order:
  1. top_n_papers.csv  -> Paper nodes (is_retracted=True, severity, metadata)
  2. k1_edges.csv      -> Paper nodes + CITES relationships (hop=1)
  3. k2_edges.csv      -> Paper nodes + CITES relationships (hop=2) [chunked]

Setup:
  pip install neo4j pandas
  brew services start neo4j
  cypher-shell -u neo4j -p retractgraph2026 --format plain < db/neo4j/schema.cypher
  python3 db/neo4j/import_data.py
"""

import pandas as pd
import numpy as np
import time
from pathlib import Path
from neo4j import GraphDatabase

# ── Config ────────────────────────────────────────────────────────────────────
NEO4J_URI      = "bolt://localhost:7687"
NEO4J_USER     = "neo4j"
NEO4J_PASSWORD = "retractgraph2026"
BATCH_SIZE     = 1000   # Neo4j MERGE is slower than PG - keep batches smaller
CHUNK_SIZE     = 100_000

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


def nullable_int(val):
    """Convert a scalar to int or None."""
    try:
        f = float(val)
        return None if np.isnan(f) else int(f)
    except (TypeError, ValueError):
        return None


def run_batches(session, cypher: str, rows: list):
    """Split rows into BATCH_SIZE chunks and run each as a single transaction."""
    for i in range(0, len(rows), BATCH_SIZE):
        session.run(cypher, batch=rows[i:i + BATCH_SIZE])


# ── Step 1: top_n_papers → Paper nodes (retracted roots) ─────────────────────
def load_top_n_papers(session):
    print("Loading top_n_papers.csv ...")
    t0 = time.time()

    df = pd.read_csv(DATA_DIR / "top_n_papers.csv")
    df = df.dropna(subset=["clean_doi"])
    df["clean_doi"] = df["clean_doi"].str.strip().str.lower()

    cypher = """
    UNWIND $batch AS row
    MERGE (p:Paper {doi: row.doi})
    SET p.corpusid            = row.corpusid,
        p.title               = row.title,
        p.is_retracted        = true,
        p.retraction_date     = row.retraction_date,
        p.retraction_reason   = row.retraction_reason,
        p.retraction_severity = row.severity,
        p.journal             = row.journal,
        p.subject             = row.subject
    """

    batch = []
    for _, row in df.iterrows():
        batch.append({
            "doi":              row["clean_doi"],
            "corpusid":         nullable_int(row.get("corpusid")),
            "title":            str(row["Title"])          if pd.notna(row.get("Title"))          else "",
            "retraction_date":  str(row["RetractionDate"]) if pd.notna(row.get("RetractionDate")) else None,
            "retraction_reason": str(row["Reason"])        if pd.notna(row.get("Reason"))         else None,
            "severity":         get_severity(str(row["Reason"]) if pd.notna(row.get("Reason")) else ""),
            "journal":          str(row["Journal"])        if pd.notna(row.get("Journal"))        else None,
            "subject":          str(row["Subject"])        if pd.notna(row.get("Subject"))        else None,
        })

    run_batches(session, cypher, batch)
    print(f"  {len(batch):,} retracted root papers loaded  ({time.time()-t0:.1f}s)")


# ── Steps 2 & 3: k1 / k2 edges → Paper nodes + CITES relationships ────────────
def load_edges(session, filepath: Path, hop: int):
    print(f"Loading {filepath.name} (hop={hop}) ...")
    t0 = time.time()
    total_edges = 0

    # Two-phase Cypher: first ensure Paper nodes exist, then create CITES edges.
    # Separate queries avoid per-edge MERGE overhead on nodes that already exist.
    paper_cypher = """
    UNWIND $batch AS row
    MERGE (src:Paper {doi: row.source_doi})
      ON CREATE SET src.corpusid     = row.source_corpusid,
                    src.is_retracted = false
    MERGE (cit:Paper {doi: row.cited_doi})
      ON CREATE SET cit.corpusid     = row.cited_corpusid,
                    cit.paper_id     = row.cited_paper_id,
                    cit.title        = row.cited_title,
                    cit.is_retracted = false
    """

    edge_cypher = """
    UNWIND $batch AS row
    MATCH (src:Paper {doi: row.source_doi})
    MATCH (cit:Paper {doi: row.cited_doi})
    MERGE (src)-[r:CITES]->(cit)
    SET r.hop             = row.hop,
        r.is_influential  = row.is_influential,
        r.raw_intent      = row.raw_intent,
        r.citation_id     = row.citation_id,
        r.source_corpusid = row.source_corpusid,
        r.cited_corpusid  = row.cited_corpusid,
        r.classified_intent = null,
        r.risk_score        = null
    """

    for chunk in pd.read_csv(filepath, chunksize=CHUNK_SIZE):
        chunk = chunk.dropna(subset=["cited_doi"])
        chunk["source_doi"] = chunk["source_doi"].str.strip().str.lower()
        chunk["cited_doi"]  = chunk["cited_doi"].str.strip().str.lower()

        batch = []
        for row in chunk.itertuples(index=False):
            inf = row.is_influential
            batch.append({
                "source_doi":      row.source_doi,
                "cited_doi":       row.cited_doi,
                "hop":             hop,
                "is_influential":  inf in (True, "TRUE") if inf == inf else False,
                "raw_intent":      row.intents if row.intents == row.intents else None,
                "citation_id":     nullable_int(row.citation_id),
                "source_corpusid": nullable_int(row.source_corpusid),
                "cited_corpusid":  nullable_int(row.cited_corpusid),
                "cited_paper_id":  row.cited_paper_id if row.cited_paper_id == row.cited_paper_id else None,
                "cited_title":     row.cited_title if row.cited_title == row.cited_title else "",
            })

        run_batches(session, paper_cypher, batch)
        run_batches(session, edge_cypher, batch)
        total_edges += len(batch)

    print(f"  {total_edges:,} edges loaded  ({time.time()-t0:.0f}s)")


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    print(f"Connecting to Neo4j at {NEO4J_URI} ...")
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))

    with driver.session() as session:
        t_total = time.time()

        load_top_n_papers(session)
        load_edges(session, DATA_DIR / "k1_edges.csv", hop=1)
        load_edges(session, DATA_DIR / "k2_edges.csv", hop=2)

        elapsed = time.time() - t_total
        print(f"\nAll done in {elapsed:.0f}s ({elapsed/60:.1f} min)")

        result = session.run("""
            MATCH (p:Paper) RETURN
              count(p)                                                      AS total_papers,
              sum(CASE WHEN p.is_retracted THEN 1 ELSE 0 END)             AS retracted_papers,
              sum(CASE WHEN p.retraction_severity = 'HIGH'   THEN 1 ELSE 0 END) AS high,
              sum(CASE WHEN p.retraction_severity = 'MEDIUM' THEN 1 ELSE 0 END) AS medium,
              sum(CASE WHEN p.retraction_severity = 'LOW'    THEN 1 ELSE 0 END) AS low
        """).single()
        edges = session.run("""
            MATCH ()-[r:CITES]->() RETURN
              count(r)                                        AS total_edges,
              sum(CASE WHEN r.hop = 1 THEN 1 ELSE 0 END)    AS hop1,
              sum(CASE WHEN r.hop = 2 THEN 1 ELSE 0 END)    AS hop2
        """).single()

        print(f"\n=== Graph Summary ===")
        print(f"  Total papers  : {result['total_papers']:,}")
        print(f"  Retracted     : {result['retracted_papers']:,}  (HIGH={result['high']}, MEDIUM={result['medium']}, LOW={result['low']})")
        print(f"  Hop-1 edges   : {edges['hop1']:,}")
        print(f"  Hop-2 edges   : {edges['hop2']:,}")
        print(f"  Total edges   : {edges['total_edges']:,}")

    driver.close()


if __name__ == "__main__":
    main()
