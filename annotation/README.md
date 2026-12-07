# Citation-Intent Annotation

This folder produces the labeled data that `nlp/` trains on: a four-class judgment of how a citing paper uses a cited (possibly retracted) paper.

## Labels

- `Reliance` — the citing paper imports the cited paper's specific finding
- `Mention` — generic or replaceable background reference
- `Critique` — the citing paper explicitly contests or contradicts the cited work
- `Unclear / Insufficient Context` — the sentence does not support a judgment

See [`CODEBOOK.md`](CODEBOOK.md) for the data this is annotating and [`annotation_guide_v2_1.md`](annotation_guide_v2_1.md) for the current labeling instructions (v1/v2 guides are kept for provenance — v1 produced 22.5% exact agreement/kappa 0.038 between two human annotators, which motivated the v2.1 rewrite).

## Key files

| File | What it is |
|---|---|
| `annotation_guide.md`, `annotation_guide_v2.md`, `annotation_guide_v2_1.md` | Labeling instructions, in revision order |
| `ancestry_sampling_methodology.md` | How candidate citation pairs were sampled for annotation |
| `generate_ancestry_annotation_set.py` | Generates stratified annotation candidates from the ancestry graph |
| `annotation_set_600_MR.csv`, `annotation_set_600_MT.csv` | The two independent human annotation passes used for the agreement/kappa check |
| `gemini_annotations_600.csv`, `gemini_v2_annotations_600.csv`, `gemini_v2_1_annotations_600.csv` | LLM-assisted labels per guide version |
| `gold_set_600.csv` | The final adjudicated 600-row gold set (246 Reliance / 319 Mention / 9 Critique / 26 Unclear) |
| `gold_set_600_adjudication_summary.md` | How the gold set was assembled: auto-accepted, flagged-and-confirmed, and manually overridden rows |
| `ancestry_edges.csv` | Full citation-context corpus used for edge-level prediction/aggregation downstream in `nlp/` |
| `audit_dataset.ipynb`, `audit_outputs/` | Spot-check audit of the annotation unit sample |

## Status

The 600-row gold set is LLM-assisted and manually reviewed, not independently double-human-adjudicated for all 600 rows. See the main project report's Limitations section for how this affects classifier evaluation.
