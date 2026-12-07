-- ============================================================
-- optimize.sql - PostgreSQL Optimization
-- Context-Aware Retraction Ancestry Tracker
-- AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)
--
-- Apply phases in order. Run benchmark.py after each phase
-- to record the latency improvement in benchmark_log.csv.
-- That log is your latency curve for Prof. Liu.
--
-- BASELINE (Week 2, small sample):
--   Mode 1 on 5-ancestor paper: ~33ms
--   Bottleneck: Seq scan on papers table builds a 4.4MB hash
--               of 63,533 retracted papers before the join.
--               Identified from EXPLAIN ANALYZE output.
--
-- TARGET: sub-10ms on small sample → sub-500ms on full dataset
-- ============================================================


-- ============================================================
-- PHASE 1 - Covering index on papers (Week 3)
-- ============================================================
-- PROBLEM: The final join (ancestry → papers) forces PostgreSQL
-- to do a seq scan on all 72,623 papers, hash the 63,533
-- retracted ones, then probe with 2,837 ancestry rows.
-- The seq scan alone costs 28.4ms out of 47.7ms total.
--
-- FIX: Add a covering index on papers.doi that includes all
-- columns the query needs. This allows the planner to switch
-- from a hash join (build 63k-row hash) to a nested-loop join
-- with index-only scans (2,837 fast lookups instead).
--
-- Expected improvement: ~33ms → ~5-10ms
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_papers_doi_covering
    ON papers(doi)
    INCLUDE (is_retracted, retraction_severity, title, retraction_reason, retraction_date);

-- Covering index on citation_edges so hop1/hop2 scans are index-only
CREATE INDEX IF NOT EXISTS idx_edges_source_covering
    ON citation_edges(source_doi)
    INCLUDE (cited_doi, hop, is_influential, raw_intent, classified_intent);

-- Update planner statistics after new indexes
ANALYZE papers;
ANALYZE citation_edges;

-- ── Verify Phase 1 with EXPLAIN ANALYZE ──────────────────────
-- Run this after creating the indexes to confirm the planner
-- switched from Seq Scan + Hash Join to Index Only Scan.
-- Look for "Index Only Scan" on papers instead of "Seq Scan".

EXPLAIN (ANALYZE, BUFFERS)
WITH hop1 AS (
    SELECT cited_doi, 1 AS hop
    FROM citation_edges WHERE source_doi = '10.1002/jcp.24162'
),
hop2 AS (
    SELECT e2.cited_doi, 2 AS hop
    FROM citation_edges e2
    JOIN hop1 h1 ON e2.source_doi = h1.cited_doi
),
ancestry AS (
    SELECT cited_doi, hop FROM hop1
    UNION ALL
    SELECT cited_doi, hop FROM hop2
)
SELECT a.hop, p.doi, p.retraction_severity
FROM ancestry a
JOIN papers p ON a.cited_doi = p.doi
WHERE p.is_retracted = TRUE
ORDER BY a.hop;


-- ============================================================
-- PHASE 2 - Remove CTE materialization barrier (Week 3-4)
-- ============================================================
-- PROBLEM: In PostgreSQL 12+, CTEs referenced more than once
-- are materialized by default (results stored in a temp buffer).
-- The ancestry CTE is referenced in the final join, which blocks
-- the planner from pushing the is_retracted filter down into the
-- traversal and doing one pass instead of two.
--
-- FIX: Use NOT MATERIALIZED to let the planner inline the CTEs
-- and find a better join order. This is the Phase 2 query -
-- replace the queries in benchmark.py with these versions.
--
-- Expected improvement: planner can now choose nested-loop joins
-- and avoid building the large papers hash entirely.
-- ============================================================

-- Phase 2 Mode 1 query - use NOT MATERIALIZED
EXPLAIN (ANALYZE, BUFFERS)
WITH hop1 AS NOT MATERIALIZED (
    SELECT cited_doi, 1 AS hop
    FROM citation_edges WHERE source_doi = '10.1002/jcp.24162'
),
hop2 AS NOT MATERIALIZED (
    SELECT e2.cited_doi, 2 AS hop
    FROM citation_edges e2
    JOIN hop1 h1 ON e2.source_doi = h1.cited_doi
),
ancestry AS NOT MATERIALIZED (
    SELECT cited_doi, hop FROM hop1
    UNION ALL
    SELECT cited_doi, hop FROM hop2
)
SELECT a.hop, p.doi, p.retraction_severity
FROM ancestry a
JOIN papers p ON a.cited_doi = p.doi
WHERE p.is_retracted = TRUE
ORDER BY a.hop;

-- Phase 2 Mode 2 query - use NOT MATERIALIZED
EXPLAIN (ANALYZE, BUFFERS)
WITH hop1 AS NOT MATERIALIZED (
    SELECT cited_doi, classified_intent, 1 AS hop
    FROM citation_edges
    WHERE source_doi = '10.1002/jcp.24162'
      AND (classified_intent IS NULL OR classified_intent <> 'Critique')
),
hop2 AS NOT MATERIALIZED (
    SELECT e2.cited_doi, e2.classified_intent, 2 AS hop
    FROM citation_edges e2
    JOIN hop1 h1 ON e2.source_doi = h1.cited_doi
    WHERE (e2.classified_intent IS NULL OR e2.classified_intent <> 'Critique')
),
ancestry AS NOT MATERIALIZED (
    SELECT cited_doi, classified_intent, hop FROM hop1
    UNION ALL
    SELECT cited_doi, classified_intent, hop FROM hop2
)
SELECT a.hop, p.doi, p.retraction_severity, a.classified_intent
FROM ancestry a
JOIN papers p ON a.cited_doi = p.doi
WHERE p.is_retracted = TRUE
ORDER BY a.hop;


-- ============================================================
-- PHASE 3 - Materialized ancestry view (Week 5-6)
-- ============================================================
-- PROBLEM: Even with better indexes, every query re-traverses
-- the citation graph at runtime. As the dataset grows to
-- millions of edges, this becomes the dominant cost.
--
-- FIX: Pre-compute the full 2-hop retracted ancestry for every
-- paper in the graph and store it in a materialized view.
-- The query becomes a single index lookup - sub-millisecond
-- regardless of graph size.
--
-- TRADE-OFF: View must be refreshed when new data is loaded
-- (REFRESH MATERIALIZED VIEW CONCURRENTLY retracted_ancestry).
-- Refresh time grows with dataset size, but query time does not.
--
-- This is the core optimization story for Prof. Liu:
--   "We pre-computed the ancestry and reduced query time from
--    33ms to <1ms at the cost of an upfront batch computation."
--
-- Expected improvement: ~5ms → <1ms
-- ============================================================

DROP MATERIALIZED VIEW IF EXISTS retracted_ancestry;

CREATE MATERIALIZED VIEW retracted_ancestry AS

WITH all_ancestry AS (
    -- Hop 1: direct retracted citations
    SELECT
        e.source_doi,
        p.doi                   AS retracted_doi,
        p.title                 AS retracted_title,
        p.retraction_severity   AS severity,
        p.retraction_reason     AS reason,
        p.retraction_date       AS retracted_on,
        1                       AS hop,
        NULL::TEXT              AS via_doi,
        e.raw_intent,
        e.classified_intent,
        NULL::TEXT              AS via_intent,
        e.is_influential
    FROM citation_edges e
    JOIN papers p ON e.cited_doi = p.doi
    WHERE p.is_retracted = TRUE

    UNION ALL

    -- Hop 2: indirect retracted citations (via one intermediate paper)
    -- classified_intent = e2 intent (mid→retracted)
    -- via_intent        = e1 intent (source→mid) - Mode 2 filters BOTH legs
    SELECT
        e1.source_doi,
        p.doi                   AS retracted_doi,
        p.title                 AS retracted_title,
        p.retraction_severity   AS severity,
        p.retraction_reason     AS reason,
        p.retraction_date       AS retracted_on,
        2                       AS hop,
        e1.cited_doi            AS via_doi,
        e2.raw_intent,
        e2.classified_intent,
        e1.classified_intent    AS via_intent,
        e2.is_influential
    FROM citation_edges e1
    JOIN citation_edges e2 ON e1.cited_doi = e2.source_doi
    JOIN papers p ON e2.cited_doi = p.doi
    WHERE p.is_retracted = TRUE
),
deduped AS (
    -- Keep shortest hop per (source, retracted) pair - hop-1 wins over hop-2
    SELECT *,
           ROW_NUMBER() OVER (
        PARTITION BY source_doi, retracted_doi
        ORDER BY hop ASC, via_doi ASC NULLS FIRST
        ) AS rn
    FROM all_ancestry
)
SELECT
    source_doi, retracted_doi, retracted_title, severity, reason,
    retracted_on, hop, via_doi, raw_intent, classified_intent,
    via_intent, is_influential
FROM deduped
WHERE rn = 1;

-- Index the source_doi - this is the column every query filters on
CREATE INDEX idx_ancestry_source
    ON retracted_ancestry(source_doi);

-- Composite index for Mode 2 (filter out Critique after intent labels are populated)
CREATE INDEX idx_ancestry_source_intent
    ON retracted_ancestry(source_doi, classified_intent);

-- ── Fast queries that use the materialized view ───────────────

-- Mode 1 (graph-only) - single index scan, no traversal at runtime
-- Replace benchmark.py MODE1_QUERY with this after Phase 3
EXPLAIN (ANALYZE, BUFFERS)
SELECT hop, retracted_doi, retracted_title, severity, reason, retracted_on, via_doi
FROM retracted_ancestry
WHERE source_doi = '10.1002/jcp.24162'
ORDER BY
    CASE severity WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
    hop;

-- Mode 2 (context-aware) - same index scan + intent filter on BOTH legs
-- Replace benchmark.py MODE2_QUERY with this after Phase 3
EXPLAIN (ANALYZE, BUFFERS)
SELECT hop, retracted_doi, retracted_title, severity, reason, classified_intent, via_intent, via_doi
FROM retracted_ancestry
WHERE source_doi = '10.1002/jcp.24162'
  AND (classified_intent IS NULL OR classified_intent <> 'Critique')
  AND (via_intent      IS NULL OR via_intent      <> 'Critique')
ORDER BY
    CASE severity WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
    hop;

-- Risk score query using materialized view
SELECT
    source_doi,
    COUNT(DISTINCT retracted_doi)             AS retracted_ancestors,
    ROUND(SUM(
        CASE severity
            WHEN 'HIGH'   THEN 1.0
            WHEN 'MEDIUM' THEN 0.6
            WHEN 'LOW'    THEN 0.3
            ELSE 0.5
        END * (1.0 / hop)
        * CASE classified_intent
            WHEN 'Reliance' THEN 1.0
            WHEN 'Mention'  THEN 0.5
            ELSE 0.75
          END
    )::NUMERIC, 4)                            AS cumulative_risk_score
FROM retracted_ancestry
WHERE source_doi = '10.1002/jcp.24162'
  AND source_doi != 'NaN'
  AND (classified_intent IS NULL OR classified_intent != 'Critique')
  AND (via_intent        IS NULL OR via_intent        != 'Critique')
GROUP BY source_doi;

-- ── Refresh command (run when new data is loaded) ────────────
-- (requires unique index - see Phase 6)
REFRESH MATERIALIZED VIEW retracted_ancestry;


-- ============================================================
-- PHASE 4 - CLUSTER + VACUUM (Week 6)
-- ============================================================
-- PROBLEM: Data pages on disk may not match the query access
-- pattern, causing extra I/O even when indexes exist.
--
-- FIX: Physically reorder rows on disk to match the most-used
-- index. CLUSTER is a one-time operation; re-run if new data
-- causes significant fragmentation.
--
-- VACUUM ANALYZE refreshes statistics so the planner uses
-- accurate row counts for cost estimation.
--
-- Expected improvement: 10-20% further latency reduction on
-- large datasets due to fewer disk reads.
-- ============================================================

CLUSTER citation_edges USING idx_edges_source_covering;
CLUSTER papers         USING idx_papers_doi_covering;

VACUUM ANALYZE papers;
VACUUM ANALYZE citation_edges;
VACUUM ANALYZE citation_contexts;
VACUUM ANALYZE retracted_ancestry;

-- Bump statistics target for high-cardinality columns
-- Higher = better planner estimates = better query plans
ALTER TABLE citation_edges ALTER COLUMN source_doi SET STATISTICS 500;
ALTER TABLE citation_edges ALTER COLUMN cited_doi  SET STATISTICS 500;
ALTER TABLE papers         ALTER COLUMN doi        SET STATISTICS 500;
ANALYZE citation_edges;
ANALYZE papers;


-- ============================================================
-- PHASE 5 - Intent index for Mode 2 (Week 6, after labels are loaded)
-- ============================================================
-- Apply once the NLP classifier has populated classified_intent.
-- Before this, classified_intent is NULL for all edges -
-- these indexes have no effect until data is populated.
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_edges_intent
    ON citation_edges(classified_intent)
    WHERE classified_intent IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_edges_source_intent
    ON citation_edges(source_doi, classified_intent)
    WHERE classified_intent IS NOT NULL;

ANALYZE citation_edges;


-- ============================================================
-- PHASE 6 - Unique index for REFRESH CONCURRENTLY (Week 7)
-- ============================================================
-- PROBLEM: REFRESH MATERIALIZED VIEW CONCURRENTLY requires a
-- unique index on the view. Without it, CONCURRENTLY fails and
-- REFRESH blocks all queries during the refresh window.
--
-- FIX: (source_doi, retracted_doi) is guaranteed unique by the
-- ROW_NUMBER() deduplication in the view definition (hop-1 wins).
-- Adding the unique index unlocks CONCURRENTLY, allowing queries
-- to continue against the old version while the new one builds.
--
-- Expected improvement: live data refreshes no longer block reads.
-- ============================================================

CREATE UNIQUE INDEX IF NOT EXISTS idx_ancestry_unique
    ON retracted_ancestry(source_doi, retracted_doi);

-- Use CONCURRENTLY for all future refreshes (non-blocking)
REFRESH MATERIALIZED VIEW CONCURRENTLY retracted_ancestry;


-- ============================================================
-- SUMMARY - Expected latency curve (update each week)
-- ============================================================
-- Week | Graph size      | Mode 1 latency | Optimization applied
-- -----|-----------------|----------------|---------------------
--   2  | ~9k edges       |  ~33ms         | baseline (no opt)
--   3  | ~9k edges       |  ~5-10ms       | Phase 1: covering indexes
--   4  | full dataset    |  TBD           | Phase 2: NOT MATERIALIZED
--   5  | full dataset    |  TBD           | Phase 3: materialized view
--   6  | full dataset    |  <1ms          | Phase 4: CLUSTER + VACUUM
--   7  | full dataset    |  <1ms          | Phase 5: intent index
--   7  | full dataset    |  <1ms          | Phase 6: unique index (CONCURRENTLY)
-- ============================================================
