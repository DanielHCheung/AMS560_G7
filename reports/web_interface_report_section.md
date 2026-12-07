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

The score is always the context-aware total, even when the path list is in graph-only mode. Switching modes changes which paths are shown; it does not recompute a separate graph-only risk score. Critique paths therefore appear in the graph-only list but do not enter the score.

---

### 5.6 Verification on a Rebuilt Database

The interface was tested against an independent rebuild of the Section 4 PostgreSQL database, made from the shared `large_sample_v1_1000` dataset with the DB component's own `schema.sql`, `import_data.py`, and `optimize.sql`. The rebuild reproduced every published count:

| Quantity | Section 4 | Rebuild |
|---|---|---|
| Papers / citation edges / context sentences | 1,057,824 / 2,153,961 / 1,700,304 | identical |
| `retracted_ancestry` rows (non-`NaN` source) | 8,725 (8,636) | identical |
| Mode 1 ancestors: `jcp.24162` / `molcel.2009.08.017` / `oby.2006.71` | 11 / 7 / 0 | identical |

The import took 3 minutes and the optimization script 35 seconds on a Windows laptop.

Classifier labels were regenerated from the repository: the final TF-IDF logistic-regression model was retrained on the gold training split and reproduced Section 3's holdout results exactly (70.0% accuracy, 0.692 weighted F1). Its predictions over the ancestry contexts were loaded into `citation_edges.classified_intent` with `db/postgres/load_intents.py`, and the materialized view was refreshed.

Doing so exposed a labeling discrepancy. The labels in the Section 4 database (3,376 Mention, 638 Reliance, 43 Critique) are reproduced almost exactly by the **earlier** Matt-trained development model (3,377 / 637 / 43), not by the final gold model (2,158 Mention, 1,833 Reliance, 13 Critique, 96 NULL). The two models disagree on 1,430 of 4,100 edges. Loading the earlier labels into the rebuild reproduced Section 4's `10.1038/nrc1840` result (1 → 0). With the final labels, that edge is classified Mention and the paper keeps its ancestor in both modes. All interface results below use the final labels.

**Interface results with final labels:**

| Paper | Graph-only | Context-aware | Context-aware risk score | Time for paper + both modes |
|---|---|---|---|---|
| `10.1002/jcp.24162` | 11 | 11 | 4.5875 | 180 ms (first request, includes connection setup) |
| `10.1016/j.molcel.2009.08.017` | 7 | 7 | 2.25 | 45 ms |
| `10.1038/oby.2006.71` | 0 | 0 | 0 | 36 ms |
| `10.1016/j.virol.2008.07.035` | 1 | 0 (1 path removed) | 0 | 38 ms |

Times are end to end through the API (three HTTP requests per paper) on the same laptop, well within the interactive target. Across the whole view, the final labels change the result for 28 papers, fully clear 19, and remove 33 of 8,636 ancestry rows.

---

### 5.7 Demonstration Cases

| Paper | What it shows |
|---|---|
| `10.1002/jcp.24162` | A dense ancestry: 11 retracted ancestors, ranked by severity |
| `10.1038/oby.2006.71` | A traceable paper (1,254 recorded references) with no retracted ancestors |
| `10.1016/j.virol.2008.07.035` | The mode comparison: graph-only shows one direct path to the retracted `10.1093/nar/gki529`; context-aware removes it because the citation is labeled Critique |

For `10.1016/j.virol.2008.07.035`, the evidence panel shows the sentence behind the label: *"However, the studies on BCL11B-mediated transcriptional repression of the LTR were conducted by overexpressing BCL11B in microglial cells."* The citing paper states a limitation of the cited work, which is a defensible Critique.

This case is not typical, however. Reading the evidence behind the other papers that context-aware mode clears shows that most Critique labels are wrong. The paper that loses the most ancestors, `10.1371/journal.pone.0121570` (2 → 0), is "cleared" on the strength of sentences such as *"Analysis of Tau expression was performed using free-floating, blind-coded sections [26,27]"*, which describe methods borrowed from the cited paper and are Reliance. Removing such paths is a false clearance. This agrees with Section 3's finding that Critique, with 9 of 600 gold examples, was barely learned. Two properties of the pipeline amplify the problem: the multi-context aggregation rule makes an edge Critique if any one of its sentences is predicted Critique, and a single Critique edge removes the whole path.

The evidence panel is what makes these errors visible: a user can see that a path was removed and read why, instead of trusting the label.

---

### 5.8 Limitations

- Context-aware filtering is only as reliable as Critique detection. With current labels, most removed paths are removed incorrectly (Section 5.7), so the interface should be read as a tool for inspecting citation chains with their evidence, not as an automatic exoneration.

- The dataset was built outward from 1,000 retracted papers, so only about 40,000 of the 1,057,824 papers in `papers` have their own references recorded. For a paper outside that neighborhood, the interface states that its ancestry cannot be traced and hides the count and risk score, rather than reporting zero retracted ancestors.
- Lookup is by DOI only. Title search over roughly one million papers would need a text index on `papers.title`, which belongs to the database component.
- The interface reflects whatever labels are currently loaded. When the NLP team replaces predictions and the materialized view is refreshed, results change without any interface change.
- The risk score is always the context-aware total (Section 4.4). The mode toggle changes the path list only, so the score may stay the same when switching modes.
