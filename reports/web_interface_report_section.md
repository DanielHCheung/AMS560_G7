# RetractGraph — Interactive Interface: Final Report Section

**Author:** Zijun Wei (Visualization)
**Course:** AMS 560 / CSE 542 — Big Data Systems, Algorithms and Networks
**Date:** November 24, 2026

---

## 5. Interactive Visualization Interface

### 5.1 Goal

The interface lets a user enter a biomedical paper's DOI and see which retracted papers appear within two citation hops, how each citation along the way uses the paper it cites, and how the result changes when citation context is taken into account. It reports citation chains and evidence; it does not judge whether the queried paper itself is valid.

---

### 5.2 Architecture

The interface is a thin read layer over the database described in Section 4. Classification happens offline (Section 3); no request runs the NLP model.

```text
citation contexts → offline classifier → citation_edges.classified_intent
                                        → retracted_ancestry (materialized view)
                                        → web API (FastAPI) → browser
```

- **Backend:** a FastAPI service (`web/api/`) with two interchangeable data sources that return identical JSON:
  - `PostgresSource` queries `retracted_ancestry`, `papers`, `citation_edges`, and `citation_contexts` directly.
  - `SampleSource` serves a small hand-checked file so the screens can be developed and demonstrated without database access. Every value in it is transcribed from Section 4 or from `annotation/ancestry_edges.csv`; fields those sources do not record are left empty.
- **Frontend:** a single page of plain HTML, CSS, and JavaScript (`web/static/`) with no build step.

The active source is chosen with `RETRACTGRAPH_SOURCE=sample|postgres`; database connection settings follow the DB component's defaults and can be overridden with standard `PG*` environment variables.

#### API

| Endpoint | Returns |
|---|---|
| `GET /api/paper?doi=` | Title, journal, retraction status, severity, reason, date |
| `GET /api/ancestry?doi=&mode=graph\|context` | Ancestry paths for the mode, paths removed by context filtering, and the context-aware risk score |
| `GET /api/contexts?source=&cited=` | The edge's citation label and its stored citation sentences |
| `GET /api/status` | Active data source |

DOIs are normalized before lookup (case-folded; `https://doi.org/` and `doi:` prefixes removed) to match the lowercase keys in `papers`.

---

### 5.3 Graph-Only vs Context-Aware Mode

The interface exposes the project's central comparison as a single toggle.

- **Graph-only (Mode 1):** every row in `retracted_ancestry` for the queried paper.
- **Context-aware (Mode 2):** the same rows, minus any path where either the source-to-intermediate citation (`via_intent`) or the intermediate-to-retracted citation (`classified_intent`) is labeled Critique.

The Critique decision is computed in SQL as a per-row `blocked` flag, using the same rule as the Mode 2 queries in Section 4. The API only partitions rows by that flag, so the filtering rule has one definition. Both modes come from one query against the materialized view, so switching modes does not add a second traversal.

In context-aware mode, removed paths are not hidden silently: the page states how many paths were removed and why, and the removed paths can be expanded. In graph-only mode, a path that context-aware mode would remove is marked as such. This makes the difference between the two modes visible on the paper being examined rather than only in aggregate.

---

### 5.4 Path and Evidence Display

Each result is drawn as a chain of paper cards joined by labeled citation arrows:

```text
Direct:  queried paper → retracted paper
Two hop: queried paper → intermediate paper → retracted paper
```

Every arrow carries its citation label: Reliance, Mention, or Critique. A missing label (`NULL`, from contexts the classifier marked Unclear / Insufficient Context) is shown as "Insufficient context" rather than left blank. The retracted paper's card shows its severity and, when recorded, its retraction date and reason. Results are ordered by severity and then hop, matching the ordering of the reference queries in Section 4.

Selecting an arrow opens the evidence panel, which shows the edge's label and up to 25 stored citation sentences from `citation_contexts`. This is what lets a user check *why* a path was kept or removed instead of trusting the label alone.

---

### 5.5 Risk Score

The page reports the cumulative context-aware risk score defined in Section 4.4 and the number of ancestors that contribute to it. Each kept path shows its own contribution (severity weight × 1/hop × intent weight), so the total can be traced back to individual paths. The score is computed per row in SQL with the same weights as the reference query.

---

### 5.6 Demonstration Cases

| Paper | Expected behavior |
|---|---|
| `10.1002/jcp.24162` | Many paths (11 retracted ancestors in Section 4) |
| `10.1038/oby.2006.71` | Empty result: no retracted ancestors |
| `10.1038/nrc1840` | Graph-only: 1 two-hop path to `10.1172/jci22758`. Context-aware: 0, with the path reported as removed because the first citation is Critique |

The `10.1038/nrc1840` case is the clearest illustration of the project's research question: a graph-only system flags the Oncomirs review, while the context-aware view shows that the review criticizes the intermediate paper and does not rely on the retracted work. The evidence panel shows the citation sentence behind that Critique label.

The interface was verified end to end on the sample source for `10.1038/nrc1840` (both modes and the evidence panel) and `10.1038/oby.2006.71`.

> **To complete after connecting to the live database:** confirm Mode 1 ancestor counts for the three Section 4 test papers (11, 7, 0) and the `10.1038/nrc1840` Mode 1 → Mode 2 change through the interface, and record end-to-end request latency for each.

---

### 5.7 Limitations

- The dataset was built outward from 1,000 retracted papers, so only about 40,000 of the 1,057,824 papers in `papers` have their own references recorded. For a paper outside that neighborhood, the interface states that its ancestry cannot be traced and hides the count and risk score, rather than reporting zero retracted ancestors.
- Lookup is by DOI only. Title search over roughly one million papers would need a text index on `papers.title`, which belongs to the database component.
- The interface reflects whatever labels are currently loaded. When the NLP team replaces predictions and the materialized view is refreshed, results change without any interface change.
- The risk score is shown for context-aware mode only, because that is how it is defined in Section 4.4.
