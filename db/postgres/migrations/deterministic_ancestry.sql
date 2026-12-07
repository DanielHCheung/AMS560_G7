BEGIN;

DROP MATERIALIZED VIEW retracted_ancestry;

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
    -- classified_intent = e2 intent (midâ†’retracted)
    -- via_intent        = e1 intent (sourceâ†’mid) - Mode 2 filters BOTH legs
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

CREATE INDEX idx_ancestry_source
    ON retracted_ancestry(source_doi);

CREATE INDEX idx_ancestry_source_intent
    ON retracted_ancestry(source_doi, classified_intent);

CREATE UNIQUE INDEX idx_ancestry_unique
    ON retracted_ancestry(source_doi, retracted_doi);

ANALYZE retracted_ancestry;

COMMIT;