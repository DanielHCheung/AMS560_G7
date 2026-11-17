# Citation Classification Pipeline

For the database/UI handoff contract, see [`CLASSIFIER_UI_INTEGRATION.md`](CLASSIFIER_UI_INTEGRATION.md).

This folder implements the NLP side of the context-aware retraction ancestry project.

## Labels

The classifier predicts the annotation-guide labels:

- `Reliance`
- `Mention`
- `Critique`
- `Unclear / Insufficient Context`

The model input is the cited-paper title plus one citation-context sentence.

## Experimental design

The classifier-development labels come from the completed **Gemini Flash API annotation pass** over the ancestry-relevant contexts. The independent human annotation set is reserved for final gold-standard evaluation.

The key leakage rule is citation-level, not row-level:

- the human worksheet contains 600 unique `citation_id` values;
- those 600 relationships correspond to **1,588 context rows** in the 8,210-row ancestry dataset;
- every one of those 1,588 rows is excluded from Gemini-based model development;
- this leaves **6,622 ancestry contexts across 3,502 citation IDs** available before the development train/validation split.

The repository snapshot supplied here does **not** include the completed row-level Gemini export named in `db/README.md` (`ancestry_edges_annotated.csv`). Add that file to the repository root, or pass its actual path with `--gemini-labels`.

Human annotations are not used to optimize the Gemini-trained model. Once both annotators finish and disagreements are adjudicated, the final 600-item gold file is used only for final evaluation.

## 1. Prepare leakage-safe Gemini training data

```bash
python nlp/prepare_gemini_training_data.py \
  --gemini-labels ancestry_edges_annotated.csv
```

The input may use `label`, `classified_intent`, `predicted_label`, `intent`, or `gemini_label` as the label column. Labels are canonicalized to the four project classes.

Outputs:

- `nlp/data/gemini_train.csv`
- `nlp/data/gemini_validation.csv`
- `nlp/data/gemini_development_all.csv`
- `nlp/data/gemini_reserved_human_ids.csv`
- `nlp/data/gemini_split_manifest.json`

Train/validation splitting is grouped by `citation_id`, so contexts from the same citation relationship cannot occur in both sets.

## 2. Conventional baseline

```bash
python nlp/train_baseline.py
```

This trains TF-IDF (1-2 grams) + class-balanced logistic regression on the Gemini pseudo-label training split and validates on a citation-disjoint Gemini pseudo-label split.

Outputs:

- `nlp/artifacts/tfidf_logreg_gemini.joblib`
- `nlp/artifacts/baseline_gemini_validation_predictions.csv`

These validation metrics measure how well the baseline reproduces Gemini labels. They are **development metrics, not human-gold performance**.

## 3. Lightweight transformer

Install dependencies:

```bash
pip install -r nlp/requirements.txt
```

Fine-tune DistilBERT:

```bash
python nlp/train_transformer.py
```

The training loop uses class-weighted cross entropy because Critique and Unclear are expected to be rare.

Best checkpoint:

- `nlp/artifacts/distilbert_gemini/`

Again, Gemini-validation metrics are development metrics only.

## 4. Compare the two human annotators

When Mahin's second annotation file is complete:

```bash
python nlp/compare_annotators.py --b annotation/annotation_set_600_MR.csv
```

This prints exact agreement, Cohen's kappa, a confusion matrix, and writes the disagreement set for adjudication.

After adjudication, create one finalized gold CSV with the same annotation schema and one final `label` per item.

## 5. Final human-gold model evaluation

Do **not** retrain on the gold set before this evaluation.

```bash
python nlp/evaluate_on_gold.py --gold annotation/annotation_set_600_gold.csv
```

This writes:

- `nlp/artifacts/human_gold_evaluation/gold_predictions.csv`
- `nlp/artifacts/human_gold_evaluation/confusion_matrix.csv`
- `nlp/artifacts/human_gold_evaluation/metrics.json`

Report human-gold precision, recall, F1, confusion matrix/error analysis, and optionally model-vs-gold kappa from this stage.

## 6. Full ancestry inference for the graph system

After the transformer checkpoint exists:

```bash
python nlp/predict_ancestry.py
```

Outputs:

- `ancestry_context_predictions.csv`: one prediction per ancestry context row (8,210 rows)
- `ancestry_edge_predictions.csv`: one prediction per DB edge (4,100 rows)

### Edge aggregation

The current DB documentation specifies **Critique-wins + best-confidence**:

1. any Critique context makes the edge Critique;
2. otherwise, take the highest-confidence non-Unclear context label;
3. if all contexts are Unclear, export a blank value so the DB receives `NULL`.

Aggregation is done at `(source_doi, cited_doi)`, not only `citation_id`, because PostgreSQL declares those two columns unique and the ancestry dataset contains 4,102 citation IDs but 4,100 unique source-cited DB edges.

## Interface integration

The interface does not need to invoke DistilBERT directly. Run inference offline, load the 4,100 edge labels into `citation_edges.classified_intent`, refresh the ancestry materialized view, and let the API/interface consume the existing DB fields.

This means UI development can proceed against the current `classified_intent` / `via_intent` schema while the final human-gold evaluation is still unfinished.

## Final experiment

Keep these stages separate in the report:

1. Gemini Flash automated annotation used as pseudo-label training data;
2. independent human agreement and adjudication used to construct the gold set;
3. baseline and lightweight transformer performance against human gold;
4. graph-only Mode 1 vs context-aware Mode 2 after classifier outputs are loaded into the graph database.

This separation is important because a model trained on Gemini pseudo-labels may inherit Gemini's systematic errors. The independent human gold set is what measures whether the lightweight classifier generalizes beyond simply imitating the LLM annotations.
