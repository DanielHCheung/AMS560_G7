# Citation Classifier: Implementation and UI Integration Guide

**AMS 560 Group 7 — Context-Aware Retraction Ancestry Tracker**

This document is the handoff contract between the NLP classifier work and the database / interface work. It is intended to let the UI team continue development without waiting for the final human-gold classifier evaluation.

> **Current status:** the classifier pipeline exists, but the final lightweight-transformer checkpoint and final human-gold metrics are not yet frozen. The UI should integrate against the **database schema and classifier output contract**, not against a specific model checkpoint.

---

## 1. What the classifier does

The classifier assigns one of four citation-relation labels to each citation-context sentence:

- `Reliance` — the citing paper substantively uses or depends on the cited work.
- `Mention` — the cited work is acknowledged or discussed without material dependence.
- `Critique` — the citing paper explicitly challenges, disputes, contradicts, or criticizes the cited work.
- `Unclear / Insufficient Context` — the available citation text is insufficient to assign one of the other labels reliably.

The NLP model input is:

1. the cited-paper title, when available; and
2. one citation-context sentence.

The classifier is used only for citation relationships that can affect a two-hop retracted-ancestry result.

---

## 2. Current development design

The classifier currently uses **Matt's completed 600-item human annotation file** (`annotation/annotation_set_600_MT.csv`) as its supervised label source.

To avoid using every labeled example during development, `prepare_matt_training_data.py` creates a fixed, stratified split with seed `560`:

- **390 training examples**;
- **60 validation examples** used for model development;
- **150 reserved holdout examples** that are not used for training or model selection.

All 600 rows have unique `citation_id` values, so the splits are citation-disjoint. The reserved holdout should remain untouched until Mahin finishes independent annotation and the team adjudicates disagreements. Final model metrics should then be computed on the adjudicated labels for those reserved holdout IDs.

Matt's current label distribution is 452 Mention, 118 Reliance, 19 Critique, and 11 Unclear / Insufficient Context. The training code therefore uses class balancing.

The older Gemini annotation path is optional and is not the default training source for the classifier.

## 3. Relevant NLP files

```text
nlp/
├── README.md
├── CLASSIFIER_UI_INTEGRATION.md     # this document
├── common.py
├── prepare_matt_training_data.py
├── prepare_gemini_training_data.py     # optional comparison path
├── train_baseline.py
├── train_transformer.py
├── compare_annotators.py
├── evaluate_on_gold.py
├── predict_ancestry.py
└── requirements.txt
```

### Development-data preparation

```bash
python nlp/prepare_matt_training_data.py
```

This creates reproducible Matt-labeled training, validation, and reserved holdout splits. The holdout is not used during model development.

### Baseline

```bash
python nlp/train_baseline.py
```

This trains TF-IDF unigram/bigram features with class-balanced logistic regression.

### Lightweight transformer

```bash
pip install -r nlp/requirements.txt
python nlp/train_transformer.py
```

The default model is `distilbert-base-uncased` with class-weighted cross-entropy, trained on Matt's training split and selected on Matt's validation split.

### Full ancestry inference

After a transformer checkpoint exists:

```bash
python nlp/predict_ancestry.py
```

This produces both context-level predictions and DB-edge-level predictions.

---

## 4. Classifier output contract

The UI should **not** depend on the transformer's internal files or invoke the transformer directly.

The final NLP-to-database handoff is an edge-level CSV produced by `predict_ancestry.py`:

```text
nlp/artifacts/ancestry_edge_predictions.csv
```

The important columns are:

| Column | Meaning |
|---|---|
| `source_doi` | DOI of the citing paper |
| `cited_doi` | DOI of the cited paper |
| `classified_intent` | `Reliance`, `Mention`, `Critique`, or blank/NULL |
| `prediction_confidence` | confidence associated with the selected edge label |
| `n_contexts` | number of context sentences aggregated for this edge |
| `citation_ids` | citation IDs represented by the edge |

The ancestry data contains **4,102 citation IDs but 4,100 unique `(source_doi, cited_doi)` database edges**. The database edge pair is therefore the correct integration key.

### Multi-context aggregation

The current project rule is:

1. if any context for the edge is classified as `Critique`, the edge becomes `Critique`;
2. otherwise use the highest-confidence non-Unclear context label;
3. if every context is `Unclear / Insufficient Context`, export a blank value so PostgreSQL receives `NULL`.

This is already implemented in `predict_ancestry.py`.

---

## 5. Database contract used by the UI

Meet's database work already exposes the fields the interface needs. The NLP team should update these fields rather than require the UI to know how the classifier works.

### `citation_edges`

Relevant fields:

```text
source_doi
cited_doi
classified_intent
citation_id
```

`classified_intent` should contain:

```text
Reliance
Mention
Critique
NULL
```

### `citation_contexts`

The UI can use this table to display evidence for a citation edge:

```text
source_doi
cited_doi
context_sentence
citation_id
```

### `retracted_ancestry`

Meet's optimized materialized view already exposes:

```text
source_doi
retracted_doi
hop
via_doi
classified_intent
via_intent
severity
```

For a direct one-hop path, `classified_intent` is the intent of the edge to the retracted paper.

For a two-hop path:

```text
source paper --via_intent--> intermediate paper --classified_intent--> retracted paper
```

The interface should treat these fields as the stable contract.

---

## 6. Recommended UI architecture

The interface should **not** send arbitrary text to DistilBERT at request time.

Recommended flow:

```text
citation contexts
      ↓
offline classifier inference
      ↓
aggregate contexts to source→cited edges
      ↓
citation_edges.classified_intent
      ↓
refresh retracted_ancestry
      ↓
backend/API
      ↓
UI
```

This keeps model latency out of interactive user queries and preserves Meet's optimized database-query path.

The interface can therefore be implemented before the final model is frozen. When NLP results change, the database labels are refreshed while the UI contract remains unchanged.

---

## 7. What the UI can implement now

The UI team can safely implement all of the following against the current database schema:

### Paper search

Accept a DOI / paper selection and query its retracted ancestry.

### Graph-only vs context-aware mode

**Mode 1 — graph-only**

Show all retracted ancestors returned by the two-hop ancestry query.

**Mode 2 — context-aware**

Use the database's intent-aware query behavior. Current project logic removes paths containing a `Critique` edge.

The UI should not reimplement this filtering logic in JavaScript if the backend/database already performs it.

### Path display

For each returned path, show:

```text
Direct:
queried paper → retracted paper

Two hop:
queried paper → intermediate paper → retracted paper
```

For each edge, the UI can display the classifier intent.

### Evidence display

When a user selects an edge, show the corresponding citation-context sentence(s) from `citation_contexts` and the associated intent label.

Suggested display:

```text
Citation relation: Reliance
Evidence: "...citation sentence..."
```

If the intent is `NULL`, display something neutral such as:

```text
Citation relation: Insufficient context
```

Do not display a blank label to the user.

### Retraction information

Use the paper/retraction fields already maintained by the DB layer, such as severity and retraction metadata. The classifier does not produce or modify retraction severity.

---

## 8. What the UI should NOT depend on

Do not hard-code any of the following into the UI:

- DistilBERT as the permanent model name;
- Gemini as the permanent production classifier;
- provisional model accuracy/F1 values;
- the current distribution of Reliance/Mention/Critique labels;
- a local path to an NLP checkpoint;
- direct execution of `predict_ancestry.py` from the web request path.

These can change without requiring a UI rewrite.

The stable dependency is the database/API contract described above.

---

## 9. Loading updated classifier labels into PostgreSQL

The exact deployment mechanism can remain under Meet's DB workflow, but the conceptual update is:

1. produce `ancestry_edge_predictions.csv`;
2. update `citation_edges.classified_intent` by `(source_doi, cited_doi)`;
3. refresh `retracted_ancestry`;
4. rerun any Neo4j intent-propagation step if Neo4j is being used for the demo/benchmark;
5. verify Mode 1 and Mode 2 queries before handing the refreshed DB to the UI.

For PostgreSQL, the final refresh step documented in `db/README.md` is:

```sql
REFRESH MATERIALIZED VIEW CONCURRENTLY retracted_ancestry;
```

The UI does not need to participate in this process.

---

## 10. Branch / ownership guidance

Because Meet has also worked on this branch, keep the NLP integration boundary narrow:

- **NLP owns:** label preparation, model training/evaluation, inference, context-to-edge aggregation, and delivery of the edge-prediction file.
- **DB owns:** loading/updating `classified_intent`, refreshing optimized ancestry structures, and preserving query performance.
- **UI owns:** consuming the DB/API fields, rendering ancestry paths, comparison modes, citation evidence, and retraction metadata.

Avoid changing Meet's database schema or optimized queries merely to accommodate a particular classifier implementation. If NLP output changes internally, adapt the NLP export to the existing DB contract instead.

---

## 11. Current provisional vs final status

### Safe for UI integration now

- label names;
- `(source_doi, cited_doi)` edge key;
- `citation_edges.classified_intent`;
- `citation_contexts.context_sentence`;
- `retracted_ancestry.classified_intent`;
- `retracted_ancestry.via_intent`;
- Mode 1 vs Mode 2 interface concept;
- offline-precomputed classifier architecture.

### Still provisional

- final transformer checkpoint;
- final human-gold annotations;
- inter-annotator agreement;
- final precision/recall/F1;
- any optional classifier-vs-Gemini comparison;
- final production label distribution after the selected classifier replaces earlier labels.

---

## 12. Minimal handoff summary for the UI team

If the UI team only needs the essentials, use this:

> Do not call the NLP model directly. Query the existing database/backend. Each citation edge may have `classified_intent = Reliance | Mention | Critique | NULL`, and each ancestry result exposes `classified_intent` and, for two-hop paths, `via_intent`. Citation sentences are available from `citation_contexts`. Mode 1 shows graph-only ancestry; Mode 2 uses the intent-aware DB query to remove Critique paths. The NLP team can replace the underlying predictions later without changing the UI schema.

