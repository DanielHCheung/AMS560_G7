# RetractGraph — Database & Optimization: Final Report Section

**Author:** Meet Brahmbhatt (DB + Optimization)
**Course:** AMS 560 / CSE 542 — Big Data Systems, Algorithms and Networks
**Date:** November 24, 2026

---

## 4. Database Design and Query Optimization

### 4.1 Schema Design

We implemented the citation graph in both PostgreSQL 16 and Neo4j 2026.09.0 to compare relational and native graph approaches at scale. The graph is directional: a `source_doi` paper cites a `cited_doi` paper. The key insight that shaped the schema is that our query direction is the reverse of citation direction — given a target paper, we walk forward through its citation edges to find retracted ancestors.

**PostgreSQL** uses three normalized tables and one pre-computed materialized view:

- `papers` (1,057,824 rows): one row per unique paper; retracted papers carry severity (`HIGH/MEDIUM/LOW`) and reason from Retraction Watch
- `citation_edges` (2,153,961 rows): one row per citing-cited pair; stores `hop` (1 or 2), `classified_intent` from the NLP classifier, and `risk_score`
- `citation_contexts` (1,700,304 rows): one row per citation context sentence, linked to its edge
- `retracted_ancestry` (materialized view, 8,636 rows): pre-computed 2-hop ancestry — one row per (source, retracted ancestor) pair after deduplication

**Neo4j** uses an equivalent property graph: `(:Paper)` nodes, `[:CITES]` relationships, and `[:HAS_RETRACTED_ANCESTOR]` pre-computed relationships that mirror the materialized view. The Neo4j instance was loaded from an earlier snapshot of the same source files and contains 1,132,249 papers and 2,087,602 CITES edges (the PostgreSQL import includes an additional 66,359 edges where `source_doi = 'NaN'`, filtered from all analytics). Both instances agree on all 8,636 pre-computed ancestry rows and all benchmark ancestor counts.

A key design decision was deduplication in the materialized view: when a paper reaches the same retracted ancestor via both a direct hop-1 citation and an indirect hop-2 path, only the shortest path is retained (`ROW_NUMBER() OVER (PARTITION BY source_doi, retracted_doi ORDER BY hop ASC)`). Without this, ancestor counts inflated by up to 64% — `jcp.24162` appeared to have 18 ancestors instead of the correct 11.

---

### 4.2 Query Optimization

We tracked query latency from the first measurement through six phases of optimization, using three representative papers as benchmarks:
- `10.1002/jcp.24162`: 11 retracted ancestors (primary test case)
- `10.1016/j.molcel.2009.08.017`: 7 retracted ancestors (secondary)
- `10.1038/oby.2006.71`: 0 retracted ancestors, 1,254 hop-1 edges (worst-case control)

#### PostgreSQL — 6-Phase Optimization

| Phase | Technique | Mode 1 effect |
|---|---|---|
| 1 | Covering indexes on `citation_edges(source_doi, hop, cited_doi)` and `papers(doi, is_retracted)` | Seq scan → index-only scan |
| 2 | `NOT MATERIALIZED` CTEs | Planner inlines CTEs, avoids double materialization |
| 3 | `retracted_ancestry` materialized view | Query becomes a single index scan on 8,636 rows |
| 4 | `CLUSTER` + `VACUUM ANALYZE` | Physical disk layout aligned with index access pattern |
| 5 | Partial intent index on `citation_edges(source_doi, classified_intent)` | Fast Mode 2 filter without table scan |
| 6 | Unique index on `retracted_ancestry(source_doi, retracted_doi)` | Enables `REFRESH MATERIALIZED VIEW CONCURRENTLY` for live data updates |

The critical result is Phase 3. Because only 0.46% of papers in our graph have any retracted ancestor, the materialized view contains 8,636 rows against 2.15 million citation edges. A Mode 2 query that returns zero ancestors must traverse ~75,000 hop-2 edges under the CTE approach and return nothing — costing 153.63ms cold. Under the materialized view, the absent-key lookup takes 0.25ms because papers with no retracted ancestry simply do not exist in the view.

**PostgreSQL latency results:**

| Test paper | Baseline Mode 1 | Baseline Mode 2 | Optimized Mode 1 | Optimized Mode 2 | Speedup |
|---|---|---|---|---|---|
| 11-ancestor | 3.69ms | 2.53ms | 0.34ms | 0.48ms | 5-11x |
| 7-ancestor | 2.43ms | 2.17ms | 0.34ms | 0.31ms | 7x |
| 0-ancestor (worst case) | 10.76ms | **153.63ms** | 0.26ms | **0.25ms** | **615x** |

All optimized queries are under 0.5ms — well within the interactive sub-500ms target.

#### Neo4j — 4-Phase Optimization

| Phase | Technique |
|---|---|
| 1 | Explicit 2-step MATCH instead of variable-length `[:CITES*1..2]` path |
| 2 | Pre-computed `HAS_RETRACTED_ANCESTOR` relationships (equivalent to materialized view) |
| 3 | Refresh procedure for use on data updates |
| 4 | Intent propagation: copy `classified_intent` from CITES edges to HAS_RETRACTED_ANCESTOR |

#### Cross-Database Comparison

| Test paper | PG Mode 1 | PG Mode 2 | Neo4j Mode 1 | Neo4j Mode 2 |
|---|---|---|---|---|
| 11-ancestor | 0.34ms | 0.48ms | 3.35ms | 2.94ms |
| 7-ancestor | 0.34ms | 0.31ms | 2.21ms | 2.32ms |
| 0-ancestor | 0.26ms | 0.25ms | 1.80ms | 1.74ms |
| **PG speedup** | | **6-10x faster** | | |

PostgreSQL's materialized view consistently outperforms Neo4j's pre-computed relationships by 6-10x. Both systems are sub-3.5ms and meet the interactive target. The relational approach is faster because a materialized-view row lookup is effectively a primary-key read on a 8,636-row table, while Neo4j's relationship traversal still invokes its graph engine for property resolution.

---

### 4.3 Two Query Modes and Context-Aware Precision

The system supports two query modes:

**Mode 1 (graph-only):** Return all retracted papers reachable within 2 citation hops, regardless of how the citing paper used each reference.

**Mode 2 (context-aware):** Same traversal, but filter out citation paths where either the source-to-mid edge or the mid-to-retracted edge is labeled `Critique` by the NLP classifier. A paper that explicitly criticizes a retracted work does not propagate contamination risk from it.

The NLP classifier (TF-IDF + logistic regression, trained on 390 human-annotated citation contexts) assigned intent labels to 4,057 of the 8,636 ancestry-relevant citation edges. Label distribution: Mention 3,376 (83%), Reliance 638 (16%), Critique 43 (1%).

**Mode 1 vs Mode 2 impact across 4,865 queryable papers:**

| Metric | Value |
|---|---|
| Papers where Mode 2 differs from Mode 1 | 53 (1.1%) |
| Papers fully exonerated by Mode 2 | 29 |
| Ancestry edges filtered by Mode 2 | 55 of 8,636 (0.6%) |

The low divergence (1.1%) is consistent with the literature: Hsiao and Schneider (2021) found only 5.4% of post-retraction citations explicitly acknowledge the retraction. The papers that cite retracted work as a critique — and would be incorrectly flagged by a graph-only system — are rare but real. Mode 2 closes that gap without measurable query overhead. The 29 fully exonerated papers would all be false positives in a graph-only system.

**Best demonstration case — `10.1038/nrc1840`** ("Oncomirs — microRNAs with a role in cancer", Nature Reviews Cancer):
- Mode 1: 1 retracted ancestor → paper flagged as potentially contaminated
- Mode 2: 0 retracted ancestors → paper fully exonerated
- Path: `10.1038/nrc1840` -[Critique]-> `10.1073/pnas.0509603102` ("The role of microRNA genes in papillary thyroid carcinoma") -> RETRACTED: `10.1172/jci22758` ("The RET/PTC-RAS-BRAF linear signaling cascade...", MEDIUM severity)
- Reason: The Oncomirs review explicitly criticized the PNAS papillary thyroid carcinoma paper. That PNAS paper cites the retracted RET/PTC-RAS-BRAF paper. The first hop edge (nrc1840 → PNAS) is labeled Critique (via_intent = Critique), so Mode 2 filters the entire path. Mode 2 correctly identifies zero contamination risk for the Oncomirs review.

---

### 4.4 Risk Scoring

Each retracted ancestor in the ancestry graph is assigned a contamination risk score that reflects three factors:

```
risk_score = severity_weight × hop_weight × intent_weight

severity_weight: HIGH=1.0, MEDIUM=0.6, LOW=0.3, UNKNOWN=0.5
hop_weight:      hop-1=1.0, hop-2=0.5
intent_weight:   Reliance=1.0, NULL=0.75, Mention=0.5, Critique=0.0
```

A paper's cumulative risk score is the sum across all its non-Critique retracted ancestors in Mode 2. This surfaces papers with many highly-cited, high-severity retracted ancestors in their citation chain. The top papers by risk score in our dataset:

| Paper DOI | Retracted ancestors | Risk score |
|---|---|---|
| 10.1002/jcp.24162 | 11 | 4.16 |
| 10.1016/j.canlet.2011.03.012 | 11 | 3.76 |
| 10.3748/wjg.v22.i26.5971 | 13 | 3.73 |
| 10.1155/2013/924206 | 12 | 3.60 |
| 10.1002/jcb.23150 | 12 | 3.56 |

Risk scores are stored in `citation_edges.risk_score` (1,682 edges scored) and are used by the API layer to rank results when multiple contaminated papers are returned for a query.

---

### 4.5 Data Quality

66,359 citation edges (3.1% of total) and 54,085 context rows have `source_doi = 'NaN'` — these arise from papers in the Semantic Scholar corpus that have no registered DOI. They are stored in the database but filtered from all analytical queries (`WHERE source_doi != 'NaN'`). They do not affect correctness of real DOI queries.

---

### 4.6 Summary

The database component demonstrates that pre-computation is the dominant optimization strategy for sparse graph ancestry queries. The key metrics for this course's evaluation criteria:

| Metric | Value |
|---|---|
| Graph scale | 1,057,824 papers, 2,153,961 edges |
| Query latency (optimized, worst case) | 0.25ms (Mode 2, 0-ancestor control) |
| Speedup vs baseline (worst case Mode 2) | **615x** |
| PostgreSQL vs Neo4j speedup | **6-10x** |
| Papers with retracted ancestry | 4,865 (0.46%) |
| Materialized view size vs edge table | 8,636 rows vs 2,153,961 (0.4%) |
| Mode 2 precision improvement | 29 papers fully exonerated (would be false positives in Mode 1) |
