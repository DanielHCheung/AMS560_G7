# AMS 560 Gold Set 600 — Adjudication Summary

## Final label distribution

| Label | Count | Percent |
|---|---:|---:|
| Reliance | 246 | 41.0% |
| Mention | 319 | 53.2% |
| Critique | 9 | 1.5% |
| Unclear | 26 | 4.3% |

## Provenance

- Original MR and MT human annotation labels are preserved.
- Original Gemini v1 annotations are preserved.
- Gemini v2.1 function/source-specificity outputs are preserved.
- All 37 v2.1 rows flagged for review were inspected.
- 33 flagged rows retained the v2.1 automated label.
- 4 flagged rows received manual adjudication overrides.
- A fixed-seed stratified QC sample of 30 additional non-flagged rows (15 Reliance, 15 Mention) was reviewed; no additional overrides were applied.
- `gold_label` is the canonical final label.
- `label` is an identical compatibility alias for existing classifier-training scripts.

## Manual overrides

| Annotation ID | v2.1 auto label | Gold label | Reason |
|---|---|---|---|
| ANN-0069 | Mention | Unclear | Truncated context; sampled citation role is not defensible. |
| ANN-0111 | Critique | Unclear | Missing antecedent for “this interaction”; sampled paper's role is unclear. |
| ANN-0344 | Mention | Reliance | Prior RDR6 findings explicitly motivate inclusion of the rdr6 mutant in the experimental design. |
| ANN-0451 | Mention | Unclear | Context reports current TIM4/RUBCN findings without sufficiently identifying the sampled cited paper's role. |

## Adjudication-method counts

- v2.1 auto: 563
- v2.1 flagged, reviewed and confirmed: 33
- manual override after v2.1 review: 4
