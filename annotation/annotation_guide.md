# Citation Context Annotation Guide

## 1. Purpose

This guide defines the manual annotation scheme for the citation-context classification component of the AMS 560 project.

The goal is to classify **how a citing paper uses a cited paper within a specific citation context**.

The primary labels are:

- **Reliance**
- **Mention**
- **Critique**
- **Unclear / Insufficient Context**

The annotation unit is one citation-context occurrence associated with a `citation_id`.

The gold annotation set is sampled from **citation relationships that participate in retracted-ancestry paths**, because these are the edges whose semantic labels can affect the system's context-aware ancestry mode.

Sampling is performed at the `citation_id` level so that each sampled item represents a distinct citation relationship. One context sentence is then selected for annotation from that citation relationship.

This task classifies the **relationship expressed in the context**, not whether the cited work is scientifically correct, retracted, trustworthy, or important.

---

## 2. Evidence Annotators May Use

Annotators should base the label primarily on:

1. the provided `context_sentence`;
2. the cited paper's title, when available.

DOI and Corpus ID fields may be used only for identification.

Annotators should **not** use the following fields to determine the gold label:

- Semantic Scholar `intents`;
- `is_influential`;
- retraction status or retraction severity;
- `edge_role`;
- whether the item came from the representative or targeted sampling stratum;
- citation count;
- any model prediction.

Annotators should not look up the full paper during normal annotation. If the provided context does not support a defensible label, use **Unclear / Insufficient Context** rather than guessing.

---

# 3. Labels

## Reliance

### Definition

Use **Reliance** when the citing paper materially uses information, evidence, findings, methods, data, theory, definitions, procedures, or conclusions from the cited work.

The cited work is doing substantive work for the citing paper's argument, interpretation, factual claim, comparison, or methodology.

### Common signals

Reliance often appears when the citing paper:

- uses a finding from the cited paper as factual or evidential support;
- adopts or applies a method, procedure, model, dataset, framework, or definition from the cited paper;
- bases an interpretation or conclusion on a result reported by the cited paper;
- compares current findings to results reported by the cited paper;
- states that a claim is supported, demonstrated, established, observed, reported, or shown by prior work.

### Examples

> Previous work showed that treatment X significantly reduced inflammatory markers [12].

**Label:** Reliance  
**Reason:** A specific result from the cited work is being used as evidence.

> Protein expression was quantified using the procedure described by Smith et al. [8].

**Label:** Reliance  
**Reason:** The citing paper adopts a method from the cited work.

> Samples were classified as positive according to the definition used in Jones et al. [5].

**Label:** Reliance  
**Reason:** The cited work provides an operational definition used by the current paper.

### Do not automatically label as Reliance when

- the cited work is merely listed as related literature;
- the sentence only establishes that a topic has been studied before;
- the cited paper is named as an example without using its finding, method, definition, or conclusion.

---

## Mention

### Definition

Use **Mention** when the cited work is acknowledged, situated in the literature, listed as related work, or used as a general example, but the citing paper does not materially depend on a specific finding, method, definition, or conclusion from it.

### Common signals

Mention often appears in:

- literature reviews;
- lists of previous studies;
- broad historical statements;
- examples of work in a research area;
- statements whose main purpose is simply to establish that prior work exists.

### Examples

> Several studies have examined protein expression in breast cancer [12–16].

**Label:** Mention  
**Reason:** The cited works are grouped as background literature without a specific result being used.

> Numerous approaches to this problem have been proposed [3, 7, 9].

**Label:** Mention  
**Reason:** The citations establish related work rather than provide substantive support.

### Mention vs. Reliance

Ask:

> Is the cited work being used to support a specific claim, method, comparison, definition, or conclusion?

If **yes**, Reliance is more likely.

If the citation mainly tells the reader "this work exists" or "others have studied this," Mention is more likely.

A citation appearing in an introduction or background section is **not automatically Mention**. If it supplies evidence for a factual statement, it is usually Reliance.

---

## Critique

### Definition

Use **Critique** when the citing context explicitly challenges, disputes, contradicts, questions, qualifies, or identifies a limitation or problem in the cited work.

### Common signals

Critique often includes language such as:

- "in contrast to";
- "failed to";
- "did not replicate";
- "inconsistent with";
- "limited by";
- "incorrect";
- "overestimated";
- "contradicts";
- "raises concerns about."

The criticism must be directed at the cited work, its result, method, interpretation, or limitation.

### Examples

> In contrast to Smith et al. [14], we found no significant association between the variables.

**Label:** Critique  
**Reason:** The citing paper explicitly reports a conflicting result.

> The earlier study was limited by its small sample size [6].

**Label:** Critique  
**Reason:** The citing paper identifies a limitation of the cited work.

### Caution

The presence of words such as "however" or a simple difference in results does not automatically make a citation Critique. The cited work must actually be challenged, contradicted, limited, or questioned.

---

## Unclear / Insufficient Context

### Definition

Use **Unclear / Insufficient Context** when the available citation context does not provide enough information to confidently assign Reliance, Mention, or Critique.

### Common reasons

Use this label when:

- the context is only a fragment;
- important surrounding text is missing;
- the citation's role cannot be inferred;
- multiple labels remain equally plausible;
- the text appears malformed, table-like, reference-list-like, or badly extracted.

### Example

> ...as previously described [18].

**Label:** Unclear / Insufficient Context  
**Reason:** The sentence does not reveal what was previously described.

However:

> RNA extraction was performed as previously described [18].

**Label:** Reliance  
**Reason:** The context clearly indicates that a method from the cited work is being adopted.

Do not force uncertain examples into one of the three primary classes.

---

# 4. Decision Procedure

For each citation context, use the following order.

### Step 1: Is the context interpretable?

If the text is too incomplete, malformed, or ambiguous to determine the citation relationship:

**→ Unclear / Insufficient Context**

Otherwise continue.

### Step 2: Is the cited work being challenged?

If the context disputes, contradicts, questions, or identifies a limitation in the cited work:

**→ Critique**

Otherwise continue.

### Step 3: Is the cited work being used substantively?

If the cited work supports a specific claim, method, definition, comparison, interpretation, or conclusion:

**→ Reliance**

Otherwise:

**→ Mention**

---

# 5. Common Borderline Cases

## Literature lists

> Previous studies have investigated this pathway [4, 9, 11].

Usually:

**Mention**

A list of prior studies does not by itself establish reliance.

---

## Specific factual claims

> Activation of pathway X increases expression of protein Y [17].

If citation [17] is being used as support for that factual statement:

**Reliance**

This remains true even if the sentence appears in an introduction or background section.

---

## Method and procedure citations

> Cells were cultured according to the protocol of Jones et al. [5].

**Reliance**

The cited method is directly used by the citing paper.

> Samples were prepared as previously described [11].

**Reliance** if the sentence makes clear what procedure is being adopted.

Use **Unclear / Insufficient Context** only when "as previously described" appears without enough information to identify what is being reused.

---

## Definitions and classification criteria

> Grains with opaque regions were classified as chalky according to Smith et al. [22].

**Reliance**

The cited work provides a definition or classification rule used by the current paper.

---

## Comparisons

> Our results were similar to those reported by Lee et al. [12].

Usually:

**Reliance**

The previous result is being used as substantive comparative evidence.

> Unlike Lee et al. [12], we observed no increase in expression.

Usually:

**Critique**

The citation is part of an explicit disagreement or contradiction.

---

## Grouped citations

A context may cite several papers together, for example `[12–15]` or `[4, 7, 9]`.

If the group clearly supports the **same claim, method, comparison, or background statement**, assign the relationship expressed by the group to the sampled cited paper unless the text indicates that individual citations serve different functions.

Example:

> Several studies reported increased expression of marker X after treatment [12–15].

For a sampled paper within `[12–15]`:

**Reliance**

The citation group is collectively supporting a specific factual claim.

Example:

> Several approaches have been proposed for this task [4, 7, 9].

For a sampled paper within the group:

**Mention**

The group is being cited as related work.

Use **Unclear / Insufficient Context** when the sentence does not make it possible to infer the role of the sampled citation within the group.

---

## Multiple citations with different apparent roles

Sometimes one sentence contains several citations that may not all serve the same function.

Annotate the relationship for the **specific sampled citation**, not for the sentence as a whole.

If the context does not provide enough information to distinguish that citation's role:

**→ Unclear / Insufficient Context**

---

## General background statements

> Breast cancer remains one of the most commonly diagnosed cancers worldwide [2].

If the citation is functioning as evidence for that factual claim:

**Reliance**

Do not automatically classify introductory or background citations as Mention.

The key question is whether the source is being used as **support** or merely **acknowledged as related literature**.

---

# 6. Confidence

Annotators should record confidence as:

### High
The relationship is explicit and the label is clear.

### Medium
The label is reasonably supported, but some interpretation is required.

### Low
The context is ambiguous and another label is plausible.

Low-confidence cases should be reviewed during adjudication. If the evidence does not support a defensible primary label, use **Unclear / Insufficient Context**.

---

# 7. Annotation Fields

Recommended worksheet columns:

| Field | Purpose |
|---|---|
| `annotation_id` | Stable identifier for the annotation item |
| `citation_id` | Semantic Scholar citation identifier |
| `hop` | Citation hop |
| `source_doi` | Source/citing paper DOI |
| `cited_doi` | Cited-paper DOI |
| `cited_title` | Cited-paper title |
| `context_sentence` | Text being classified |
| `label` | Reliance / Mention / Critique / Unclear |
| `confidence` | High / Medium / Low |
| `reason` | Short justification for the label |
| `rule_needed` | Note a recurring ambiguity or needed rule revision |

Keep upstream `intents` and `is_influential` hidden during annotation.

---

# 8. Pilot Annotation and Adjudication

Before producing the final gold dataset:

1. annotate a small pilot sample;
2. record ambiguous or difficult examples;
3. revise this guide based on recurring disagreements;
4. test the revised guide on a fresh pilot sample;
5. double-annotate a subset of the final dataset;
6. measure inter-annotator agreement;
7. adjudicate disagreements before freezing the gold labels.

The guide should be updated when a **recurring** ambiguity appears. A single unusual example should not automatically create a new rule.

---


## 8.1 Annotator Independence and LLM Use

Human annotators should assign labels **independently** before seeing each other's decisions.

Inter-annotator agreement should be calculated from the human labels **before adjudication** and before consulting an LLM.

An LLM may be used as a supplemental reviewer to:
- surface difficult or inconsistent cases;
- explain why a context may fit one label rather than another;
- assist during adjudication.

The LLM should **not** replace the two independent human annotations or be included as a human annotator when reporting inter-annotator agreement.

For disagreements, the preferred process is:
1. compare the two human labels;
2. discuss the relevant rule in this guide;
3. optionally consult the LLM as supporting evidence;
4. record one adjudicated gold label.

---

## 8.2 Ancestry-Relevant Sampling

The final annotation set is sampled from citation relationships that occur on **retracted-ancestry paths**, rather than from the entire citation corpus.

The annotation set contains:

- a **representative subset** sampled from the ancestry-relevant citation-edge population; and
- a **targeted subset** enriched for difficult or potentially rare citation relations, including contexts containing contrast, disagreement, limitation, or negative-result language.

Sampling is performed at the `citation_id` level. Each sampled `citation_id` contributes one context sentence to the gold annotation set.

Targeting is a **sampling strategy only**. It does not determine the gold label.

Annotators should not be shown:
- `edge_role`;
- retraction severity;
- sampling stratum;
- targeting cues.

These fields are retained separately for downstream analysis.

Because targeted enrichment changes the apparent class distribution, the final evaluation should distinguish between:

- the **representative subset**, which is more appropriate for estimating performance on naturally occurring ancestry-relevant contexts; and
- the **targeted subset**, which is useful for stress-testing rare or difficult cases.

Do not interpret the class proportions of the combined annotation set as the natural prevalence of Reliance, Mention, Critique, or Unclear in the full citation corpus.

---

## 8.3 Context Labels vs. Edge Labels

Manual annotation is performed at the **context level**.

A single `citation_id` can have multiple context sentences in the full ancestry dataset. Different contexts belonging to the same citation relationship may express different functions.

Therefore, the annotation label assigned to one context should not automatically be treated as the final label for the entire citation edge.

After the context classifier is evaluated and applied to all relevant contexts, multiple context-level predictions for the same `citation_id` may be combined into an **edge-level classification** using a separate aggregation rule.

That aggregation rule belongs to the downstream semantic/path-reasoning stage and should be documented separately from this annotation guide.

---

# 9. Scope of the Labels

These labels describe the **citation relationship expressed in the available context**.

They do **not** indicate:

- whether the cited paper is valid;
- whether the citing paper is scientifically correct;
- whether the citing paper depends on the cited work as a whole;
- whether a retraction invalidates the downstream paper.

The final system may aggregate context-level classifications into citation-edge or path-level evidence. That aggregation is a separate reasoning step from manual context annotation.

---

# 10. Revision History

## v0.4

Updated after narrowing the annotation scope to citation relationships that participate in retracted-ancestry paths.

Changes:
- defined the ancestry-relevant sampling frame;
- clarified that sampling is performed at the `citation_id` level with one context selected per sampled citation relationship;
- specified that `edge_role`, retraction severity, sampling stratum, and targeting cues are hidden from annotators;
- clarified the difference between context-level annotation and later edge-level aggregation;
- retained the existing Reliance / Mention / Critique / Unclear label definitions.

## v0.3

Finalized after pilot review and preparation of the larger annotation set.

Changes:
- clarified that human annotators label independently before adjudication;
- specified that inter-annotator agreement is computed from human labels before LLM review;
- defined the LLM as a supplemental reviewer rather than a replacement annotator;
- clarified how the representative and targeted annotation subsets should be interpreted during evaluation.

## v0.2

Revised after inspection of the initial 50-item pilot sample.

Changes:

- clarified that factual background claims can be Reliance when citations provide substantive support;
- added an explicit grouped-citation rule;
- clarified handling of multiple citations with potentially different functions;
- clarified that "as previously described" is Reliance when the reused method or procedure is identifiable;
- added definitions/classification criteria as a form of Reliance;
- retained Unclear / Insufficient Context for malformed or genuinely ambiguous contexts.

## v0.1

Initial guide based on the `large_sample_v1_1000` dataset audit.
