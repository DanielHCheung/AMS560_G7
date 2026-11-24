// ============================================================
// Core Queries - Context-Aware Retraction Ancestry Tracker
// AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)
//
// Two modes as defined in the final proposal:
//   Mode 1 - Graph-only:    traversal alone, no NLP filtering
//   Mode 2 - Context-aware: traversal + citation intent filter
//
// Replace $target_doi with the DOI you want to check.
// Example: "10.1371/journal.pone.0160989"
// ============================================================


// ── Mode 1: Graph-Only Reverse-Tracing ───────────────────────────────────────
// Finds ALL retracted papers in the 2-hop citation ancestry of the target paper.
// No intent filtering - pure graph traversal.
// This is the baseline for the proposal's comparison experiment.

MATCH path = (t:Paper {doi: $target_doi})-[:CITES*1..2]->(ancestor:Paper)
WHERE ancestor.is_retracted = true
RETURN
    ancestor.doi                AS retracted_doi,
    ancestor.title              AS retracted_title,
    ancestor.retraction_severity AS severity,
    ancestor.retraction_reason  AS reason,
    ancestor.retraction_date    AS retracted_on,
    length(path)                AS hop,
    [r IN relationships(path) | r.context_sentences] AS context_chain
ORDER BY
    CASE ancestor.retraction_severity
        WHEN 'HIGH'   THEN 1
        WHEN 'MEDIUM' THEN 2
        WHEN 'LOW'    THEN 3
        ELSE 4
    END,
    hop ASC;


// ── Mode 2: Context-Aware Reverse-Tracing ────────────────────────────────────
// Same traversal as Mode 1 but filters out paths where the citing paper
// explicitly critiques the retracted work (classified_intent = 'Critique').
// A Critique citation does not propagate reliance risk.
// classified_intent is NULL until the NLP classifier populates it - NULL paths
// are kept (treated as unclassified, not as Critique).

MATCH path = (t:Paper {doi: $target_doi})-[rels:CITES*1..2]->(ancestor:Paper)
WHERE ancestor.is_retracted = true
  AND ALL(r IN relationships(path)
          WHERE r.classified_intent IS NULL
             OR r.classified_intent <> 'Critique')
RETURN
    ancestor.doi                AS retracted_doi,
    ancestor.title              AS retracted_title,
    ancestor.retraction_severity AS severity,
    ancestor.retraction_reason  AS reason,
    length(path)                AS hop,
    [r IN relationships(path) | r.classified_intent]   AS intent_chain,
    [r IN relationships(path) | r.raw_intent]          AS raw_intent_chain,
    [r IN relationships(path) | r.context_sentences]   AS context_chain
ORDER BY
    CASE ancestor.retraction_severity
        WHEN 'HIGH'   THEN 1
        WHEN 'MEDIUM' THEN 2
        WHEN 'LOW'    THEN 3
        ELSE 4
    END,
    hop ASC;


// ── Risk Score Query (uses pre-computed HAS_RETRACTED_ANCESTOR relationships) ──
// Uses HAS_RETRACTED_ANCESTOR instead of path traversal. Path traversal with
// [:CITES*1..2] matches the same ancestor multiple times when multiple intermediate
// papers lead to it, inflating the cumulative risk score. HAS_RETRACTED_ANCESTOR is
// pre-deduplicated (one row per source→ancestor pair, shortest hop wins - Phase 2).
//
// classified_intent on HAS_RETRACTED_ANCESTOR encodes intent for both path legs
// (Phase 4 logic): hop-1 = direct edge intent; hop-2 = "Critique" if EITHER edge
// is Critique, else last-edge intent. The Mode 2 filter and intent_weight are both
// applied to this single property.

MATCH (t:Paper {doi: $target_doi})-[r:HAS_RETRACTED_ANCESTOR]->(ancestor:Paper)
WHERE r.classified_intent IS NULL OR r.classified_intent <> 'Critique'
RETURN
    t.doi                        AS queried_doi,
    count(ancestor)              AS retracted_ancestors_found,
    round(sum(
        CASE ancestor.retraction_severity
            WHEN 'HIGH'   THEN 1.0
            WHEN 'MEDIUM' THEN 0.6
            WHEN 'LOW'    THEN 0.3
            ELSE 0.5
        END
        * (1.0 / r.hop)
        * CASE r.classified_intent
            WHEN 'Reliance' THEN 1.0
            WHEN 'Mention'  THEN 0.5
            ELSE 0.75
          END
    ), 3) AS cumulative_risk_score,
    collect({
        doi:      ancestor.doi,
        hop:      r.hop,
        severity: ancestor.retraction_severity,
        intent:   r.classified_intent
    }) AS retracted_chain_details;


// ── Utility: Check if a specific paper is in the graph ───────────────────────
MATCH (p:Paper {doi: $target_doi})
RETURN p.doi, p.title, p.is_retracted, p.retraction_severity;


// ── Utility: Graph stats (run after import to verify) ────────────────────────
MATCH (p:Paper)
RETURN
    count(p)                                                   AS total_papers,
    sum(CASE WHEN p.is_retracted THEN 1 ELSE 0 END)           AS retracted_papers,
    sum(CASE WHEN p.retraction_severity = 'HIGH'   THEN 1 ELSE 0 END) AS high_severity,
    sum(CASE WHEN p.retraction_severity = 'MEDIUM' THEN 1 ELSE 0 END) AS medium_severity,
    sum(CASE WHEN p.retraction_severity = 'LOW'    THEN 1 ELSE 0 END) AS low_severity;

MATCH ()-[r:CITES]->()
RETURN
    count(r)                                              AS total_edges,
    sum(CASE WHEN r.hop = 1 THEN 1 ELSE 0 END)           AS hop1_edges,
    sum(CASE WHEN r.hop = 2 THEN 1 ELSE 0 END)           AS hop2_edges,
    sum(CASE WHEN r.classified_intent IS NOT NULL THEN 1 ELSE 0 END) AS edges_with_intent;
