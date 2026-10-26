// ============================================================
// optimize.cypher - Neo4j Optimization
// Context-Aware Retraction Ancestry Tracker
// AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)
//
// Apply phases in order. Run benchmark.py after each phase
// to record the latency improvement in benchmark_log.csv.
//
// BASELINE (Week 2, small sample):
//   Mode 1 (5-ancestor paper): ~6.32ms | 5,753 DbHits
//   Mode 2 (5-ancestor paper): ~10.93ms | 8,602 DbHits
//
// Bottleneck: variable-length path [:CITES*1..2] expands ALL
// ~2,837 reachable papers at runtime, checks is_retracted on
// every node, and reads relationship properties for Mode 2.
//
// TARGET: sub-1ms via pre-computed ancestry relationships
// ============================================================


// ============================================================
// PHASE 1 - Explicit 2-step query (Week 3)
// ============================================================
// PROBLEM: [:CITES*1..2] asks Neo4j to find all paths of
// length 1 or 2, then filter. It visits every intermediate
// node and reads is_retracted on ALL ~2,837 reached papers.
//
// FIX: Split into two explicit MATCH clauses (hop1 and hop2)
// and filter is_retracted immediately at each hop. This lets
// Neo4j prune the search tree early - once it confirms hop1
// is NOT retracted, it still expands hop2, but we avoid the
// overhead of building a full path object.
//
// These are the Phase 1 query variants. Profile them to
// confirm DbHits drop vs the variable-length path query.
//
// Expected improvement: ~20-30% reduction in DbHits
// ============================================================

// Phase 1 - Mode 1 (graph-only), explicit 2-step
PROFILE
MATCH (t:Paper {doi: "10.1002/jcp.24162"})-[:CITES]->(hop1:Paper)
WHERE hop1.is_retracted = true
RETURN hop1.doi AS retracted_doi, hop1.retraction_severity AS severity,
       1 AS hop, null AS via_doi

UNION ALL

MATCH (t:Paper {doi: "10.1002/jcp.24162"})-[:CITES]->(mid:Paper)-[:CITES]->(hop2:Paper)
WHERE hop2.is_retracted = true
RETURN hop2.doi AS retracted_doi, hop2.retraction_severity AS severity,
       2 AS hop, mid.doi AS via_doi

ORDER BY CASE severity WHEN "HIGH" THEN 1 WHEN "MEDIUM" THEN 2 WHEN "LOW" THEN 3 ELSE 4 END, hop;


// Phase 1 - Mode 2 (context-aware), explicit 2-step
PROFILE
MATCH (t:Paper {doi: "10.1002/jcp.24162"})-[r1:CITES]->(hop1:Paper)
WHERE hop1.is_retracted = true
  AND (r1.classified_intent IS NULL OR r1.classified_intent <> "Critique")
RETURN hop1.doi AS retracted_doi, hop1.retraction_severity AS severity,
       1 AS hop, null AS via_doi, r1.classified_intent AS intent

UNION ALL

MATCH (t:Paper {doi: "10.1002/jcp.24162"})-[r1:CITES]->(mid:Paper)-[r2:CITES]->(hop2:Paper)
WHERE hop2.is_retracted = true
  AND (r1.classified_intent IS NULL OR r1.classified_intent <> "Critique")
  AND (r2.classified_intent IS NULL OR r2.classified_intent <> "Critique")
RETURN hop2.doi AS retracted_doi, hop2.retraction_severity AS severity,
       2 AS hop, mid.doi AS via_doi, r2.classified_intent AS intent

ORDER BY CASE severity WHEN "HIGH" THEN 1 WHEN "MEDIUM" THEN 2 WHEN "LOW" THEN 3 ELSE 4 END, hop;


// ============================================================
// PHASE 2 - Pre-computed ancestry relationships (Week 5-6)
// ============================================================
// PROBLEM: Even the explicit 2-step query re-traverses the
// graph at every query time. With millions of edges, hop2
// expands thousands of nodes per query.
//
// FIX: Pre-compute the full 2-hop retracted ancestry for
// every paper in the graph and store it as a new relationship
// type: HAS_RETRACTED_ANCESTOR. The query becomes a single
// relationship lookup - O(1) regardless of graph size.
//
// This is the Neo4j equivalent of PostgreSQL's materialized
// view. Same trade-off: fast reads, batch refresh needed when
// new data is loaded.
//
// Properties on HAS_RETRACTED_ANCESTOR:
//   hop         - 1 (direct) or 2 (indirect)
//   via_doi     - intermediate paper DOI for hop 2 (null for hop 1)
//   severity    - denormalized from ancestor (avoids node lookup)
//   any_reliance - true if any edge in path has intent = Reliance
//                  (set after classified_intent is populated)
//
// Expected improvement: ~6ms → sub-1ms
// ============================================================

// Step 2a: Remove any existing pre-computed relationships (clean slate)
MATCH ()-[r:HAS_RETRACTED_ANCESTOR]->()
DELETE r;

// Step 2b: Pre-compute hop 1 ancestry
MATCH (source:Paper)-[:CITES]->(ancestor:Paper)
WHERE ancestor.is_retracted = true
MERGE (source)-[r:HAS_RETRACTED_ANCESTOR]->(ancestor)
SET r.hop      = 1,
    r.via_doi  = null,
    r.severity = ancestor.retraction_severity;

// Step 2c: Pre-compute hop 2 ancestry
// Use MERGE to avoid duplicates - if already connected at hop 1, keep hop 1 (shorter path)
MATCH (source:Paper)-[:CITES]->(mid:Paper)-[:CITES]->(ancestor:Paper)
WHERE ancestor.is_retracted = true
  AND NOT (source)-[:HAS_RETRACTED_ANCESTOR {hop: 1}]->(ancestor)
MERGE (source)-[r:HAS_RETRACTED_ANCESTOR]->(ancestor)
SET r.hop      = 2,
    r.via_doi  = mid.doi,
    r.severity = ancestor.retraction_severity;

// Step 2d: Index for fast source lookup
CREATE INDEX ancestry_source IF NOT EXISTS
FOR ()-[r:HAS_RETRACTED_ANCESTOR]-() ON (r.hop);

// Step 2e: Verify - count pre-computed ancestry rows
MATCH ()-[r:HAS_RETRACTED_ANCESTOR]->()
RETURN count(r) AS ancestry_rows,
       sum(CASE WHEN r.hop = 1 THEN 1 ELSE 0 END) AS hop1_rows,
       sum(CASE WHEN r.hop = 2 THEN 1 ELSE 0 END) AS hop2_rows;


// ── Phase 2 fast queries (replace benchmark.py queries with these) ──────────

// Mode 1 - single relationship lookup, no traversal at runtime
PROFILE
MATCH (t:Paper {doi: "10.1002/jcp.24162"})-[r:HAS_RETRACTED_ANCESTOR]->(ancestor:Paper)
RETURN
    r.hop           AS hop,
    ancestor.doi    AS retracted_doi,
    ancestor.title  AS retracted_title,
    r.severity      AS severity,
    ancestor.retraction_reason AS reason,
    r.via_doi       AS via_doi
ORDER BY
    CASE r.severity WHEN "HIGH" THEN 1 WHEN "MEDIUM" THEN 2 WHEN "LOW" THEN 3 ELSE 4 END,
    r.hop;

// Mode 2 - same lookup + intent filter (after classified_intent is populated)
MATCH (t:Paper {doi: "10.1002/jcp.24162"})-[r:HAS_RETRACTED_ANCESTOR]->(ancestor:Paper)
WHERE r.classified_intent IS NULL OR r.classified_intent <> "Critique"
RETURN
    r.hop                AS hop,
    ancestor.doi         AS retracted_doi,
    ancestor.title       AS retracted_title,
    r.severity           AS severity,
    r.classified_intent  AS intent,
    r.via_doi            AS via_doi
ORDER BY
    CASE r.severity WHEN "HIGH" THEN 1 WHEN "MEDIUM" THEN 2 WHEN "LOW" THEN 3 ELSE 4 END,
    r.hop;


// ============================================================
// PHASE 3 - Refresh when new data is loaded (ongoing)
// ============================================================
// Run this block every time the citation dataset is updated.
// It is the Neo4j equivalent of:
//   REFRESH MATERIALIZED VIEW CONCURRENTLY retracted_ancestry;
// ============================================================

// Delete and recompute all HAS_RETRACTED_ANCESTOR relationships
MATCH ()-[r:HAS_RETRACTED_ANCESTOR]->() DELETE r;

MATCH (source:Paper)-[:CITES]->(ancestor:Paper)
WHERE ancestor.is_retracted = true
MERGE (source)-[r:HAS_RETRACTED_ANCESTOR]->(ancestor)
SET r.hop = 1, r.via_doi = null, r.severity = ancestor.retraction_severity;

MATCH (source:Paper)-[:CITES]->(mid:Paper)-[:CITES]->(ancestor:Paper)
WHERE ancestor.is_retracted = true
  AND NOT (source)-[:HAS_RETRACTED_ANCESTOR {hop: 1}]->(ancestor)
MERGE (source)-[r:HAS_RETRACTED_ANCESTOR]->(ancestor)
SET r.hop = 2, r.via_doi = mid.doi, r.severity = ancestor.retraction_severity;


// ============================================================
// PHASE 4 - Intent propagation (Week 6, after labels are loaded)
// ============================================================
// Once classified_intent is populated on CITES edges,
// propagate it to HAS_RETRACTED_ANCESTOR so Mode 2 can filter
// without touching CITES edges at all.
//
// For hop 1: copy intent directly from the single CITES edge
// For hop 2: mark as Critique if EITHER edge is Critique - matches PostgreSQL
//            OR logic and the raw traversal ALL() predicate in queries.cypher
// ============================================================

// Propagate intent for hop 1
MATCH (source:Paper)-[cites:CITES]->(ancestor:Paper)
WHERE (source)-[:HAS_RETRACTED_ANCESTOR {hop: 1}]->(ancestor)
  AND cites.classified_intent IS NOT NULL
MATCH (source)-[r:HAS_RETRACTED_ANCESTOR {hop: 1}]->(ancestor)
SET r.classified_intent = cites.classified_intent;

// Propagate intent for hop 2 - Critique if EITHER edge is Critique (OR logic)
// Matches PostgreSQL via_intent filter and raw traversal ALL() predicate.
// If r1 (source→mid) is Critique, source criticizes mid → no contamination path.
// If r2 (mid→retracted) is Critique, mid criticizes retracted → no contamination.
// Either leg being Critique breaks the contamination chain.
MATCH (source:Paper)-[r1:CITES]->(mid:Paper)-[r2:CITES]->(ancestor:Paper)
WHERE (source)-[:HAS_RETRACTED_ANCESTOR {hop: 2}]->(ancestor)
  AND (r1.classified_intent IS NOT NULL OR r2.classified_intent IS NOT NULL)
MATCH (source)-[r:HAS_RETRACTED_ANCESTOR {hop: 2}]->(ancestor)
SET r.classified_intent =
    CASE WHEN r1.classified_intent = "Critique" OR r2.classified_intent = "Critique"
         THEN "Critique" ELSE coalesce(r2.classified_intent, r1.classified_intent) END;


// ============================================================
// SUMMARY - Expected latency curve (update each week)
// ============================================================
// Week | Optimization               | Mode 1 latency | DbHits
// -----|---------------------------|----------------|--------
//   2  | baseline (var-length path)| ~6.32ms        | 5,753
//   3  | Phase 1: explicit 2-step  | ~4-5ms         | ~3,000
//   5  | Phase 2: pre-computed     | <1ms           | <100
//   6  | Phase 3/4: refresh+intent | <1ms           | <100
// ============================================================
