# AMS 560 Citation-Context Annotation and Classifier Development Report

**Project:** Context-Aware Retraction Ancestry Tracker  
**Scope of this document:** Detailed internal record of the annotation, adjudication, gold-set construction, baseline training, transformer training, final holdout evaluation, and error analysis.  
**Purpose:** This version is intentionally more detailed than the final course report or presentation. It is designed to be truncated, summarized, or converted into slides later.

---

## 1. Executive Summary

The citation-classification component of the AMS 560 project was designed to distinguish how one biomedical paper uses another cited paper within a local citation context. The original four labels were:

- **Reliance**
- **Mention**
- **Critique**
- **Unclear / Insufficient Context**

The initial annotation phase revealed a major methodological problem. Two human annotators independently completed the same 600 citation contexts, but their label distributions were radically different. One annotator labeled 87.3% of the set as Reliance, while the other labeled 75.3% as Mention. Raw agreement was only **22.5%**, with **Cohen's kappa = 0.038**. The disagreement was not evenly distributed across labels: **403 of the 465 disagreements** were cases where one annotator selected Reliance and the other selected Mention.

This initially looked like an annotator-calibration problem, but closer inspection showed that the first annotation guide itself encouraged the discrepancy. The original Reliance definition treated a citation as Reliance whenever it supported a specific factual claim, even if the citation was only being used for ordinary scientific background. Because biomedical writing frequently attaches citations to factual background statements, that decision rule made Reliance an extremely broad category.

A systematic **Gemini 3.6 Flash** pass was then run on all 600 contexts using the original guide while hiding the human labels. Gemini produced **528 Reliance predictions (88.0%)**, closely matching the Reliance-heavy human interpretation. On the 403 major Reliance-versus-Mention disagreements, Gemini selected Reliance in **381 cases (94.5%)**. This did not establish that Reliance was objectively correct; rather, it demonstrated that the original instructions themselves strongly pushed a model toward Reliance. Gemini also marked 599 of 600 cases as High confidence, showing that its confidence field was not useful for prioritizing review under that prompt.

The guide was therefore revised. A first revision, v2.0, introduced a very strict "direct dependency" test. A small pilot showed that this overcorrected in the opposite direction: concrete source-specific experimental findings were being reduced to Mention if the citing paper did not literally depend on them for its own experimental design.

A second revision, **v2.1**, introduced the final operational distinction:

> **Reliance:** the citing context imports, attributes, adopts, compares, or otherwise uses a concrete contribution from the specific cited paper.

> **Mention:** the citation mainly supplies generic, canonical, field-level, or replaceable background/context.

This source-specificity rule produced a much more useful taxonomy. Gemini 3.6 Flash was then used in a structured adjudication pipeline that did **not** directly choose the final four-way label. Instead, it extracted a functional citation role, source-specificity signals, and confidence. Code deterministically mapped those structured outputs to the final label, with a second skeptical source-specificity pass for tentative Reliance cases.

The full v2.1 automated pass produced:

- **245 Reliance**
- **322 Mention**
- **10 Critique**
- **23 Unclear**

Only **37 of 600** rows were flagged for manual review. All 37 were inspected; 33 automated labels were confirmed and four were manually overridden. An additional fixed-seed stratified quality-control sample of 30 non-flagged rows was reviewed, with no further changes. The final adjudicated gold set contained:

| Final label | Count | Percent |
|---|---:|---:|
| Reliance | 246 | 41.0% |
| Mention | 319 | 53.2% |
| Critique | 9 | 1.5% |
| Unclear | 26 | 4.3% |
| **Total** | **600** | **100%** |

The existing 390/60/150 train/validation/holdout membership from the earlier Matt-labeled experiment was preserved exactly so that model comparisons would differ only in the labels, not in the split.

A TF-IDF logistic-regression baseline achieved **78.3% validation accuracy**, with F1 scores of **0.78 for Reliance** and **0.80 for Mention**. A DistilBERT classifier trained on the same 390/60 split achieved **73.3% validation accuracy**, with Reliance and Mention F1 scores of **0.74 each**. The baseline was therefore selected before opening the holdout set.

On the untouched 150-row gold holdout, the selected baseline achieved:

- **Accuracy:** 0.700
- **Weighted F1:** 0.692
- **Macro F1:** 0.366
- **Reliance F1:** 0.70
- **Mention F1:** 0.76
- **Critique F1:** 0.00
- **Unclear F1:** 0.00

The low macro-F1 reflects the extremely small rare classes. The training set contained only 5 Critique and 20 Unclear examples. The model's main practical success was the primary Reliance-versus-Mention distinction, while its main failure mode was exactly the subtle source-specificity boundary introduced by the revised annotation scheme.

---

# 2. Project Context

The broader project is a **Context-Aware Retraction Ancestry Tracker**. The system performs backward citation traversal through a biomedical citation graph and attempts to distinguish whether downstream papers meaningfully propagate work from cited papers, merely reference that work as background, criticize it, or provide too little context for a reliable classification.

The citation classifier therefore serves as a semantic layer on top of graph traversal. Graph structure alone can show that a citation path exists, but it cannot determine what the citation means. A citation from a downstream paper to a problematic or retracted ancestor has different implications depending on whether the downstream paper:

- adopts a method from the cited paper;
- repeats or relies on a specific reported result;
- cites it only as generic background;
- explicitly challenges it; or
- contains too little usable context to tell.

The initial research goal was therefore not just to classify citation sentences in isolation, but to build a label scheme useful for **context-aware retraction ancestry**.

This application-specific goal ultimately mattered when revising the annotation taxonomy. A definition that classified almost every factual citation as Reliance would make the context-aware graph behave too similarly to a graph-only system, while an overly strict definition of Reliance would miss downstream propagation of concrete findings.

---

# 3. Annotation Dataset and Evidence Restrictions

The annotation study used **600 citation-context rows**.

Each annotation item was keyed by an `annotation_id` and included the citation context plus metadata such as the cited-paper title and identifiers. The operational evidence rules intentionally restricted what could determine the label.

The primary evidence was:

1. the **citation context sentence**;
2. the **cited paper title**, when available.

The annotation process was designed to avoid leakage from upstream metadata. The following fields were not supposed to determine the gold label:

- Semantic Scholar citation intents;
- `is_influential`;
- retraction status;
- citation counts;
- model predictions.

The task also avoided routine full-paper lookup. If the local context did not provide enough information to infer the citation role, the appropriate label was **Unclear / Insufficient Context**.

This restriction was important because the eventual classifier would receive essentially the same local information. Gold labels based on additional evidence unavailable to the classifier would create an unfair learning problem.

---

# 4. Original Annotation Scheme (v1)

## 4.1 Original label definitions

The original guide defined the four categories as follows.

### Reliance

Reliance applied when the citing paper materially used information, findings, evidence, methods, data, theory, definitions, procedures, comparisons, or conclusions from the cited paper.

Examples included:

- using a cited finding as factual support;
- adopting a method;
- applying a definition;
- comparing results to prior work;
- using a cited result in an interpretation.

### Mention

Mention applied when the cited work was acknowledged, situated in the literature, or listed as related work without substantive dependence on a specific finding, method, definition, or conclusion.

Examples included:

- lists of prior studies;
- broad historical statements;
- general examples of work in an area;
- statements whose main function was to establish that research existed.

### Critique

Critique applied when the citing context explicitly challenged, contradicted, questioned, qualified, or identified a limitation in the cited work.

The original guide correctly warned that words such as "however" or "in contrast" were not sufficient by themselves; the criticism had to be directed at the cited work.

### Unclear / Insufficient Context

Unclear applied when:

- the sentence was truncated or malformed;
- essential surrounding text was missing;
- the sampled citation's role could not be identified;
- multiple labels remained equally plausible.

---

# 5. The Core Flaw in the Original Guide

The original guide contained a subtle but important asymmetry.

Its decision procedure effectively asked:

1. Is the context interpretable?
2. Is the cited paper being challenged?
3. If not, does the cited paper support a specific claim, method, comparison, interpretation, or conclusion?
4. If yes, label Reliance; otherwise Mention.

The guide also explicitly treated ordinary factual background statements as Reliance when the citation functioned as evidence for that statement.

For example, under v1 a statement structurally similar to:

> Breast cancer remains one of the most commonly diagnosed cancers worldwide [2].

could be Reliance if the citation supported the factual claim.

Likewise, grouped citations supporting a factual scientific claim could be Reliance even if they were functioning mainly as ordinary background literature.

The practical consequence was that **"factual support" and "meaningful propagation of a specific cited contribution" were collapsed into the same label**.

This is especially problematic in biomedical writing because scientific background sentences are normally citation-dense. A paper may cite sources for:

- canonical biological mechanisms;
- general disease prevalence;
- widely known gene functions;
- broad pathway descriptions;
- established field-level facts.

Under v1, many of those citations were pushed into Reliance even when the current paper did not meaningfully import a source-specific result.

This meant that the word **Reliance** suggested a stronger relationship than the operational rule actually required.

---

# 6. Initial Human Annotation Results

Two human annotators independently produced complete label sets for the 600 contexts.

The resulting distributions were dramatically different:

| Label | MR | MT |
|---|---:|---:|
| Reliance | 524 (87.3%) | 118 (19.7%) |
| Mention | 16 (2.7%) | 452 (75.3%) |
| Critique | 19 (3.2%) | 19 (3.2%) |
| Unclear | 41 (6.8%) | 11 (1.8%) |

Overall raw agreement was:

- **135 / 600 = 22.5%**

Cohen's kappa was:

- **κ = 0.038**

This is effectively near-zero chance-corrected agreement.

However, the confusion matrix showed that the disagreement was highly structured rather than random:

| MR ↓ / MT → | Reliance | Mention | Critique | Unclear |
|---|---:|---:|---:|---:|
| Reliance | 108 | **403** | 12 | 1 |
| Mention | 0 | 13 | 2 | 1 |
| Critique | 5 | 9 | 5 | 0 |
| Unclear | 5 | 27 | 0 | 9 |

Of the 465 human disagreements, **403 (86.7%)** were:

> MR = Reliance  
> MT = Mention

This was the central diagnostic result.

When Reliance and Mention were temporarily collapsed into one broad "ordinary/non-critical citation" category, human agreement rose to:

- **538 / 600 = 89.7%**

Therefore, the annotation exercise had not failed uniformly. The annotators mostly disagreed about **one conceptual boundary**: what should count as Reliance rather than Mention.

---

# 7. Gemini 3.6 Flash as a Diagnostic Audit

After the two completed human label sets were frozen, a systematic Gemini pass was used as a supplemental reviewer.

The model was:

- **`gemini-3.6-flash`**

The Gemini prompt exposed only permitted evidence:

- `annotation_id` for bookkeeping;
- `cited_title`;
- `context_sentence`.

It did **not** expose:

- either human label;
- human confidence;
- prior model predictions;
- hop;
- retraction information;
- Semantic Scholar intent fields.

Gemini was instructed using the original v1 annotation guide.

## 7.1 Gemini v1 distribution

The 600-row Gemini pass produced:

| Label | Gemini v1 |
|---|---:|
| Reliance | 528 (88.0%) |
| Mention | 19 (3.2%) |
| Critique | 7 (1.2%) |
| Unclear | 46 (7.7%) |

This was extremely close to the Reliance-heavy human interpretation.

Pairwise agreement was:

| Comparison | Raw agreement | Cohen's κ |
|---|---:|---:|
| MR vs MT | 22.5% | 0.038 |
| MR vs Gemini v1 | **88.8%** | **0.504** |
| MT vs Gemini v1 | 23.0% | 0.039 |

The key point is not that Gemini proved one human annotator "correct." Gemini was reading the same guide, so this result primarily demonstrated how strongly the guide itself encoded the Reliance-heavy interpretation.

## 7.2 The 403-row Reliance/Mention conflict

Among the 403 rows where:

- MR = Reliance
- MT = Mention

Gemini selected:

| Gemini v1 label | Count |
|---|---:|
| Reliance | **381** |
| Mention | 8 |
| Unclear | 13 |
| Critique | 1 |

Thus **94.5%** of the central disagreement bucket was classified as Reliance under a literal model application of the v1 guide.

This was strong evidence that the problem was not simply interpersonal inconsistency. The operational definitions themselves were encouraging Reliance whenever a citation supported a factual proposition.

## 7.3 Gemini confidence limitation

Gemini v1 returned:

- High confidence: **599**
- Medium confidence: **1**

This made the confidence field nearly useless for triage.

The lesson was important: model confidence cannot automatically be treated as a reliable uncertainty estimate, especially when the prompt itself contains a strong decision-rule bias.

---

# 8. Why the Original Scheme Was Not Useful Enough for Retraction Ancestry

The original scheme could be internally consistent and still be poorly matched to the project goal.

For a retraction-ancestry application, these two situations should not necessarily carry the same semantic weight:

### Generic background

> p53 is a tumor suppressor involved in many human cancers [1].

### Concrete propagation of a cited result

> Smith et al. reported that p53 loss increased drug resistance threefold [1].

Both statements use a citation as factual support. Under the original guide, both could become Reliance.

For retraction ancestry, however, the second relationship is more significant. It propagates a **specific reported contribution** from the cited source. The first is broad scientific background and could often be supported by many alternative sources.

If almost all factual background citations are labeled Reliance, the semantic layer provides little discrimination beyond the existence of the citation edge itself.

This motivated a change in the construct being operationalized.

---

# 9. Guide v2.0: First Attempt at Repair

The first revised guide attempted to distinguish:

- **direct dependency** on a cited contribution;
- ordinary **background/context**.

The central test was roughly:

> If this specific cited paper were removed and replaced by another credible source supporting the same general fact, would the citing paper's method, argument, interpretation, or design materially change?

This fixed the broad-v1 problem in principle, but a small test exposed an overcorrection.

For the first three rows, v2.0 produced:

- ANN-0001 → Mention
- ANN-0002 → Mention
- ANN-0003 → Mention

ANN-0003 was the decisive counterexample. Its context explicitly described a concrete experimental result by Duxbury and colleagues: EphA2 siRNA reduced tumor growth and metastasis.

Even if the citing paper was not methodologically dependent on the Duxbury study, it was still **propagating a specific experimental finding from a specific source**.

Calling this only Mention would make the ancestry system too conservative.

The v2.0 dependency test was therefore rejected before a full 600-row run was used as the final scheme.

---

# 10. Guide v2.1: Source-Specific Contribution

The final revision used a middle-ground rule.

## 10.1 Core definition

### Reliance

A citation is Reliance when the context uses a **concrete contribution from the specific cited paper**, including:

- a specific empirical finding;
- a quantitative result;
- a specific mechanistic conclusion;
- a method, protocol, dataset, model, procedure, or algorithm;
- a definition, threshold, criterion, or taxonomy;
- a specific prior result in a substantive comparison;
- a specific finding that motivates a hypothesis, design choice, interpretation, or conclusion.

### Mention

A citation is Mention when it mainly supplies:

- generic scientific background;
- canonical field knowledge;
- broad statements about what is known;
- ordinary disease or mechanism background;
- lists of previous studies;
- literature positioning;
- replaceable support for a general fact.

The revised question became:

> **Is the context using something concrete and source-specific from this cited paper, or is the citation mainly supporting generic/background knowledge?**

This rule preserved meaningful concrete findings as Reliance without making every cited factual statement Reliance.

---

# 11. Functional Taxonomy in v2.1

Instead of asking Gemini to directly choose one of four labels, v2.1 decomposed the task into functional categories.

The functional categories were:

1. `method_adoption`
2. `definition_or_criterion_adoption`
3. `specific_empirical_result`
4. `specific_quantitative_result`
5. `specific_mechanistic_conclusion`
6. `substantive_comparison`
7. `hypothesis_design_or_interpretation_basis`
8. `generic_background`
9. `literature_positioning`
10. `critique_or_limitation`
11. `insufficient_context`

This decomposition was important because it made the adjudication process more auditable.

For example:

- `method_adoption` naturally maps to Reliance;
- `generic_background` naturally maps to Mention;
- `critique_or_limitation` maps to Critique;
- `insufficient_context` maps to Unclear.

The model therefore did not simply receive a four-way label prompt and freely choose the final target.

---

# 12. Structured Gemini v2.1 Adjudication

The v2.1 pipeline used Gemini 3.6 Flash as a structured reviewer.

For each row, the first pass extracted:

- whether the context was interpretable;
- a primary functional role;
- whether a challenge was directed at the cited work;
- whether the context contained a source-specific contribution;
- confidence;
- a short reason.

A deterministic Python mapping then converted these features to a tentative label.

For tentative Reliance cases, the script ran a **second independent source-specificity check**. This second pass asked whether the sentence actually imported a concrete contribution from the cited source or was merely generic/background support.

This design addressed two earlier problems:

1. v1 allowed direct four-way classification to collapse into Reliance;
2. v2.0 used an overly strict dependency test.

The v2.1 second pass was not asking whether the citing paper would "collapse" without the cited paper. Instead, it asked whether the citation conveyed a specific source-level contribution.

---

# 13. v2.1 Pilot Test

Before running all 600 rows, v2.1 was tested on the first 20 contexts.

The resulting distribution was:

| Label | Count |
|---|---:|
| Reliance | 9 |
| Mention | 7 |
| Unclear | 3 |
| Critique | 1 |

The function distribution was:

| Function | Count |
|---|---:|
| generic_background | 7 |
| specific_empirical_result | 4 |
| insufficient_context | 3 |
| specific_mechanistic_conclusion | 3 |
| specific_quantitative_result | 1 |
| critique_or_limitation | 1 |
| hypothesis/design/interpretation basis | 1 |

The important result was qualitative rather than merely numerical.

Examples behaved as intended:

- ANN-0001: generic CpG methylation background → Mention
- ANN-0002: truncated context → Unclear
- ANN-0003: concrete EphA2 siRNA finding → Reliance

This showed that the new distinction was not simply forcing a predetermined class balance. It was separating generic background from source-specific findings.

---

# 14. Full v2.1 Automated Pass

The complete 600-row v2.1 run produced:

| v2.1 auto label | Count | Percent |
|---|---:|---:|
| Reliance | 245 | 40.8% |
| Mention | 322 | 53.7% |
| Critique | 10 | 1.7% |
| Unclear | 23 | 3.8% |

The functional categories were:

| Functional category | Count |
|---|---:|
| generic_background | 268 |
| specific_empirical_result | 107 |
| specific_mechanistic_conclusion | 70 |
| literature_positioning | 50 |
| method_adoption | 35 |
| insufficient_context | 21 |
| substantive_comparison | 15 |
| hypothesis/design/interpretation basis | 12 |
| critique_or_limitation | 10 |
| specific_quantitative_result | 9 |
| definition_or_criterion_adoption | 3 |

This distribution was much more plausible for the project than either:

- the v1 result of approximately 88% Reliance; or
- the overly conservative v2.0 pilot.

Most importantly, the model was not merely producing a balanced label distribution. It was assigning meaningful intermediate functions.

---

# 15. How v2.1 Resolved the Original Human Conflict

The major original human disagreement bucket contained 403 rows:

- MR = Reliance
- MT = Mention

The **final gold labels** for those rows were:

| Final label | Count |
|---|---:|
| Mention | **255** |
| Reliance | **143** |
| Unclear | 4 |
| Critique | 1 |

This result is useful because it does not simply declare either original human interpretation correct.

Instead, v2.1 effectively split the disputed bucket into:

- generic/background factual support → Mention;
- concrete source-specific contribution → Reliance.

The final gold set therefore represented a revised construct rather than a majority vote between the original labels.

---

# 16. Manual Review and Final Gold-Set Construction

The v2.1 script flagged **37 of 600 rows** for review because of uncertainty or internal inconsistency.

All 37 were manually inspected.

Results:

- **33** automated labels were confirmed;
- **4** were manually overridden.

The four overrides were:

| Annotation ID | v2.1 auto | Final | Reason |
|---|---|---|---|
| ANN-0069 | Mention | Unclear | Context was truncated; the sampled citation role was not defensible. |
| ANN-0111 | Critique | Unclear | The phrase "this interaction" lacked an antecedent and did not clearly establish the sampled cited paper's role. |
| ANN-0344 | Mention | Reliance | Prior RDR6 findings explicitly motivated inclusion of the `rdr6` mutant in the experimental design. |
| ANN-0451 | Mention | Unclear | The sentence mainly reported the current paper's TIM4/RUBCN findings and did not identify the sampled cited paper's role well enough. |

An additional fixed-seed stratified QC sample of **30 non-flagged rows** was reviewed:

- 15 predicted Reliance;
- 15 predicted Mention.

No additional overrides were required.

---

# 17. Final Gold Set

After review, the final `gold_set_600.csv` distribution was:

| Gold label | Count | Percent |
|---|---:|---:|
| Reliance | **246** | **41.0%** |
| Mention | **319** | **53.2%** |
| Critique | **9** | **1.5%** |
| Unclear | **26** | **4.3%** |
| **Total** | **600** | **100%** |

The final file preserves provenance columns including:

- original human labels;
- original human confidence;
- Gemini v1 label/reason;
- v2.1 functional category;
- v2.1 source-specificity decisions;
- v2.1 review flag;
- QC indicator;
- adjudication method;
- adjudication notes;
- final `gold_label`;
- compatibility `label` column.

This makes the final dataset auditable rather than replacing earlier labels.

---

# 18. Important Methodological Interpretation

The original human-human agreement statistics remain valid and should not be recomputed using the revised automated/adjudicated labels.

The original agreement describes what happened when two humans independently applied the first operational scheme:

- raw agreement = 22.5%;
- Cohen's κ = 0.038.

The final gold set represents a **post-pilot revised annotation construct**.

Therefore, the appropriate methodological narrative is:

1. initial independent annotation exposed systematic disagreement;
2. disagreement analysis localized the problem to Reliance versus Mention;
3. a blind Gemini 3.6 Flash audit showed that the original guide itself strongly pushed toward Reliance;
4. the operational definition was revised;
5. the revised scheme was tested;
6. the full set was re-adjudicated using structured Gemini-assisted function extraction and deterministic mapping;
7. flagged rows and a separate QC sample received human review;
8. the revised labels were frozen as the final gold set.

The final labels should **not** be described as 600 independently double-human-annotated v2.1 labels. They are an LLM-assisted adjudicated gold set built on top of the completed human annotation study and subsequent rule revision.

---

# 19. Annotation Limitations

## 19.1 The original taxonomy was underspecified

The biggest limitation was not simply low annotator agreement. The label definitions did not cleanly separate:

- factual support;
- background context;
- source-specific propagation;
- direct methodological or interpretive use.

This made two different interpretations of Reliance defensible.

## 19.2 Guide revision occurred after observing disagreement

The v2.1 rule was developed after inspecting the original annotation conflict.

This is appropriate for a pilot/adjudication workflow, but it means the revised scheme was informed by observed failure cases. The final guide should therefore be described as the result of calibration and error analysis, not as a preregistered taxonomy.

## 19.3 LLM-assisted adjudication can introduce model bias

Gemini 3.6 Flash was useful for systematic review and structured function extraction, but its outputs are not equivalent to an additional independent human annotator.

The v1 experiment demonstrated exactly why this matters: the model reproduced the bias encoded in the guide.

The final v2.1 workflow reduced this risk by:

- separating function extraction from final label assignment;
- using deterministic mapping;
- adding a second source-specificity check for tentative Reliance cases;
- flagging internally inconsistent cases;
- manually reviewing all flagged cases;
- manually reviewing an additional stratified QC sample.

Nevertheless, the final set remains **LLM-assisted**.

## 19.4 Local citation context is sometimes insufficient

The dataset intentionally restricts evidence to the local citation context and cited-paper title.

Some sentences are:

- truncated;
- grammatically incomplete;
- ambiguous about which citation supports which clause;
- extracted from grouped citations;
- dependent on surrounding paragraphs.

The Unclear category is therefore necessary and should not be interpreted as annotation failure.

## 19.5 Rare classes remain rare

The final 600-row gold set contains only:

- 9 Critique rows;
- 26 Unclear rows.

This class imbalance becomes a major modeling limitation.

## 19.6 Combined sample proportions do not necessarily equal natural prevalence

The original annotation design included both representative and targeted examples. The targeted component was intended to enrich difficult or rare relations.

Therefore, the final combined 600-row class proportions should not automatically be interpreted as the true prevalence of citation relations in the full biomedical graph.

---

# 20. Train / Validation / Holdout Construction

The earlier Matt-label modeling pipeline already had a reproducible split:

- **Train:** 390
- **Validation:** 60
- **Holdout:** 150

Rather than generate a new split after adjudication, the same annotation IDs were preserved exactly.

This had an important methodological advantage:

> Differences between the earlier and revised experiments could be attributed to the revised labels rather than to different train/test membership.

The gold split distributions were:

## Training set: 390

| Label | Count |
|---|---:|
| Mention | 205 |
| Reliance | 160 |
| Unclear | 20 |
| Critique | 5 |

## Validation set: 60

| Label | Count |
|---|---:|
| Mention | 33 |
| Reliance | 26 |
| Unclear | 1 |
| Critique | 0 |

## Holdout set: 150

| Label | Count |
|---|---:|
| Mention | 81 |
| Reliance | 60 |
| Unclear | 5 |
| Critique | 4 |

The validation set is useful for Reliance/Mention model selection but is weak for rare-class evaluation because it contains no Critique examples and only one Unclear example.

This is why four-class validation macro-F1 must be interpreted cautiously.

---

# 21. TF-IDF + Logistic-Regression Baseline

The baseline used the existing pipeline based on:

- cited title + citation context;
- TF-IDF text features;
- logistic regression.

It was trained on the 390-row gold training split and evaluated on the 60-row gold validation split.

## 21.1 Validation results

| Metric | Value |
|---|---:|
| Accuracy | **0.783** |
| Four-class macro-F1 | 0.394 |
| Reliance precision | 0.75 |
| Reliance recall | 0.81 |
| Reliance F1 | **0.78** |
| Mention precision | 0.81 |
| Mention recall | 0.79 |
| Mention F1 | **0.80** |

Validation confusion matrix:

| Gold ↓ / Prediction → | Reliance | Mention | Critique | Unclear |
|---|---:|---:|---:|---:|
| Reliance | 21 | 5 | 0 | 0 |
| Mention | 7 | 26 | 0 | 0 |
| Critique | 0 | 0 | 0 | 0 |
| Unclear | 0 | 1 | 0 | 0 |

The four-class macro-F1 of 0.394 appears low because:

- Critique has zero validation support;
- Unclear has only one example.

For the main Reliance/Mention distinction, the baseline performed much better, with F1 scores around 0.79.

---

# 22. DistilBERT Transformer Training

A lightweight transformer was then trained on the **same 390-row gold training split** and evaluated on the same 60-row validation split.

The model checkpoint loaded was:

- **`distilbert-base-uncased`**

Training ran on:

- **CUDA / GPU**

The script was run with its existing default hyperparameters for five epochs.

Training progression:

| Epoch | Train loss | Validation macro-F1 |
|---|---:|---:|
| 1 | 1.3561 | 0.2897 |
| 2 | 1.2476 | 0.3157 |
| 3 | 1.2135 | **0.3697** |
| 4 | 1.0814 | 0.3682 |
| 5 | 1.0271 | 0.3447 |

The best checkpoint was therefore **epoch 3**.

## 22.1 Best transformer validation report

| Label | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| Reliance | 0.64 | **0.88** | 0.74 | 26 |
| Mention | **0.88** | 0.64 | 0.74 | 33 |
| Critique | 0.00 | 0.00 | 0.00 | 0 |
| Unclear | 0.00 | 0.00 | 0.00 | 1 |

Overall:

- **Accuracy:** 0.733
- **Macro-F1:** approximately 0.370

Transformer confusion matrix:

| Gold ↓ / Prediction → | Reliance | Mention | Critique | Unclear |
|---|---:|---:|---:|---:|
| Reliance | 23 | 3 | 0 | 0 |
| Mention | 12 | 21 | 0 | 0 |
| Critique | 0 | 0 | 0 | 0 |
| Unclear | 1 | 0 | 0 | 0 |

The transformer achieved high Reliance recall but overpredicted Reliance, converting 12 of 33 Mention examples into Reliance.

---

# 23. Baseline vs Transformer Model Selection

The two models were compared **before opening the holdout set**.

| Model | Validation accuracy | Reliance F1 | Mention F1 |
|---|---:|---:|---:|
| **TF-IDF + logistic regression** | **78.3%** | **0.78** | **0.80** |
| DistilBERT | 73.3% | 0.74 | 0.74 |

The simpler TF-IDF baseline outperformed DistilBERT on the available validation set.

This is not surprising given the very small training set:

- only 390 training rows total;
- only 5 Critique rows;
- only 20 Unclear rows.

A pretrained transformer has much higher capacity, but the task-specific fine-tuning signal was limited.

The TF-IDF logistic-regression model was therefore selected as the final classifier **before** the 150-row gold holdout was opened.

This preserves the methodological role of the holdout as a final evaluation set rather than another development set.

---

# 24. Final Holdout Evaluation

The selected baseline was evaluated once on the untouched 150-row gold holdout.

## 24.1 Final metrics

| Metric | Final holdout |
|---|---:|
| Accuracy | **0.700** |
| Weighted F1 | **0.692** |
| Macro F1 | **0.366** |
| Reliance F1 | **0.70** |
| Mention F1 | **0.76** |
| Critique F1 | **0.00** |
| Unclear F1 | **0.00** |

Full per-class report:

| Label | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| Reliance | 0.65 | 0.75 | 0.70 | 60 |
| Mention | 0.79 | 0.74 | 0.76 | 81 |
| Critique | 0.00 | 0.00 | 0.00 | 4 |
| Unclear | 0.00 | 0.00 | 0.00 | 5 |

Confusion matrix:

| Gold ↓ / Prediction → | Reliance | Mention | Critique | Unclear |
|---|---:|---:|---:|---:|
| Reliance | 45 | 12 | 0 | 3 |
| Mention | 19 | 60 | 0 | 2 |
| Critique | 2 | 2 | 0 | 0 |
| Unclear | 3 | 2 | 0 | 0 |

The classifier correctly identified:

- 45 / 60 Reliance cases;
- 60 / 81 Mention cases.

Across the two dominant classes, it correctly classified 105 of 141 examples.

---

# 25. Why Macro-F1 Is Low

The macro-F1 of 0.366 is substantially lower than accuracy or weighted F1 because macro-F1 weights every class equally.

The rare classes were poorly learned:

- Critique: 0 / 4 correct;
- Unclear: 0 / 5 correct.

The training split contained only:

- **5 Critique examples**
- **20 Unclear examples**

Therefore, the final system should not be presented as a reliable four-class classifier across all relations.

The more defensible claim is:

> The classifier achieved useful performance on the dominant and project-critical **Reliance-versus-Mention** distinction, while Critique and Unclear remained data-limited rare classes.

---

# 26. Holdout Error Analysis

The holdout contained:

- **105 correct predictions**
- **45 errors**

Error directions were:

| Error category | Count |
|---|---:|
| Mention → Reliance | **19** |
| Reliance → Mention | **12** |
| Unclear missed | 5 |
| Critique missed | 4 |
| Reliance → Unclear | 3 |
| Mention → Unclear | 2 |

Thus:

- **31 / 45 errors = 68.9%**

were exactly the Reliance/Mention distinction.

This is important because the main model failure is not arbitrary. It is the same semantic boundary that originally caused annotation difficulty.

---

# 27. Functional Analysis of Model Errors

The v2.1 functional annotations make the classifier's errors interpretable.

## 27.1 Mention incorrectly predicted as Reliance

Of the 19 Mention → Reliance errors:

- **18 / 19** were `generic_background`.

This indicates that the lexical baseline often sees scientific factual language and treats it as a stronger relationship than the revised taxonomy allows.

## 27.2 Reliance incorrectly predicted as Mention

The 12 Reliance → Mention errors were:

- 6 `specific_empirical_result`
- 4 `specific_mechanistic_conclusion`
- 1 `specific_quantitative_result`
- 1 `substantive_comparison`

This is almost the mirror image of the previous failure.

The model sometimes fails to recognize that a sentence is not merely discussing a scientific fact, but attributing a concrete result or mechanism to the specific cited source.

---

# 28. Accuracy by Functional Category

Holdout accuracy by v2.1 functional type was:

| Function | Correct / Total | Accuracy |
|---|---:|---:|
| method_adoption | 8 / 8 | **100.0%** |
| literature_positioning | 9 / 10 | **90.0%** |
| specific_empirical_result | 20 / 27 | 74.1% |
| generic_background | 50 / 70 | 71.4% |
| specific_mechanistic_conclusion | 13 / 19 | 68.4% |
| hypothesis/design/interpretation basis | 2 / 3 | 66.7% |
| substantive_comparison | 2 / 3 | 66.7% |
| specific_quantitative_result | 1 / 2 | 50.0% |
| critique_or_limitation | 0 / 4 | 0.0% |
| insufficient_context | 0 / 4 | 0.0% |

The easiest categories for TF-IDF were those with strong lexical cues:

- explicit methods;
- obvious literature-positioning language.

The harder categories required interpreting **source specificity** rather than just topic words.

---

# 29. Confidence Behavior

The final baseline's mean prediction confidence was:

- correct predictions: **0.473**
- incorrect predictions: **0.432**

Median confidence was:

- correct: **0.469**
- incorrect: **0.424**

This suggests that confidence contains some useful information.

However, because the holdout has now been opened, these observations must **not** be used to tune a confidence threshold while still reporting the same holdout as an untouched final test.

If the deployed system eventually uses confidence-based review or abstention, the threshold should be selected using:

- validation data;
- a separate calibration set; or
- a new future sample.

---

# 30. Modeling Limitations

## 30.1 Small training set

Only 390 examples were available for training.

For a four-class semantic relation task, this is very small.

## 30.2 Severe rare-class imbalance

Training counts:

- Mention: 205
- Reliance: 160
- Unclear: 20
- Critique: 5

The classifier never learned useful Critique behavior and performed poorly on Unclear.

## 30.3 Source-specificity requires more than keywords

The final Reliance/Mention boundary often requires reasoning about whether the sentence attributes a contribution to a **specific source**.

TF-IDF represents word occurrence but not deeper semantic relationships.

This explains why it can perform well on:

- explicit method phrases;
- obvious literature-review phrases;

while struggling with:

- generic biological statements that sound important;
- specific mechanistic findings that use similar vocabulary.

## 30.4 Transformer capacity did not overcome limited supervision

DistilBERT had richer semantic capacity but less task-specific signal than needed.

The validation results suggest that the fine-tuned model became more Reliance-sensitive without gaining enough precision.

## 30.5 Local context remains an information bottleneck

Even an ideal classifier cannot infer citation function when the extracted sentence is malformed or omits the clause that identifies the sampled citation's role.

---

# 31. What Should and Should Not Be Claimed

## Appropriate claims

The project can reasonably claim that:

- the initial annotation experiment uncovered a systematic taxonomy problem;
- the disagreement was concentrated at the Reliance/Mention boundary rather than being uniformly random;
- Gemini 3.6 Flash helped diagnose that the original guide structurally favored Reliance;
- the revised v2.1 taxonomy separated concrete source-specific contributions from generic/background citation;
- an auditable LLM-assisted adjudication workflow produced a revised 600-row gold set;
- TF-IDF logistic regression outperformed DistilBERT on the fixed development split;
- the selected baseline achieved 70.0% accuracy and 0.692 weighted F1 on the final holdout;
- performance was materially stronger on Reliance and Mention than on rare Critique and Unclear classes;
- most errors were concentrated at the source-specificity boundary.

## Claims to avoid

Avoid stating that:

- the final 600 v2.1 labels were independently annotated twice by humans;
- Gemini acted as a human annotator;
- the 600-row label proportions represent natural class prevalence in the entire citation graph;
- the classifier reliably recognizes Critique;
- the classifier reliably recognizes Unclear;
- 70% accuracy means all semantic relations are equally well solved;
- the holdout can now be used for further tuning without losing its status as the final test set.

---

# 32. Recommended Methodology Wording for the Final Report

The following wording can be shortened for the final paper:

> Two human annotators completed independent label sets for 600 biomedical citation contexts using an initial four-class scheme: Reliance, Mention, Critique, and Unclear. Initial agreement was low (22.5%, Cohen's κ = 0.038), with 403 of 465 disagreements concentrated in the Reliance-versus-Mention boundary. Analysis showed that the original guideline treated ordinary factual support as Reliance, making the class excessively broad. A blind Gemini 3.6 Flash audit using the same guide reproduced this Reliance-heavy interpretation, indicating that the disagreement reflected an ambiguity in the operational definition rather than simply random annotator inconsistency.
>
> The guide was revised to distinguish concrete source-specific contributions from generic or replaceable background support. Under the final v2.1 scheme, Reliance captures specific empirical, quantitative, mechanistic, methodological, definitional, comparative, or design-relevant contributions from the cited source, while Mention captures generic background and literature positioning. The 600 contexts were re-adjudicated using structured Gemini-assisted function extraction, deterministic label mapping, a second source-specificity check for tentative Reliance cases, and targeted human review. All 37 automatically flagged cases were reviewed, four labels were overridden, and an additional stratified 30-row QC sample produced no further changes.
>
> The resulting gold set contained 246 Reliance, 319 Mention, 9 Critique, and 26 Unclear contexts. We preserved the original 390/60/150 train/validation/holdout membership. A TF-IDF logistic-regression baseline outperformed a DistilBERT classifier on the fixed development split and was therefore selected before opening the holdout set. On the 150-row final holdout, the baseline achieved 70.0% accuracy and 0.692 weighted F1, with F1 scores of 0.70 for Reliance and 0.76 for Mention. Critique and Unclear remained poorly learned because of their limited representation in the training data.

---

# 33. Recommended Presentation Narrative

A presentation can compress the process into five stages.

### 1. We started with a four-class citation-intent scheme

Reliance / Mention / Critique / Unclear.

### 2. Human agreement exposed a problem

- 22.5% agreement
- κ = 0.038
- 403 disagreements were Reliance vs Mention

The disagreement was systematic, not random.

### 3. We discovered that the guide was the problem

The original rule treated ordinary factual support as Reliance.

A blind Gemini 3.6 Flash pass using the same guide also produced approximately 88% Reliance.

### 4. We revised the construct

Final rule:

> concrete source-specific contribution → Reliance  
> generic/background/context → Mention

Structured Gemini-assisted adjudication + deterministic mapping + human review produced the final gold set.

### 5. We trained and compared models

- TF-IDF logistic regression: better development performance
- DistilBERT: slightly worse on the small training set
- final TF-IDF holdout accuracy: 70%
- main success: Reliance vs Mention
- main weakness: Critique/Unclear scarcity and source-specificity errors

---

# 34. Reproducibility Artifacts

The following artifacts document the process.

## Annotation and adjudication

- `annotation_guide_v2_1.md`
- `annotation_set_600_MR.csv`
- `annotation_set_600_MT.csv`
- `gemini_annotations_600.csv`
- `gemini_v2_1_annotations_600.csv`
- `gold_set_600.csv`
- `gold_set_600_adjudication_summary.md`

## Scripts

- `annotate_geminiv2_1.py`
- `prepare_gold_training_data.py`
- `train_baseline.py`
- `train_transformer.py`
- `evaluate_baseline_on_gold.py`

## Prepared data

- `gold_train.csv`
- `gold_validation.csv`
- `gold_holdout.csv`

## Model / evaluation outputs

- `tfidf_logreg_gold.joblib`
- `baseline_gold_validation_predictions.csv`
- `transformer_gold/`
- `baseline_gold_holdout/predictions.csv`
- `baseline_gold_holdout/metrics.json`
- `baseline_gold_holdout/confusion_matrix.csv`
- `baseline_gold_holdout_error_analysis.csv`
- `baseline_gold_holdout_error_analysis.md`

---

# 35. Final Takeaway

The most important result of the NLP work is not simply that one classifier achieved 70% accuracy.

The annotation process revealed that **the meaning of Reliance had to be operationalized carefully before model performance could be interpreted at all**.

The original guide conflated ordinary factual citation with stronger propagation of a specific cited contribution. This created extreme Reliance/Mention disagreement and an artificially Reliance-heavy interpretation. The revised v2.1 scheme produced a conceptually stronger distinction that better matches the purpose of context-aware retraction ancestry.

The modeling results then exposed the next limitation:

> even after the taxonomy was improved, the distinction between generic background and a source-specific propagated finding remained the primary classification challenge.

This is a useful project finding in its own right. Graph traversal can identify citation paths cheaply, but adding semantic citation context is not a trivial filter. The difficult cases are precisely those where similar scientific language can express very different citation functions.

The final system therefore provides meaningful context for the dominant Reliance/Mention distinction, while the evaluation also clearly identifies where additional labeled data, richer context, or future modeling work would be required.
