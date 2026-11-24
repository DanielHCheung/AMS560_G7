-- ============================================================
-- Core Queries - Context-Aware Retraction Ancestry Tracker
-- AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)
--
-- Two modes as defined in the final proposal:
--   Mode 1 - Graph-only:    2-hop traversal, no NLP filtering
--   Mode 2 - Context-aware: 2-hop traversal + citation intent filter
--
-- Replace $1 / :target_doi with the DOI you want to check.
-- ============================================================


-- ── Mode 1: Graph-Only Reverse-Tracing ───────────────────────────────────────
-- Finds ALL retracted papers in the 2-hop citation ancestry of a target paper.
-- No intent filtering - pure graph traversal.
-- Baseline for the proposal's comparison experiment.

WITH hop1 AS NOT MATERIALIZED (
    SELECT
        e.cited_doi,
        e.is_influential,
        e.raw_intent,
        e.classified_intent,
        1 AS hop
    FROM citation_edges e
    WHERE e.source_doi = :target_doi
),
hop2 AS NOT MATERIALIZED (
    SELECT
        e2.cited_doi,
        e2.is_influential,
        e2.raw_intent,
        e2.classified_intent,
        2                AS hop,
        h1.cited_doi     AS via_doi
    FROM citation_edges e2
    JOIN hop1 h1 ON e2.source_doi = h1.cited_doi
),
ancestry AS NOT MATERIALIZED (
    SELECT cited_doi, hop, is_influential, raw_intent, classified_intent, NULL::TEXT AS via_doi
    FROM hop1
    UNION ALL
    SELECT cited_doi, hop, is_influential, raw_intent, classified_intent, via_doi
    FROM hop2
)
SELECT
    a.hop,
    p.doi                   AS retracted_doi,
    p.title                 AS retracted_title,
    p.retraction_severity   AS severity,
    p.retraction_reason     AS reason,
    p.retraction_date       AS retracted_on,
    a.via_doi,
    a.raw_intent
FROM ancestry a
JOIN papers p ON a.cited_doi = p.doi
WHERE p.is_retracted = TRUE
ORDER BY
    CASE p.retraction_severity
        WHEN 'HIGH'   THEN 1
        WHEN 'MEDIUM' THEN 2
        WHEN 'LOW'    THEN 3
        ELSE 4
    END,
    a.hop;


-- ── Mode 2: Context-Aware Reverse-Tracing ────────────────────────────────────
-- Same traversal as Mode 1 but excludes paths where classified_intent = 'Critique'.
-- A Critique citation does not propagate reliance risk.
-- NULL classified_intent = unclassified (kept - not treated as Critique).

WITH hop1 AS NOT MATERIALIZED (
    SELECT
        e.cited_doi,
        e.is_influential,
        e.raw_intent,
        e.classified_intent,
        1 AS hop
    FROM citation_edges e
    WHERE e.source_doi = :target_doi
      AND (e.classified_intent IS NULL OR e.classified_intent <> 'Critique')
),
hop2 AS NOT MATERIALIZED (
    SELECT
        e2.cited_doi,
        e2.is_influential,
        e2.raw_intent,
        e2.classified_intent,
        2                AS hop,
        h1.cited_doi     AS via_doi
    FROM citation_edges e2
    JOIN hop1 h1 ON e2.source_doi = h1.cited_doi
    WHERE (e2.classified_intent IS NULL OR e2.classified_intent <> 'Critique')
),
ancestry AS NOT MATERIALIZED (
    SELECT cited_doi, hop, is_influential, raw_intent, classified_intent, NULL::TEXT AS via_doi
    FROM hop1
    UNION ALL
    SELECT cited_doi, hop, is_influential, raw_intent, classified_intent, via_doi
    FROM hop2
)
SELECT
    a.hop,
    p.doi                   AS retracted_doi,
    p.title                 AS retracted_title,
    p.retraction_severity   AS severity,
    p.retraction_reason     AS reason,
    a.classified_intent     AS intent,
    a.via_doi
FROM ancestry a
JOIN papers p ON a.cited_doi = p.doi
WHERE p.is_retracted = TRUE
ORDER BY
    CASE p.retraction_severity
        WHEN 'HIGH'   THEN 1
        WHEN 'MEDIUM' THEN 2
        WHEN 'LOW'    THEN 3
        ELSE 4
    END,
    a.hop;


-- ── Risk Score Query (after classified_intent is populated) ──────────────────
-- DISTINCT ON deduplicates ancestors reachable via multiple paths: without dedup,
-- an ancestor reachable through 4 intermediaries produces 4 rows and inflates the
-- SUM 4x. This CTE-based query is for reference/development; use the materialized
-- view query in optimize.sql for production. The two may differ by a small margin
-- when multiple hop-2 paths carry different classified_intent values (non-deterministic
-- tiebreaking differs between DISTINCT ON and the matview's ROW_NUMBER).
WITH hop1 AS NOT MATERIALIZED (
    SELECT cited_doi, classified_intent, 1 AS hop
    FROM citation_edges
    WHERE source_doi = :target_doi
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
),
deduped AS NOT MATERIALIZED (
    SELECT DISTINCT ON (a.cited_doi)
           a.cited_doi, a.classified_intent, a.hop
    FROM ancestry a
    ORDER BY a.cited_doi, a.hop ASC
)
SELECT
    COUNT(*)                                                        AS retracted_ancestors,
    ROUND(SUM(
        CASE p.retraction_severity
            WHEN 'HIGH'   THEN 1.0
            WHEN 'MEDIUM' THEN 0.6
            WHEN 'LOW'    THEN 0.3
            ELSE 0.5
        END
        * (1.0 / d.hop)
        * CASE d.classified_intent
            WHEN 'Reliance' THEN 1.0
            WHEN 'Mention'  THEN 0.5
            ELSE 0.75
          END
    )::NUMERIC, 4)                                                  AS cumulative_risk_score
FROM deduped d
JOIN papers p ON d.cited_doi = p.doi
WHERE p.is_retracted = TRUE;


-- ── Utility: graph stats ──────────────────────────────────────────────────────
SELECT
    (SELECT count(*) FROM papers)                             AS total_papers,
    (SELECT count(*) FROM papers WHERE is_retracted = TRUE)   AS retracted,
    (SELECT count(*) FROM citation_edges)                     AS total_edges,
    (SELECT count(*) FROM citation_edges WHERE hop = 1)       AS hop1_edges,
    (SELECT count(*) FROM citation_edges WHERE hop = 2)       AS hop2_edges,
    (SELECT count(*) FROM citation_contexts)                  AS context_sentences,
    (SELECT count(*) FROM citation_edges
     WHERE classified_intent IS NOT NULL)                     AS edges_with_intent;
