# Critique-Focused NLP Expansion — Results and Reproducibility

**Project:** AMS 560 Group 7 — RetractGraph / Context-Aware Retraction Ancestry Tracker  
**Feature branch:** `feature/nlp-critique-v2`  
**Initial commit:** `6ba2f66` — `Add critique-focused NLP data expansion and evaluation`  
**Status:** Experiments complete; no deployment change made.

## 1. Research question

Can adding targeted, citation-context annotations improve recognition of **Critique** (the citing paper explicitly challenges the *specific cited work*) without significantly degrading classification of Reliance, Mention, and Unclear? We also performed a development-only comparison against a dedicated binary Critique detector.

**This study tests citation-label prediction, not whether graph filtering improves retrieval precision.** A predicted Critique is not proof that the ancestry edge is safe to remove.

## 2. Data and annotation protocol

The original gold-labeled dataset contained 600 instances with a frozen split of 390 train, 60 development validation, and 150 holdout. The original training split contained only **5 Critique** cases. These were labeled under the revised four-class guideline (v2.1).

A new pool of 400 citation-context candidates was sampled from the PostgreSQL `citation_contexts` table using explicit-contrast terms (250), potentially misleading contrast terms (100), and random controls (50). Sampling terms were used to find examples, **not** to assign labels. The process excluded citation pairs already represented in the original gold set; cited titles were present for all 400 rows. The annotation fields used the **first-pass AI-assisted labels accepted by a project member**. The second-pass revisions were **not** used. The annotations are **not** an independent, double-human-adjudicated gold standard.

**Approved 400-row label distribution:**

| Label | Instances |
|---|---:|
| Reliance | 207 |
| Mention | 83 |
| Critique | 34 |
| Unclear | 76 |
| **Total** | **400** |

The 400 new instances were partitioned using a seeded, approximately stratified and **grouped-by-normalized-context-sentence** procedure, with checks against overlapping citation IDs, DOI pairs, and duplicate contexts across partitions.

| Split | Total | Reliance | Mention | Critique | Unclear |
|---|---:|---:|---:|---:|---:|
| New training | 240 | 124 | 50 | 21 | 45 |
| New validation | 60 | 31 | 12 | 5 | 12 |
| New test | 100 | 52 | 21 | 8 | 19 |
| Expanded training (old + new) | **630** | **284** | **255** | **26** | **65** |
| Expanded validation (old + new) | 120 | 57 | 45 | 5 | 13 |

The previously examined original 150-row holdout was not used for training or selecting the improved model. **The new 100-row test set was evaluated once after development**, and is now considered opened/frozen for this project. Do not tune further models on that test set.

## 3. Models and experimental design

1. **Original four-class reference:** TF-IDF (cited title + context sentence) + class-balanced logistic regression, trained on the original 390-row training split.
2. **Expanded four-class classifier:** The **same architecture and input representation**, trained on 630 examples (390 original + 240 new). This isolates the effect of additional labeled data, subject to distribution and annotation-protocol changes.
3. **Dedicated binary Critique detector:** A separate TF-IDF + class-balanced logistic-regression pipeline trained on the 630 expanded training examples, predicting Critique versus all other labels with a preselected 0.50 threshold. Evaluated **only on the 60 new development-validation instances**; **not evaluated on the 100-row new test**.

No threshold sweep or repeated model selection using the new 100-row test was performed in these recorded experiments.

## 4. Frozen four-class test results

Both original and expanded four-class models were evaluated on the **same 100 new first-pass AI-assisted test instances**, including **8 Critique** cases.

| Metric | Original reference | Expanded four-class | Change |
|---|---:|---:|---:|
| Accuracy | 0.500 | 0.510 | +0.010 |
| Macro-F1 | **0.273** | **0.433** | **+0.160** |
| Weighted F1 | 0.429 | 0.499 | +0.070 |
| Reliance F1 | 0.64 | 0.62 | −0.02 |
| Mention F1 | 0.45 | 0.38 | −0.07 |
| Critique F1 | **0.00** | **0.40** | **+0.40** |
| Unclear F1 | 0.00 | 0.33 | +0.33 |

For the expanded four-class model's **Critique** class on the new test: precision **1.00** (2/2 predicted Critiques correct), recall **0.25** (2/8 actual Critiques found), F1 **0.40**. Six of the eight actual Critiques were missed. The apparent perfect precision rests on just **two** predicted examples and must not be generalized.

**Interpretation:** Rare-class metrics and macro-F1 improved relative to the original reference on this enriched test sample. Overall accuracy increased only one percentage point, and Reliance/Mention F1 declined. This does **not** establish strong four-class performance, reliable Critique filtering, or improved retrieval precision.

## 5. Binary detector — development-only comparison

The three detectors below were compared on the **same 60 new validation examples**, containing **five Critiques**. This table is **not** a final test evaluation for the binary model.

| Model | Critique precision | Critique recall | Critique F1 | TP | FP | FN | TN |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original four-class argmax | 0.000 | 0.000 | 0.000 | 0 | 0 | 5 | 55 |
| Expanded four-class argmax | 0.333 | 0.200 | 0.250 | 1 | 2 | 4 | 53 |
| Dedicated binary detector | **0.500** | **0.200** | **0.286** | 1 | 1 | 4 | 54 |

The binary detector eliminated one false positive relative to the expanded four-class model on development validation, but **did not improve recall**. Only five Critique cases were present; these results do not justify deploying the binary detector over the expanded four-class model.

## 6. Limitations and next steps

- **Annotation provenance:** New labels are AI-assisted and project-member-approved, not independently adjudicated by multiple human reviewers. Agreement with this annotation standard is not the same as independently established semantic correctness.
- **Distribution shift:** The new set deliberately overrepresents contrast-related contexts and difficult cases. Metrics on it are **not estimates of performance over all 1.7 million contexts**.
- **Small rare-class support:** Just eight Critique examples in the test and five in development validation; reported precision/recall are highly uncertain.
- **Target attribution:** An explicit criticism in the sentence may target a different referenced study than the paper attached to that row; the citation and title must be checked.
- **Data quality:** Some contexts are malformed or mismatched with titles. Grouping repeated context strings prevents one form of train/test leakage but does not establish correct citation attribution.
- **Model tradeoff:** Reliance and Mention F1 decreased on the new test; rare-class gains alone are not sufficient to claim better overall citation understanding.
- **System use:** Existing graph filtering removes paths for predicted Critique; no downstream precision/recall or false-removal study was conducted for the retrained model. The deployed model remains unchanged.
- **Future research:** Independently annotate a fresh test set enriched for verified Critique *and* natural-prevalence contexts, expand local sentence windows where available, measure confidence calibration, and assess how Critique predictions affect ancestry retrieval before deploying automatic path suppression.

## 7. Reproduce locally (Windows PowerShell)

From the repository root in the feature worktree:

```powershell
cd "C:\__GRAD\AMS 560\AMS560_G7_nlp_v2"
.\.venv\Scripts\Activate.ps1

# Generates the 390/60/150 original split and revised gold labels.
python .\nlp\prepare_matt_training_data.py
python .\nlp\prepare_gold_training_data.py

# Rebuild original reference model.
python .\nlp\train_baseline.py `
  --train .\nlp\data\gold_train.csv `
  --validation .\nlp\data\gold_validation.csv `
  --output .\nlp\artifacts\tfidf_logreg_gold_reference.joblib `
  --validation-predictions .\nlp\artifacts\gold_reference_validation.csv

# Requires the committed FIRST-PASS 400-row CSV; NO database access required.
python .\nlp\prepare_critique_v2_experiment.py

python .\nlp\train_baseline.py `
  --train .\nlp\data\critique_v2\experiment\expanded_train.csv `
  --validation .\nlp\data\critique_v2\experiment\expanded_validation.csv `
  --output .\nlp\artifacts\tfidf_logreg_critique_v2.joblib `
  --validation-predictions .\nlp\artifacts\critique_v2_expanded_val_predictions.csv

# Reproduce DEVELOPMENT validation; do not tune against the opened final test.
python .\nlp\compare_critique_v2.py --split validation
python .\nlp\train_binary_critique_v2.py
```

**Existing test results** were generated with `python .\nlp\compare_critique_v2.py --split test` and stored locally under `nlp/artifacts/critique_v2_comparison/test/`. That command is documented for reproducibility, **not** as an invitation to select additional models or thresholds based on the same test set. Datasets generated in `nlp/data/` and model artifacts in `nlp/artifacts/` are normally ignored by Git; the approved 400-row annotation CSV was deliberately force-added to the feature branch.

## 8. Files in the feature commit

- `nlp/data/critique_v2/critique_candidates_AI_annotated_v2_1.csv` — approved first-pass new annotations.
- `nlp/sample_critique_candidates.py` — read-only database candidate sampling (used to generate annotation sheets, not needed for reproducing splits once the approved CSV exists).
- `nlp/prepare_critique_v2_experiment.py` — split construction, label normalization, overlap checks, and combined datasets.
- `nlp/compare_critique_v2.py` — paired four-class validation/test comparison and saved predictions.
- `nlp/train_binary_critique_v2.py` — dedicated Critique-vs-non-Critique development experiment.

**Summary for presentation:** Adding 240 new training annotations (including 21 Critiques) increased the four-class model's test macro-F1 from **0.273 to 0.433** and Critique F1 from **0.00 to 0.40** on 100 held-out, AI-assisted annotated examples, but accuracy was nearly unchanged (**50% vs 51%**) and Critique recall remained just **25%**. A binary detector showed a small development-only precision gain but did not improve recall.


<!-- BEGIN DETERMINISTIC_ANCESTRY_COMPARISON_2026 -->
## Deterministic PostgreSQL ancestry comparison (expanded Critique model)

**Status:** integrated and measured on separate PostgreSQL databases; manual inspection of selected citation contexts is preliminary. **Do not interpret additional exclusions as a verified gain in retrieval precision.**

### Setup and controlled comparison

The original four-class TF-IDF/logistic-regression model was retained in PostgreSQL database `retractgraph`; the expanded four-class model was loaded into `retractgraph_v2`. Both databases use the same underlying citation graph (1,057,824 papers; 2,153,961 citation edges; 1,700,304 context rows), and all 4,100 predictions in each edge-label CSV matched existing database edges.

The `retracted_ancestry` materialized view was rebuilt in **both** databases using a deterministic shortest-path tie-breaker: `ROW_NUMBER() OVER (PARTITION BY source_doi, retracted_doi ORDER BY hop ASC, via_doi ASC NULLS FIRST)`. This retains one shortest path per `(source_doi, retracted_doi)` pair. When there are multiple equal-length two-hop paths, it consistently selects the lexicographically first `via_doi`. The three original indexes were recreated, including the unique index required by concurrent refresh. This change fixes nondeterministic path selection but does **not** preserve all equal-length alternatives.

The post-migration exports (`original_paths.csv`, `expanded_paths.csv`) were joined by `(source_doi, retracted_doi)` and independently checked for uniqueness and key coverage. Both files contained 8,725 unique matching entries; **zero** intermediate-DOI differences and **zero** hop differences remained.

| Measure | Original model | Expanded model |
|---|---:|---:|
| Predicted edges supplied to loader | 4,100 | 4,100 |
| Edge labels: Reliance | 1,833 | 1,708 |
| Edge labels: Mention | 2,158 | 2,254 |
| Edge labels: Critique | 13 | 23 |
| Unlabeled within the 4,100 supplied edges | 96 | 115 |
| Unique ancestry entries (materialized view) | 8,725 | 8,725 |
| Entries removed by Mode 2 | 27 | 39 |
| Source papers with at least one removed entry | 25 | 35 |
| Source papers with all recorded entries removed | 9 | 14 |

Paired removal outcomes after deterministic path selection:

| Original removal state | Expanded retained | Expanded removed |
|---|---:|---:|
| Retained | 8,684 | **14 newly removed** |
| Removed | **2 restored** | 25 |

Thus, the expanded model blocks **12 additional entries net** (39 versus 27; **44.4%** more blocked entries), but this is a change in filtering behavior, **not** a measured increase in correctness, precision, or recall. Six source papers became fully cleared and one formerly fully cleared source paper ceased to be fully cleared. These are *per recorded ancestry entries*, not a guarantee that every alternative two-hop path is free of Critique.

### Citation evidence review (case studies, not a representative evaluation)

1. **`10.1016/j.cell.2008.03.029` â†’ `10.1016/j.cell.2007.07.007` â†’ retracted `10.1105/tpc.020719`** (two hops): The available source-to-intermediate citation sentence begins, â€œThis is in contrast to a recent report â€¦â€ and contrasts the appearance of CHG methylation with an earlier study. The expanded model changes this leg from **Reliance** to **Critique**, while the second leg remains Reliance. This is **plausible Critique/contradiction** in the project's labeling scheme, although disagreement alone does not establish research misconduct or that the earlier paper was invalid. The paper's one recorded ancestry entry becomes blocked.

2. **`10.1105/tpc.112.106542` â†’ retracted `10.1104/pp.109.136812`** (direct): The available context says that localization constructs â€œwere constructed according to our previous study (Cai et al., 2009).â€ This is **methodological reuse/reference**, not an evident criticism. The expanded model changes the direct edge from **Reliance** to **Critique**, likely a **false-positive Critique classification** based on this evidence. Because the same source-to-intermediate edge is also used in the two-hop path ending at retracted `10.1104/pp.108.116194`, this changed label blocks *two* ancestry entries; those are not two independent pieces of linguistic evidence. The available intermediate-to-retracted sentence for the two-hop path references earlier work on plastid-encoded RNA polymerase-dependent transcript accumulation and does not obviously supply criticism.

These citation sentences were inspected in the project's `annotation/ancestry_edges.csv` snapshot. The evaluation was **qualitative** and limited to these selected examples. It does not measure the precision of the 14 new exclusions as a group. A proper estimate requires a defined random or stratified sample with independent human review and an explicit policy for when removing an ancestry path is appropriate.

### Caveats and next validation steps

- Path-level results refer to the single shortest representative ancestry path retained by the current materialized view. An alternative equal-hop path may have different citation intent. The deterministic fix controls repeatability, not the underlying all-path semantics.
- `Critique` is a citation-intent interpretation; it does not establish that a retracted article was properly acknowledged or that all methodological reliance was absent. In particular, filtering a route can create a false clearance.
- The expanded model's earlier targeted NLP test improved macro-F1 and detected some Critique examples, but that targeted, AI-assisted annotation set is **not an independent estimate of live graph-filter precision**. Avoid blending offline classifier metrics with these database filtering counts.
- Retest Mode 1 and Mode 2 latency after rebuilding the materialized view. The query predicates and index definitions are preserved, but performance equivalence must be measured rather than assumed.
- Preserve the paired CSV exports and run `nlp/compare_ancestry_exports.py` (included with this addendum) to reproduce entry-level counts. The PostgreSQL source and indexes are in `db/postgres/optimize.sql` and `db/postgres/migrations/deterministic_ancestry.sql`.
<!-- END DETERMINISTIC_ANCESTRY_COMPARISON_2026 -->
