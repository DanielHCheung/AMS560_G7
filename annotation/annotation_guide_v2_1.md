# Citation Context Annotation Guide v2.1

## 1. Purpose

This guide defines the revised citation-context annotation scheme for the AMS 560 Context-Aware Retraction Ancestry Tracker.

The task is to classify **how a citing paper uses a specific cited paper in the provided citation context**.

Final labels:

- **Reliance**
- **Mention**
- **Critique**
- **Unclear / Insufficient Context**

Version 2.1 revises the Reliance/Mention boundary.

The original guide treated almost any citation supporting a factual statement as Reliance, which made Reliance overly broad. Version 2.0 then overcorrected by requiring strong downstream dependency, which risked classifying concrete cited findings as mere background.

Version 2.1 uses a middle rule:

> **If the citing context imports, attributes, adopts, compares, or otherwise uses a concrete contribution from the specific cited paper, label Reliance.**
>
> **If the citation mainly supplies generic, canonical, field-level, or replaceable background/context, label Mention.**

For compatibility with the existing classifier, the label remains **Mention**, but operationally it includes **Background / Context**.

---

## 2. Annotation Unit and Allowed Evidence

The annotation unit is one citation-context occurrence associated with a `citation_id`.

Use only:

1. `context_sentence`
2. `cited_title`

Do NOT use:

- Semantic Scholar intents
- `is_influential`
- retraction status
- citation counts
- citation hop
- human labels
- previous model predictions
- full-paper lookup during normal annotation

DOIs and Corpus IDs may be used only for identification.

If the context is too incomplete or ambiguous to support a defensible relationship, use **Unclear / Insufficient Context**.

---

# 3. Core Reliance vs Mention Rule

The key question is:

> Is the context using a **specific contribution from this cited paper**, or is the citation mainly supporting **general background knowledge** that could usually be supported by many alternative sources?

### Reliance

Use **Reliance** when the context uses a concrete contribution from the cited paper, including:

- a specific empirical finding;
- a specific quantitative result;
- a specific mechanistic conclusion;
- a method, protocol, procedure, dataset, model, or algorithm;
- a definition, criterion, threshold, taxonomy, or classification rule;
- a specific prior result used in a comparison;
- a specific finding that motivates the current hypothesis, design, interpretation, or conclusion.

The cited paper does not need to be indispensable to the entire citing paper. The relevant question is whether the context **imports or uses something specific from that cited source**.

### Mention

Use **Mention** when the citation mainly provides:

- generic scientific background;
- canonical or field-level knowledge;
- broad statements about what is known;
- ordinary disease prevalence or descriptive context;
- general statements that a process, gene, pathway, or molecule is involved in something;
- lists of studies or examples;
- literature positioning;
- a replaceable source for a general fact.

A citation can support a factual statement and still be Mention if the statement is generic/background rather than a concrete source-specific contribution.

---

# 4. Functional Categories

Before assigning a final label, identify the primary citation function.

## A. Method / Procedure Adoption

The citing paper directly uses a method, protocol, assay, algorithm, dataset, preprocessing rule, experimental setup, or procedure from the cited work.

Examples:

> RNA extraction was performed according to the protocol of Smith et al. [12].

> Reperfusion injury was modeled as previously described [8].

**Final label: Reliance**

---

## B. Definition / Criterion Adoption

The citing paper directly adopts a definition, threshold, taxonomy, diagnostic criterion, classification rule, or other operational decision rule from the cited work.

Example:

> Samples were classified as positive according to the criterion defined by Lee et al. [5].

**Final label: Reliance**

---

## C. Specific Empirical Result

The context attributes or imports a concrete experimental or observational result from the cited work.

Examples:

> Smith et al. found that treatment X reduced tumor growth by 40% [12].

> Duxbury and colleagues showed that EphA2 siRNA reduced tumor growth and metastasis [16].

> Knockdown of ANGPTL4 impaired lung metastasis in mice [35].

These are source-specific findings even if they appear in an introduction or literature review.

**Final label: Reliance**

---

## D. Specific Quantitative Result

The context uses a numerical or otherwise tightly specified result from the cited work.

Examples:

> A previous study reported a 20% response rate [9].

> Median survival was 18 months in the cohort reported by Lee et al. [4].

**Final label: Reliance**

---

## E. Specific Mechanistic Conclusion

The context attributes a concrete mechanistic conclusion or relationship to the cited work.

Examples:

> Prior work showed that miR-21 directly suppresses PTEN [7].

> Smith et al. demonstrated that protein X binds receptor Y [10].

If the statement is source-specific and concrete:

**Final label: Reliance**

If it is merely broad/canonical field knowledge, use Mention.

---

## F. Substantive Comparison

The citing paper directly compares its own result, estimate, method, or interpretation with a specific result from the cited work.

Examples:

> Our response rate was similar to the 20% reported by Lee et al. [9].

> The increase observed here was larger than that reported previously [4].

Neutral/supportive comparison:

**Final label: Reliance**

Explicit disagreement or contradiction:

**Final label: Critique**

---

## G. Hypothesis / Design / Interpretation Basis

A specific cited finding directly motivates the current hypothesis, design, variable choice, intervention, endpoint, or interpretation.

Example:

> Because prior work identified receptor X as the primary binding partner [14], we restricted the assay to X-positive cells.

**Final label: Reliance**

---

## H. Generic Background / Field Knowledge

The citation supports general or canonical scientific background.

Examples:

> p53 is a tumor suppressor involved in many cancers [1].

> EMT is an important process in cancer metastasis [7].

> miRNAs regulate many cellular processes [5-8].

> Exosomes occur in multiple body fluids [11].

> Breast cancer is among the most commonly diagnosed cancers worldwide [2].

Even though these are factual claims, the citation usually functions as generic background rather than a source-specific contribution.

**Final label: Mention**

---

## I. Literature Positioning / Prior-Work Existence

The context mainly establishes that a topic has been studied, lists prior work, or gives examples.

Examples:

> Several studies have investigated this pathway [4, 9, 11].

> Numerous approaches have been proposed [3, 7, 9].

> Several reviews discuss miRNAs in cancer [12-15].

**Final label: Mention**

---

## J. Critique / Limitation / Contradiction

The citing context explicitly challenges, disputes, contradicts, questions, qualifies, or identifies a limitation/problem in the cited work.

Examples:

> In contrast to Smith et al. [14], we found no significant association.

> The earlier study was limited by its small sample size [6].

> A previous report suggested hepatocyte inflammasome activation, which our data do not support [17].

**Final label: Critique**

### Caution

The following are not enough by themselves:

- the word "however";
- a transition such as "in contrast";
- a limitation of the current study;
- a difference in experimental condition;
- a general statement that evidence is incomplete.

The challenge must be directed at the sampled cited work or its result, method, interpretation, or limitation.

---

## K. Insufficient / Malformed Context

Use when the role cannot be inferred because the context is:

- truncated;
- malformed;
- table-like;
- reference-list-like;
- missing the relevant clause;
- ambiguous between multiple functions;
- unclear about which citation performs which role.

**Final label: Unclear / Insufficient Context**

---

# 5. Decision Procedure

Apply this order.

## Step 1: Is the context interpretable?

If no:

**→ Unclear / Insufficient Context**

Otherwise continue.

## Step 2: Is the sampled cited work explicitly challenged, contradicted, questioned, or limited?

If yes:

**→ Critique**

Otherwise continue.

## Step 3: Does the context use a concrete contribution from the specific cited work?

Look for:

- specific empirical result;
- specific quantitative result;
- specific mechanistic conclusion;
- adopted method/procedure;
- adopted definition/criterion;
- substantive comparison;
- hypothesis/design/interpretation based on a specific cited finding.

If yes:

**→ Reliance**

Otherwise continue.

## Step 4: Is the citation mainly generic/background/contextual?

Look for:

- canonical scientific facts;
- broad field-level knowledge;
- ordinary disease or mechanism background;
- lists of studies;
- statements that a topic has been studied;
- literature positioning;
- generic facts that could usually be supported by another source.

If yes:

**→ Mention**

Otherwise:

**→ Unclear / Insufficient Context**

---

# 6. Source-Specificity Test

For Reliance, ask:

> Can the context identify a concrete contribution attributable to this cited paper?

Evidence of source specificity includes:

- named authors plus a specific finding;
- a concrete intervention and observed result;
- a quantitative outcome;
- a specific mechanism;
- a particular method or protocol;
- a direct comparison to a reported result;
- a finding used to motivate the current experiment or interpretation.

If the context merely states a broad fact with a citation attached, source specificity is usually low and Mention is preferred.

This is not the same as asking whether the citing paper would collapse without the source.

---

# 7. Borderline Cases

## Generic factual claim

> p53 is frequently altered in cancer [1].

Usually:

**Mention**

The statement is broad background unless the context clearly imports a specific result from paper [1].

---

## Concrete attributed finding

> Smith et al. reported that p53 loss increased drug resistance threefold [1].

**Reliance**

This is a specific source-level result.

---

## "Studies have shown..."

> Studies have shown that miRNAs are altered in several cancers [4-9].

Usually:

**Mention**

> Studies have shown that miR-21 directly represses PTEN [4], motivating our test of PTEN restoration.

**Reliance**

---

## Methods

> Cells were treated as previously described [11].

If the reused procedure is identifiable:

**Reliance**

If the fragment does not reveal what was described:

**Unclear**

---

## Comparisons

> Our findings were similar to the 25% reduction reported by Lee et al. [12].

**Reliance**

> Unlike Lee et al. [12], we observed no reduction.

**Critique**

---

## Grouped citations

> Several miRNAs have been implicated in angiogenesis [7, 11, 14-18].

Usually:

**Mention**

> Multiple studies reported that loss of X approximately doubled Y [7, 11, 14], and we therefore selected Y as our primary endpoint.

**Reliance**

If the role of the sampled citation cannot be distinguished:

**Unclear**

---

# 8. Confidence

### High

The function and final label are explicit.

### Medium

The label is reasonably supported but requires interpretation.

### Low

Another label remains plausible.

Low-confidence cases should be manually reviewed.

If there is no defensible primary label, use Unclear rather than forcing a choice.

---

# 9. Structured Automated-Adjudication Fields

For LLM-assisted adjudication record:

| Field | Meaning |
|---|---|
| `annotation_id` | Stable item ID |
| `primary_function` | Functional category |
| `interpretable` | Whether the context supports classification |
| `challenge_directed_at_cited_work` | Whether the sampled work is challenged |
| `source_specific_contribution` | yes / no / ambiguous |
| `confidence` | High / Medium / Low |
| `reason` | Short explanation |
| `source_specificity_check` | independent skeptical second-pass result |
| `auto_label` | deterministic final mapping |
| `needs_review` | whether manual review is recommended |

The LLM should extract function and source-specificity signals.

The final four-way label should be mapped by code rather than freely selected by the model.

---

# 10. Automated v2.1 Adjudication Procedure

1. Freeze original MR and MT annotation files.
2. Preserve original human-human agreement results.
3. Apply this guide without exposing human labels to the LLM.
4. First pass: extract citation function and source specificity.
5. For tentative Reliance cases, run an independent skeptical source-specificity check.
6. Deterministically map structured outputs to final labels.
7. Flag ambiguous or internally inconsistent cases.
8. Manually inspect a stratified validation sample across all predicted classes.
9. Manually adjudicate flagged cases.
10. Freeze the final v2.1 gold set.

An LLM-assisted v2.1 label is not a third human annotation.

---

# 11. Recommended Reporting Language

> Initial independent annotation revealed systematic disagreement concentrated at the Reliance-Mention boundary. Review of the original annotation scheme showed that ordinary factual background support was being treated as Reliance, making the category overly broad. The guideline was revised so that Reliance captures concrete source-specific contributions, while generic or replaceable scientific background is classified as Mention. The full dataset was then re-adjudicated using structured LLM-assisted function extraction, deterministic label mapping, and targeted human review.
