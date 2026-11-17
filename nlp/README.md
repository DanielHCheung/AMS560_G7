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

## Current training design

The classifier now uses **Matt's completed human annotations** in:

```text
annotation/annotation_set_600_MT.csv
```

That file contains 600 labeled examples and 600 unique `citation_id` values. The current class counts are:

| Label | Count |
|---|---:|
| Mention | 452 |
| Reliance | 118 |
| Critique | 19 |
| Unclear / Insufficient Context | 11 |

To preserve a clean evaluation set, the 600 examples are split reproducibly with seed `560` into:

- **390 training examples**
- **60 validation examples**
- **150 reserved holdout examples**

The split is stratified by Matt's label. Because the annotation file contains one row per unique citation relationship, the three splits are also `citation_id`-disjoint.

**Do not use the 150-row holdout for training, hyperparameter tuning, or model selection.** After Mahin finishes independent annotation, agreement can be measured on all 600 examples, disagreements can be adjudicated, and final model performance can be measured on the reserved holdout citation IDs using the adjudicated labels.

The older Gemini preparation script remains in this folder only as an optional comparison path. Gemini annotations are **not the default classifier training source**.

## 1. Prepare Matt-labeled splits

```bash
python nlp/prepare_matt_training_data.py
```

Outputs:

- `nlp/data/matt_train.csv`
- `nlp/data/matt_validation.csv`
- `nlp/data/matt_holdout.csv`
- `nlp/data/matt_split_manifest.json`

`nlp/data/` is generated locally and ignored by Git.

## 2. Conventional baseline

```bash
python nlp/train_baseline.py
```

This trains TF-IDF unigram/bigram features with class-balanced logistic regression on `matt_train.csv` and evaluates model-development performance on `matt_validation.csv`.

Outputs:

- `nlp/artifacts/tfidf_logreg_matt.joblib`
- `nlp/artifacts/baseline_matt_validation_predictions.csv`

These are **development metrics**, not final adjudicated human-gold metrics.

## 3. Lightweight transformer

Install dependencies:

```bash
pip install -r nlp/requirements.txt
```

Fine-tune DistilBERT:

```bash
python nlp/train_transformer.py
```

The default model is `distilbert-base-uncased` with class-weighted cross entropy because `Critique` and `Unclear / Insufficient Context` are rare.

Best checkpoint:

```text
nlp/artifacts/distilbert_matt/
```

The validation set is used for model selection. The 150-row holdout remains untouched.

## 4. Compare the two human annotators

When Mahin's annotation file is complete:

```bash
python nlp/compare_annotators.py --b annotation/annotation_set_600_MR.csv
```

This prints exact agreement, Cohen's kappa, and a confusion matrix, and writes the disagreement rows for adjudication.

Agreement can be calculated on all 600 items. For final classifier evaluation, however, use the adjudicated labels for the **reserved holdout citation IDs only**, since the other Matt-labeled examples were used for training or validation.

## 5. Final adjudicated holdout evaluation

Create an adjudicated CSV containing the reserved holdout items and their final labels, then run:

```bash
python nlp/evaluate_on_gold.py --gold annotation/annotation_set_holdout_gold.csv
```

Outputs:

- `nlp/artifacts/human_gold_evaluation/gold_predictions.csv`
- `nlp/artifacts/human_gold_evaluation/confusion_matrix.csv`
- `nlp/artifacts/human_gold_evaluation/metrics.json`

Report precision, recall, F1, confusion matrix/error analysis, and optionally model-vs-gold Cohen's kappa from this stage.

## 6. Full ancestry inference for the graph system

After the transformer checkpoint exists:

```bash
python nlp/predict_ancestry.py
```

Outputs:

- `ancestry_context_predictions.csv`: one prediction per ancestry context row
- `ancestry_edge_predictions.csv`: one prediction per database edge

### Edge aggregation

The current database documentation specifies **Critique-wins + best-confidence**:

1. any `Critique` context makes the edge `Critique`;
2. otherwise, take the highest-confidence non-Unclear context label;
3. if all contexts are `Unclear / Insufficient Context`, export a blank value so the database receives `NULL`.

Aggregation is done at `(source_doi, cited_doi)`, not only `citation_id`, because PostgreSQL declares those columns unique and the ancestry dataset contains 4,102 citation IDs but 4,100 unique source-cited database edges.

## Interface integration

The interface does not need to invoke DistilBERT directly. Run inference offline, load the edge labels into `citation_edges.classified_intent`, refresh the ancestry materialized view, and let the API/interface consume the existing database fields.

This means UI development can proceed against the current `classified_intent` / `via_intent` schema while Mahin's annotation and final model evaluation are still unfinished.

## Suggested final experiment

Keep these stages separate in the report:

1. Matt's human annotations are split into train, validation, and untouched holdout sets.
2. The TF-IDF baseline and lightweight transformer are trained on the training split and selected using validation performance.
3. Matt vs Mahin agreement is measured independently on the full annotation task.
4. Disagreements are adjudicated.
5. Final classifier performance is measured only on the reserved holdout citation IDs using adjudicated labels.
6. The chosen classifier is run over the ancestry-relevant contexts and integrated into graph Mode 2.
7. Graph-only Mode 1 is compared with context-aware Mode 2.
