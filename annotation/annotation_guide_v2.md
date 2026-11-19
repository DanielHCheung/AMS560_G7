# Citation Context Annotation Guide v2

## 1. Purpose

This guide defines the revised annotation scheme for the citation-context component of the AMS 560 Context-Aware Retraction Ancestry Tracker.

The task is to classify **how a citing paper uses a specific cited paper in the provided citation context**.

Final labels remain:

- **Reliance**
- **Mention**
- **Critique**
- **Unclear / Insufficient Context**

Version 2 changes the boundary between **Reliance** and **Mention**.

The original guide treated nearly any citation supporting a factual statement as Reliance. In practice, that made Reliance too broad and collapsed ordinary scientific background support together with genuine downstream dependence on a cited contribution.

Version 2 therefore distinguishes:

- **direct dependence on a cited contribution** → Reliance
- **background/contextual support that could usually be substituted by another source** → Mention

For compatibility with the existing dataset and classifier, the final label is still called **Mention**, but operationally it includes **background/context citations**.

---

## 2. Annotation Unit and Allowed Evidence

The annotation unit is one citation-context occurrence associated with a `citation_id`.

Annotators or adjudication systems should use only:

1. `context_sentence`
2. `cited_title`

DO NOT use:

- Semantic Scholar intents
- `is_influential`
- retraction status
- citation counts
- citation hop
- either human annotator's label
- another model's prediction
- full-paper lookup during normal annotation

DOIs and Corpus IDs may be used only for identification.

If the available text does not support a defensible relationship, use **Unclear / Insufficient Context** rather than guessing.

---

# 3. Core Distinction: Direct Dependency vs Background Support

The main decision is not simply:

> Does this citation support a factual statement?

Most scientific citations do.

Instead ask:

> Does the citing paper directly depend on a specific contribution from this cited paper, or is the citation mainly providing background/context that could usually be replaced by another source supporting the same general fact?

A useful **removal/substitution test** is:

> If this specific cited paper were removed and replaced by another credible source supporting the same general background fact, would the citing paper's local method, design, argument, interpretation, or comparison materially change?

- If **yes**, Reliance is more likely.
- If **no**, Mention is more likely.
- If the context does not allow a defensible answer, use Unclear.

This is a local citation-role test. It does not claim that the cited paper is unimportant overall.

---

# 4. Functional Categories

Before assigning the final label, identify the citation's primary function.

## A. Method / Procedure Adoption

The citing paper directly uses a method, protocol, assay, algorithm, dataset, preprocessing rule, experimental setup, or procedure from the cited work.

Examples:

> RNA extraction was performed according to the protocol of Smith et al. [12].

> Reperfusion injury was modeled as previously described [8].

**Final label: Reliance**

---

## B. Definition / Criterion Adoption

The citing paper directly adopts an operational definition, threshold, taxonomy, classification rule, diagnostic criterion, or other decision rule from the cited work.

Example:

> Samples were classified as positive according to the criterion defined by Lee et al. [5].

**Final label: Reliance**

---

## C. Specific Result Dependency

The citing paper uses a specific result from the cited work as an immediate premise for its own argument, hypothesis, interpretation, or conclusion.

Examples:

> Because Smith et al. showed that protein X directly inhibits Y [12], we tested whether restoring X would reverse the phenotype.

> The previously reported 40% decrease in activity [7] motivated our use of the higher dose.

**Final label: Reliance**

### Important restriction

A citation does NOT become Reliance merely because it supports a true factual sentence.

Example:

> p53 is a tumor suppressor involved in many human cancers [1].

This is ordinary scientific background unless the context shows that the current argument, design, interpretation, or method specifically depends on the cited contribution.

**Usually: Mention**

---

## D. Substantive Comparison

The citing paper directly compares its own result, estimate, method, or interpretation with a specific result from the cited work.

Examples:

> Our 18% response rate was similar to the 20% reported by Lee et al. [9].

> The increase observed here is larger than that reported in Smith et al. [4].

If the comparison is neutral or supportive:

**Final label: Reliance**

If the comparison explicitly disputes or contradicts the cited result:

**Final label: Critique**

---

## E. Hypothesis / Design Basis

The cited work provides a specific finding or mechanism that directly motivates the current study's hypothesis, experimental design, variable choice, intervention, or analysis.

Example:

> Because prior work identified receptor X as the primary binding partner [14], we restricted the assay to X-positive cells.

**Final label: Reliance**

---

## F. Background Fact / Field Knowledge

The citation supports general scientific background, a canonical mechanism, prevalence statement, descriptive fact, established association, common property, or field-level knowledge.

Examples:

> Breast cancer remains one of the most commonly diagnosed cancers worldwide [2].

> miRNAs regulate many cellular processes [5-8].

> Exosomes are present in serum, urine, and other body fluids [11].

> EMT is an important process in cancer metastasis [7].

These citations can genuinely support factual claims, but the citing paper usually does not directly depend on this particular cited contribution.

**Final label: Mention**

---

## G. Literature Positioning / Prior-Work Existence

The context mainly establishes that a topic has been studied, lists related work, names examples, or situates the current paper in a research area.

Examples:

> Several studies have investigated this pathway [4, 9, 11].

> Numerous methods have been proposed for this task [3, 7, 9].

> Several reviews discuss the role of miRNAs in cancer [12-15].

**Final label: Mention**

---

## H. Critique / Limitation / Contradiction

The citing context explicitly challenges, disputes, contradicts, questions, qualifies, or identifies a limitation/problem in the cited work.

Examples:

> In contrast to Smith et al. [14], we found no significant association.

> The earlier study was limited by its small sample size [6].

> A previous report suggested hepatocyte inflammasome activation, which our data do not support [17].

**Final label: Critique**

### Caution

The following are NOT sufficient by themselves:

- the word "however"
- a transition such as "in contrast"
- a different experimental condition
- a limitation of the current study
- a general statement that evidence is incomplete

The challenge must be directed at the sampled cited work or its result, method, interpretation, or limitation.

---

## I. Insufficient / Malformed Context

Use when the role cannot be inferred because the context is:

- truncated
- malformed
- table-like
- reference-list-like
- missing the relevant clause
- ambiguous between multiple functions
- unclear about which citation performs which role

**Final label: Unclear / Insufficient Context**

---

# 5. Decision Procedure

Apply the following order.

## Step 1: Is the context interpretable?

If no:

**→ Unclear / Insufficient Context**

Otherwise continue.

## Step 2: Is the sampled cited work explicitly challenged, contradicted, questioned, or limited?

If yes:

**→ Critique**

Otherwise continue.

## Step 3: Identify the primary citation function.

Choose the best functional category:

- Method / Procedure Adoption
- Definition / Criterion Adoption
- Specific Result Dependency
- Substantive Comparison
- Hypothesis / Design Basis
- Background Fact / Field Knowledge
- Literature Positioning / Prior-Work Existence
- Insufficient / Malformed Context

## Step 4: Apply the direct-dependency test.

Reliance requires a specific contribution from the cited work to be directly used in the citing paper's:

- method or procedure
- operational definition or criterion
- hypothesis or design
- argument or interpretation
- conclusion
- substantive comparison with the current result

If the citation mainly supplies replaceable background/context:

**→ Mention**

If the distinction cannot be made from the provided context:

**→ Unclear / Insufficient Context**

---

# 6. Important Borderline Cases

## Generic factual support is not automatically Reliance

> Activation of pathway X increases expression of protein Y [17].

Under v1 this tended to be Reliance automatically.

Under v2 ask whether the current paper **directly depends on this specific cited result**.

If the sentence merely supplies background knowledge:

**Mention**

If the specific result is then used to motivate a hypothesis, experimental design, or interpretation:

**Reliance**

---

## "Studies have shown..." can be either

> Studies have shown that miRNAs are altered in several cancers [4-9].

If this simply establishes field background:

**Mention**

> Studies have shown that miR-21 suppresses target X [4], so we tested whether restoring X reverses the phenotype.

The cited result is an immediate premise for the current experiment:

**Reliance**

---

## Methods remain Reliance

> Cells were treated as previously described [11].

If the procedure being adopted is identifiable:

**Reliance**

If the fragment does not reveal what was previously described:

**Unclear**

---

## Comparisons remain substantive

> Our findings were similar to the 25% reduction reported by Lee et al. [12].

**Reliance**

> Unlike Lee et al. [12], we observed no reduction.

**Critique**

---

## Grouped citations

A citation group supporting ordinary background or field knowledge is usually:

**Mention**

Example:

> Several miRNAs have been implicated in angiogenesis [7, 11, 14-18].

A citation group supporting a specific contribution used directly in the current reasoning may be:

**Reliance**

Example:

> Prior studies found that loss of X consistently increased Y by approximately two-fold [7, 11, 14], so we used Y as the primary assay endpoint.

If the sampled citation's individual role cannot be distinguished:

**Unclear**

---

## Review articles

Citing a review does not automatically imply Mention or Reliance.

- review cited for general background → Mention
- review's operational framework/definition directly adopted → Reliance

---

# 7. Confidence

### High

The function and final label are explicit.

### Medium

The label is reasonably supported but requires interpretation.

### Low

Another label remains plausible.

Low-confidence cases should be manually reviewed.

If the evidence does not support a defensible primary label, use Unclear rather than forcing a choice.

---

# 8. Structured Adjudication Fields

For automated or LLM-assisted adjudication, record:

| Field | Meaning |
|---|---|
| `annotation_id` | Stable item ID |
| `primary_function` | Functional category from Section 4 |
| `interpretable` | Whether the context supports role classification |
| `challenge_directed_at_cited_work` | Whether the sampled work is explicitly challenged |
| `direct_dependency` | yes / no / ambiguous |
| `source_specific` | Whether the role clearly depends on this sampled cited work |
| `confidence` | High / Medium / Low |
| `reason` | Short justification |
| `auto_label` | Deterministically mapped final label |
| `needs_review` | Whether the row should be manually inspected |

The LLM should extract function and dependency signals. The final label should be mapped by code rather than freely chosen by the model.

---

# 9. LLM-Assisted Adjudication Procedure

The original human annotation sets should remain unchanged.

Inter-annotator agreement from the original human passes should also remain unchanged and should be reported before adjudication.

For v2 adjudication:

1. freeze the original human annotation files;
2. apply this revised guide to the 600 contexts without exposing human labels to the model;
3. have the model extract citation function and dependency signals;
4. for tentative Reliance cases, perform a second skeptical dependency check;
5. map the structured outputs to an automated v2 label;
6. flag ambiguous or inconsistent rows for manual review;
7. manually inspect a stratified validation sample across predicted classes;
8. manually adjudicate flagged cases;
9. freeze the final v2 gold set.

An LLM-assisted v2 label is **not** a third human annotation.

Do not recompute the original human-human agreement using v2 automated labels.

---

# 10. Recommended Reporting Language

A transparent description is:

> Initial independent annotation revealed systematic disagreement concentrated at the Reliance-Mention boundary. Review of the annotation scheme showed that the original definition treated ordinary factual background support as Reliance, producing an overly broad category. The guideline was therefore revised to distinguish direct downstream dependence on a cited contribution from replaceable background/contextual support. The full dataset was then re-adjudicated using structured LLM-assisted function extraction, deterministic label mapping, and targeted human review.

This preserves the original annotation experiment while making the final gold set consistent with the revised construct.
