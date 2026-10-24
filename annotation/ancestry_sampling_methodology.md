# Ancestry-Relevant Annotation Sampling Methodology

## 1. Purpose

This document records the methodology that led from the full citation-context dataset to the final 600-item human annotation sample used for citation-context classification in the AMS 560 project.

The key methodological change was to restrict semantic annotation and model inference to citation relationships that can actually affect the system's **context-aware retraction ancestry mode**, rather than attempting to classify every citation context in the full graph.

The citation labels remain:

- **Reliance**
- **Mention**
- **Critique**
- **Unclear / Insufficient Context**

The annotation task remains a **context-level classification task**. This document focuses on how the relevant population was identified and sampled.

---

## 2. Original Citation-Context Population

The original `large_sample_v1_1000` dataset contains a large citation graph centered on 1,000 selected papers.

The main context export contains approximately:

- **2.35 million valid citation edges**
- **1.84 million citation-context rows**
- approximately **955,000 citation IDs with at least one extracted context**

The original annotation plan sampled from this full citation-context population.

That approach would support a general citation-intent classifier, but it was broader than necessary for the final application. Most citation relationships in the graph never participate in a path from a queryable paper to a retracted ancestor and therefore cannot affect the semantic output of the ancestry system.

---

## 3. Why the Annotation Scope Was Narrowed

The system supports two conceptual ancestry modes:

### Mode 1: Graph-only ancestry

Mode 1 determines whether a paper reaches a retracted paper within the supported citation depth using citation-graph structure alone.

For example:

```text
Paper A -> Paper B -> Retracted Paper C
```

Mode 1 can return this ancestry relationship without knowing whether either citation represents reliance, mention, or critique.

### Mode 2: Context-aware ancestry

Mode 2 uses the same graph structure but supplements ancestry paths with semantic information about how each citation is used.

For example:

```text
Paper A -> Paper B          Reliance
Paper B -> Retracted C      Critique
```

The semantic citation labels matter only for citation relationships that can appear in a retracted-ancestry path.

Therefore, classifying every citation context in the entire graph would spend annotation and inference resources on many edges that can never change a Mode 2 result.

The annotation scope was consequently narrowed to the **ancestry-relevant citation population**.

---

## 4. Construction of the Ancestry-Relevant Population

The database-side ancestry extraction identifies citation relationships that participate in supported retracted-ancestry paths.

The resulting file is:

```text
ancestry_edges_to_annotate.csv
```

Each row represents one extracted citation context associated with an ancestry-relevant citation relationship.

The file contains fields including:

- `citation_id`
- `source_doi`
- `cited_doi`
- `context_sentence`
- `hop`
- `edge_role`
- `retraction_severity`
- `classified_intent`

The `classified_intent` field is initially blank and is intended to be populated after model inference.

### Edge roles

The ancestry extraction assigns one of three roles:

- `direct_retracted`
- `hop2_mid_to_retracted`
- `hop2_source_to_mid`

These roles describe where a citation relationship occurs within a one-hop or two-hop ancestry path.

They are useful for sampling and downstream analysis but are **not evidence for the manual semantic label**.

---

## 5. Correction of Ancestry Duplication

An earlier ancestry extraction used a `UNION ALL`-style construction that could count the same ancestry relationship multiple times when the same source/retracted pair was reachable through duplicate path records.

The ancestry extraction was corrected so that the shortest supported hop is retained for each relevant source/retracted pairing.

After this correction, the ancestry annotation file contains:

- **8,210 citation-context rows**
- **4,102 unique `citation_id` values**
- approximately **4,100 unique source-to-cited DOI pairs**

This distinction is important:

> The file contains 8,210 **context instances**, not 8,210 unique citation edges.

A single citation edge may be discussed multiple times in the citing paper and can therefore have multiple extracted context sentences.

In the ancestry file:

- 4,102 unique citation IDs appear across 8,210 context rows;
- 1,520 citation IDs have more than one context;
- some citation IDs have many repeated citation contexts.

Therefore, raw row sampling would overrepresent citation relationships that happen to have many extracted contexts.

---

## 6. Why Sampling Is Performed at the Citation-ID Level

The human gold dataset is intended to contain a diverse set of citation relationships.

If 600 rows were sampled directly from the 8,210 context rows, citation edges with many context sentences would have a higher probability of appearing multiple times.

To avoid this, the sampling unit is the:

```text
citation_id
```

The procedure is:

```text
8,210 ancestry-relevant context rows
        ↓
group by citation_id
        ↓
4,102 unique citation relationships
        ↓
sample 600 unique citation IDs
        ↓
select one context sentence per sampled citation ID
        ↓
600 human annotation items
```

This gives every selected annotation item a distinct citation relationship.

The resulting manual labels are still **context-level labels**, because the annotator labels the particular context sentence shown in the worksheet.

---

## 7. Final 600-Item Sampling Design

The final gold annotation set contains two sampling strata.

### 7.1 Representative subset: 450 items

The representative subset contains **450 unique citation IDs** sampled from the ancestry-relevant citation-edge population.

Sampling is stratified approximately according to the observed `edge_role` distribution.

The quotas are:

| Edge role | Representative items |
|---|---:|
| `hop2_source_to_mid` | 268 |
| `direct_retracted` | 110 |
| `hop2_mid_to_retracted` | 72 |
| **Total** | **450** |

This portion is intended to be the primary evaluation sample for naturally occurring ancestry-relevant citation contexts.

For each selected representative citation ID, one available context sentence is selected using the fixed random seed.

---

### 7.2 Targeted subset: 150 items

Critique and other difficult semantic relationships are expected to be relatively uncommon under purely random sampling.

To improve coverage of difficult examples, an additional **150 unique citation IDs** are selected from contexts containing lexical cues associated with:

- disagreement;
- contrast;
- limitations;
- failed replication;
- negative results;
- inconsistent findings;
- questioning or contradiction.

Examples of targeting cues include phrases such as:

```text
in contrast
contrary to
failed to
did not
inconsistent with
limited by
no significant
no association
contradict...
question...
```

These cues are used **only to identify potentially informative examples for sampling**.

They do **not** determine the annotation label.

A context selected because it contains a critique-like cue may still be labeled:

- Reliance,
- Mention,
- Critique, or
- Unclear / Insufficient Context.

The targeted quota is distributed across edge roles:

| Edge role | Targeted items |
|---|---:|
| `hop2_source_to_mid` | 60 |
| `direct_retracted` | 50 |
| `hop2_mid_to_retracted` | 40 |
| **Total** | **150** |

This prevents the targeted subset from being dominated by the most common edge role.

---

## 8. Final Sample Composition

Combining both strata gives:

| Component | Count |
|---|---:|
| Representative | 450 |
| Targeted | 150 |
| **Total** | **600** |

Across the combined sample:

| Edge role | Count |
|---|---:|
| `hop2_source_to_mid` | 328 |
| `direct_retracted` | 160 |
| `hop2_mid_to_retracted` | 112 |
| **Total** | **600** |

The final set contains:

- **600 rows**
- **600 unique citation IDs**
- **600 unique selected context strings**

A fixed random seed of:

```text
560
```

is used so the same sample can be regenerated from the same input files.

---

## 9. Cited-Paper Titles

The ancestry file originally did not contain cited-paper titles.

Because the annotation guide permits annotators to use the cited paper's title as contextual evidence, `cited_title` is joined from the original:

```text
contexts_sentences.csv
```

using `citation_id`.

Titles were successfully recovered for all citation IDs in both:

- the full 8,210-row ancestry file; and
- the 600-item annotation sample.

The annotation worksheet therefore includes:

```text
annotation_id
citation_id
source_doi
cited_doi
cited_title
context_sentence
hop
label
confidence
reason
rule_needed
annotator
```

---

## 10. Annotator Blinding

Some fields are useful for sampling and evaluation but could bias the semantic judgment.

The human annotation worksheet therefore does **not** expose:

- `edge_role`
- retraction severity
- representative vs. targeted sampling stratum
- targeting-cue indicators
- Semantic Scholar intent labels
- model predictions

These fields are retained separately in a sampling manifest.

Annotators should determine the semantic label from the supplied citation context and cited-paper title, following the annotation guide.

---

## 11. Sampling Manifest

A separate manifest preserves the information needed to reconstruct and analyze the sampling procedure.

The manifest contains fields such as:

```text
annotation_id
citation_id
sampling_stratum
edge_role
retraction_severity
hop
n_contexts_for_citation_id
target_cue_present
```

This separation allows the study to remain blinded during annotation while still supporting later analyses such as:

- representative vs. targeted performance;
- performance by edge role;
- performance by retraction severity;
- performance on single-context vs. multi-context citation relationships.

---

## 12. Interpretation of the Gold Set

The combined 600-item dataset is **not** a prevalence sample.

Because 150 examples are deliberately enriched for difficult or potentially rare relations, the class proportions in the combined sample should not be interpreted as the natural frequency of:

- Reliance;
- Mention;
- Critique;
- Unclear.

For model evaluation, results should therefore distinguish between:

1. **Representative performance**  
   Performance on the 450 naturally sampled ancestry-relevant citation relationships.

2. **Targeted performance**  
   Performance on the 150 difficult/rare-case enriched examples.

3. **Combined performance**  
   Useful as a broad summary, but not as an estimate of natural class prevalence.

---

## 13. Context-Level Labels and Edge-Level Semantics

The 600-item dataset evaluates classification of individual citation contexts.

However, the full ancestry dataset contains multiple contexts for many citation IDs.

For example:

```text
citation_id X

context 1 -> Mention
context 2 -> Reliance
```

The classifier will eventually run over all ancestry-relevant context rows.

Those context-level predictions may then need to be combined into a single semantic representation for the citation edge.

Therefore, the pipeline is:

```text
8,210 ancestry-relevant context rows
        ↓
context-level classifier
        ↓
context-level semantic predictions
        ↓
group predictions by citation_id
        ↓
approximately 4,102 citation edges
        ↓
edge-level aggregation / semantic path reasoning
        ↓
Mode 2 ancestry output
```

The edge-aggregation rule is a **separate downstream methodology decision** and is not part of the 600-item sampling procedure.

---

## 14. Reproducibility

The sampling process is implemented in:

```text
generate_ancestry_annotation_set_with_titles_v2.py
```

The script records:

- the ancestry-relevant input population;
- the 450/150 split;
- the representative edge-role quotas;
- the targeted edge-role quotas;
- targeting cues;
- `citation_id`-level sampling;
- one-context-per-edge selection;
- the fixed random seed;
- cited-title joining;
- annotator blinding;
- manifest generation.

Given the same source files and the same random seed, the annotation set can be regenerated reproducibly.

---

## 15. Methodological Rationale

The final sampling strategy is intended to balance four goals:

1. **Task relevance**  
   Only citation relationships that can affect retracted-ancestry results are included.

2. **Representative evaluation**  
   Most of the gold set is sampled from the natural ancestry-relevant edge population.

3. **Rare/difficult-case coverage**  
   A smaller targeted subset provides additional examples likely to stress the classifier.

4. **Avoiding edge-frequency bias**  
   Sampling unique citation IDs prevents edges with many extracted contexts from dominating the annotation set.

The result is a manageable 600-item human gold dataset aligned directly with the semantic component used by the final ancestry system.
