# RetractGraph - Database & Optimization

**AMS 560 / CSE 542 - Big Data Systems, Algorithms and Networks**
**Group 7 | Meet Brahmbhatt (DB + Optimization)**

---

## What this component does

Given any research paper DOI, RetractGraph traces backward through its 2-hop citation tree and finds retracted ancestor papers. It supports two query modes:

- **Mode 1 (graph-only):** Pure traversal - returns all retracted papers reachable within 2 citation hops, regardless of how each citation was used.
- **Mode 2 (context-aware):** Same traversal + filters out citation paths labeled as *Critique* by the NLP classifier. A paper that explicitly criticizes the retracted work is not contaminated by it.

Both modes are implemented in **PostgreSQL** (primary) and **Neo4j** (comparison) using pre-computed ancestry structures that deliver sub-millisecond queries on 1M+ papers.

---

## File structure

```
db/
├── README.md                  ← you are here
├── compare_benchmark.py       ← side-by-side Neo4j vs PostgreSQL comparison
│
├── postgres/
│   ├── schema.sql             ← 3 tables + baseline indexes (run once)
│   ├── import_data.py         ← loads all 4 data files into PostgreSQL
│   ├── queries.sql            ← Mode 1, Mode 2, risk score reference queries
│   ├── optimize.sql           ← 6-phase optimization script (run in order)
│   ├── benchmark.py           ← latency benchmark, appends to benchmark_log.csv
│   └── benchmark_log.csv      ← full latency history across all sessions
│
└── neo4j/
    ├── schema.cypher          ← constraints + indexes (run once in cypher-shell)
    ├── import_data.py         ← loads papers + CITES relationships into Neo4j
    ├── queries.cypher         ← Mode 1, Mode 2, risk score reference queries
    ├── optimize.cypher        ← 4-phase optimization script (run in order)
    ├── benchmark.py           ← latency benchmark, appends to benchmark_log.csv
    └── benchmark_log.csv      ← full latency history across all sessions
```

---

## Quick start

```bash
# Start services (after reboot)
brew services start postgresql@16
brew services start neo4j

# Run benchmarks (data already loaded)
python3 db/postgres/benchmark.py
python3 db/neo4j/benchmark.py
python3 db/compare_benchmark.py

# When new data arrives (new dataset zip delivered by data team):
psql -U meet -d retractgraph -f db/postgres/schema.sql   # wipes + recreates
python3 db/postgres/import_data.py
python3 db/neo4j/import_data.py
psql -U meet -d retractgraph -f db/postgres/optimize.sql  # rebuild mat. view
# then run Phase 2-4 in optimize.cypher via cypher-shell or Neo4j Browser

# When intent labels are updated (new labels delivered by NLP team):
# 1. Load labels into citation_edges.classified_intent
# 2. REFRESH MATERIALIZED VIEW CONCURRENTLY retracted_ancestry;
# 3. Re-run Neo4j Phase 4 in optimize.cypher
# 4. python3 db/postgres/benchmark.py && python3 db/neo4j/benchmark.py
```

---

## Database connections

| Database | Connection |
|---|---|
| PostgreSQL 16 | `psql -U meet -d retractgraph` (local trust, no password) |
| Neo4j | bolt://localhost:7687 - user: `neo4j` / pass: `retractgraph2026` |
| Neo4j Browser | http://localhost:7474 |

---

## Schema

### PostgreSQL

**`papers`** - one row per unique paper in the citation graph

| Column | Type | Notes |
|---|---|---|
| `doi` | TEXT PK | lowercase DOI |
| `title` | TEXT | |
| `is_retracted` | BOOLEAN | TRUE for Retraction Watch papers |
| `retraction_severity` | TEXT | HIGH / MEDIUM / LOW / UNKNOWN |
| `retraction_reason` | TEXT | raw Retraction Watch string |
| `retraction_date` | TEXT | |
| `corpusid` | BIGINT | Semantic Scholar Corpus ID |

**`citation_edges`** - one row per citing→cited pair

| Column | Type | Notes |
|---|---|---|
| `source_doi` | TEXT FK | citing paper |
| `cited_doi` | TEXT FK | cited paper |
| `hop` | SMALLINT | 1 = from k1 file, 2 = from k2 file |
| `raw_intent` | TEXT | Semantic Scholar: background / methodology / result |
| `classified_intent` | TEXT | NLP classifier: Reliance / Mention / Critique / NULL |
| `citation_id` | BIGINT | Semantic Scholar citation row ID |

**`citation_contexts`** - one row per context sentence

| Column | Type | Notes |
|---|---|---|
| `source_doi` | TEXT | citing paper |
| `cited_doi` | TEXT | cited paper |
| `context_sentence` | TEXT | sentence from the citing paper's text |
| `citation_id` | BIGINT | links back to citation_edges |

**`retracted_ancestry`** (materialized view) - pre-computed 2-hop ancestry

| Column | Notes |
|---|---|
| `source_doi` | the paper being queried |
| `retracted_doi` | its retracted ancestor |
| `hop` | 1 = direct, 2 = indirect |
| `via_doi` | intermediate paper for hop-2 paths (NULL for hop-1) |
| `classified_intent` | e2 edge intent (mid→retracted) |
| `via_intent` | e1 edge intent (source→mid) - Mode 2 filters BOTH legs |
| `severity` | denormalized from papers |

Deduplication: for the same (source, retracted) pair, the shortest hop wins (hop-1 beats hop-2).

### Neo4j

**`(:Paper)`** node - same fields as papers table above plus graph-native properties.

**`(:Paper)-[:CITES]->(:Paper)`** - same fields as citation_edges plus `classified_intent` populated by the NLP classifier.

**`(:Paper)-[:HAS_RETRACTED_ANCESTOR]->(:Paper)`** - pre-computed ancestry, equivalent to the PostgreSQL materialized view.

| Property | Notes |
|---|---|
| `hop` | 1 or 2 |
| `via_doi` | intermediate DOI for hop-2 |
| `severity` | denormalized |
| `classified_intent` | propagated from CITES edges via Phase 4 |

---

## Dataset (large_sample_v1_1000)

| Metric | Count |
|---|---|
| Total papers | 1,057,824 (PG) / 1,132,249 (Neo4j) |
| Retracted papers | 1,000 |
| Citation edges | 2,153,961 (PG) / 2,087,602 (Neo4j) |
| Context sentences | 1,700,304 |
| Materialized view rows | 8,725 total; 8,636 valid (89 rows have source_doi='NaN') |
| Edges with classified_intent | 4,057 |

The paper count difference between PG and Neo4j is because Neo4j filters out rows where `source_doi = 'NaN'` (bad data from the source dataset - papers with no DOI). PostgreSQL stores them but they don't affect real queries.

---

## Optimization story (the latency curve)

### PostgreSQL - 6 phases

| Phase | What | Key file | Result |
|---|---|---|---|
| 1 | Covering indexes on `papers` and `citation_edges` | `optimize.sql` | Planner switches from seq scan to index-only scan |
| 2 | `NOT MATERIALIZED` CTEs | `queries.sql` | Planner inlines CTEs, avoids double materialization |
| 3 | `retracted_ancestry` materialized view | `optimize.sql` | Pre-computed ancestry - query becomes single index scan |
| 4 | `CLUSTER` + `VACUUM ANALYZE` | `optimize.sql` | Physical disk layout matches index access pattern |
| 5 | Intent index (partial) | `optimize.sql` | Fast Mode 2 filtering once classified_intent is populated |
| 6 | Unique index on `retracted_ancestry(source_doi, retracted_doi)` | `optimize.sql` | Enables `REFRESH MATERIALIZED VIEW CONCURRENTLY` - live refreshes no longer block queries |

### Neo4j - 4 phases

| Phase | What | Key file | Result |
|---|---|---|---|
| 1 | Explicit 2-step MATCH instead of `[:CITES*1..2]` | `optimize.cypher` | Early pruning, ~30% fewer DbHits |
| 2 | Pre-computed `HAS_RETRACTED_ANCESTOR` relationships | `optimize.cypher` | Single relationship lookup, no traversal at query time |
| 3 | Refresh procedure | `optimize.cypher` | Run when new data is loaded |
| 4 | Intent propagation to `HAS_RETRACTED_ANCESTOR` | `optimize.cypher` | Mode 2 filters on relationship property, not CITES edges |

---

## Benchmark results

### Test papers (large_sample_v1_1000)

| DOI | Retracted ancestors (Mode 1) | Use |
|---|---|---|
| `10.1002/jcp.24162` | 11 | Primary - moderate ancestry |
| `10.1016/j.molcel.2009.08.017` | 7 | Secondary |
| `10.1038/oby.2006.71` | 0 (1,254 hop-1 edges) | Worst-case / control |

### PostgreSQL latency curve

| Phase | Test paper | Mode 1 | Mode 2 | Notes |
|---|---|---|---|---|
| Baseline CTE (pre-optimization) | 11-ancestor | 3.69ms | 2.53ms | First measurement, cold cache |
| Baseline CTE (post-CLUSTER) | 11-ancestor | 11.79ms | 11.56ms | Warm re-run |
| Baseline CTE | 0-ancestor control | 10.76ms | **153.63ms** | Traverses ~75K hop-2 edges for zero result |
| **Optimized (mat. view + labels)** | 11-ancestor | **0.34ms** | **0.48ms** | **5-11x speedup** |
| **Optimized** | 7-ancestor | **0.34ms** | **0.31ms** | **7x speedup** |
| **Optimized** | 0-ancestor control | **0.26ms** | **0.25ms** | **615x speedup** |

The worst-case speedup (615x) tells the optimization story. A paper with zero retracted ancestors forces the CTE to traverse ~75,000 hop-2 edges and return nothing. The materialized view returns in 0.25ms because papers with no retracted ancestry simply don't exist in the view - it's an absent-key lookup.

### Cross-DB comparison (both optimized, with live intent labels)

| Test paper | Neo4j Mode 1 | Neo4j Mode 2 | PG Mode 1 | PG Mode 2 | PG speedup |
|---|---|---|---|---|---|
| 11-ancestor | 3.35ms | 2.94ms | 0.34ms | 0.48ms | **6-10x** |
| 7-ancestor | 2.21ms | 2.32ms | 0.34ms | 0.31ms | **6-7x** |
| 0-ancestor control | 1.80ms | 1.74ms | 0.26ms | 0.25ms | **7x** |

PostgreSQL's materialized view outperforms Neo4j's pre-computed relationships by 6-10x. Both systems are well within the interactive sub-500ms target.

---

## Mode 1 vs Mode 2 research finding

Intent labels were loaded from the final TF-IDF + logistic regression NLP classifier (trained on 390 human-annotated citation contexts from the gold v2.1 adjudicated label set).

**Edge-level label distribution (4,057 classified edges; % of classified only):**

| Label | Edges | % |
|---|---|---|
| Mention | 3,376 | 83% |
| Reliance | 638 | 16% |
| Critique | **43** | **1%** |
| NULL (Unclear / unclassified) | 4,579 | - |

Of 8,636 valid ancestry edges, 4,057 received a non-NULL label; the remaining 4,579 are unclassified (kept in queries, intent_weight defaults to 0.75 - treated as neither Critique nor Reliance).

**Mode 1 vs Mode 2 impact across 4,865 queryable papers:**

| Metric | Value |
|---|---|
| Papers where Mode 2 differs from Mode 1 | **53 (1.1%)** |
| Papers fully exonerated by Mode 2 | **29** |
| Ancestry edges filtered by Mode 2 | 55 of 8,636 (0.6%) |

**Best demo case - `10.1038/nrc1840`**
("Oncomirs - microRNAs with a role in cancer", Nature Reviews Cancer):
- Mode 1: **1 retracted ancestor** → paper flagged as potentially contaminated
- Mode 2: **0 retracted ancestors** → paper fully exonerated
- Path: `nrc1840` -[Critique, via_intent]-> `10.1073/pnas.0509603102` ("The role of microRNA genes in papillary thyroid carcinoma") -> RETRACTED: `10.1172/jci22758` ("The RET/PTC-RAS-BRAF linear signaling cascade...", MEDIUM severity)
- Reason: The Oncomirs review explicitly criticized the PNAS papillary thyroid carcinoma paper. The hop-1 edge (nrc1840 → PNAS) is labeled Critique, so Mode 2 filters the entire ancestry path. Mode 2 correctly identifies zero contamination risk.

**Interpretation:** The 1.1% divergence is consistent with literature (Hsiao & Schneider 2021 found only 5.4% of post-retraction citations acknowledge the retraction). The rare papers that critique retracted work are incorrectly flagged by graph-only systems - Mode 2 closes that gap without measurable query overhead. The 29 fully exonerated papers would all be false positives in a graph-only system.

---

## Data quality note - NaN source_doi

Some rows in the raw dataset have no DOI for the source paper. Pandas read these as `float('nan')`, which psycopg2 wrote as the literal string `'NaN'` into the TEXT column. Affected counts:

- `citation_edges`: 66,359 rows with `source_doi = 'NaN'`
- `citation_contexts`: 54,085 rows
- `retracted_ancestry`: 89 rows

These rows are unusable (no paper identity) and are filtered out of all analytical outputs. They do not affect real DOI queries.

---

## Key bugs fixed

### 1. UNION ALL duplication in materialized view
The original view used `UNION ALL` without deduplication. Papers reachable at both hop-1 and hop-2 appeared twice, inflating ancestor counts (e.g., `jcp.24162` showed 18 ancestors instead of the correct 11). Fixed with `ROW_NUMBER() OVER (PARTITION BY source_doi, retracted_doi ORDER BY hop ASC)` - shortest hop wins.

### 2. via_intent gap in Mode 2
The original view only stored `e2.classified_intent` (mid→retracted intent). Mode 2 could not filter paths where the source→mid edge was labeled Critique. Fixed by adding `e1.classified_intent AS via_intent` to the view. Mode 2 now filters both legs.

### 3. Neo4j Phase 4 AND vs OR logic
The original Phase 4 Cypher marked hop-2 HAS_RETRACTED_ANCESTOR as Critique only if BOTH edges were Critique (AND logic). The correct behavior - matching the raw traversal and PostgreSQL - is OR: if EITHER edge is Critique, the contamination chain is broken. Fixed in optimize.cypher Phase 4.

### 4. CTE risk score double-counting
The reference risk score CTE in queries.sql used `UNION ALL` without deduplication. When the same ancestor is reachable via multiple hop-2 intermediaries, it appears once per path in the ancestry CTE, inflating the SUM proportionally (e.g., `jcp.24162` scored 6.3625 instead of the correct 4.1625). Fixed by adding a `deduped` CTE with `DISTINCT ON (cited_doi) ORDER BY cited_doi, hop ASC` before the final SELECT. Same root cause existed in queries.cypher for the risk score using `[:CITES*1..2]` path traversal - fixed by switching to pre-deduplicated `HAS_RETRACTED_ANCESTOR` relationships. The materialized view in optimize.sql uses `ROW_NUMBER()` deduplication and was always correct.

---

## Annotation pipeline

To support Mode 2, citation context sentences need NLP labels (Reliance / Mention / Critique). Only context sentences that appear on retracted-ancestry paths matter - not the full 2.35M rows in the dataset.

**Human annotation:** 600 examples drawn from ancestry-relevant citation contexts were annotated by team members (Matt and Mahin), then adjudicated into a gold v2.1 label set. The adjudicated gold set split: 390 train / 60 val / 150 holdout. Final classifier: TF-IDF + logistic regression (`nlp/train_baseline.py`), trained on the 390-example gold training set. Holdout accuracy: 0.700, weighted F1: 0.692.

**Full inference:** `nlp/predict_baseline.py` ran the trained classifier over all ancestry-relevant context sentences, then aggregated per-edge using Critique-wins logic (any Critique context sentence makes the edge Critique). Result: 4,057 non-NULL labels loaded into `citation_edges.classified_intent`.

**Aggregation rule:**
- Multiple context sentences per edge → Critique wins; otherwise highest-confidence label
- "Unclear / Insufficient Context" predictions → loaded as NULL (kept in queries, treated as unclassified)
- 4,057 non-NULL edges loaded; 4,579 edges remain NULL (unclassified)
