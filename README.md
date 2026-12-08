# RetractGraph — AMS 560 / CSE 542, Group 7

Context-aware retraction ancestry tracker for biomedical literature. Given a DOI, RetractGraph returns retracted papers reachable within one or two citation hops, in two modes: **Mode 1 (graph-only)** returns every reachable retracted ancestor; **Mode 2 (context-aware)** additionally removes a path if the NLP classifier predicts the connecting citation is a *Critique*.

Full report: `AMS560_Group7_Final_Report_Updated_Dec2026.pdf` (submitted separately). This README documents the implementation itself, per the course's mandatory GitHub documentation requirement.

**Team:** Meet Brahmbhatt (database + optimization), Daniel Cheung (data pipeline), Mahin Roddur (annotation), Matthew Tranquada (NLP/annotation guide), Zijun Wei (web interface).

---

## 1. Repository & frozen version

- **Repository:** https://github.com/DanielHCheung/AMS560_G7 (currently private — instructor access must be granted separately; see note at bottom of this section).
- **Dataset:** https://drive.google.com/drive/folders/1_nF-fgCRXW0hCudxcc3NCenfz6f04trM?usp=sharing
- **Branches:**
  - `main` — the complete system as of merge commit `85df2ce`: data pipeline, original 600-row gold annotation set, TF-IDF/DistilBERT baseline classifier, PostgreSQL + Neo4j implementations, FastAPI/browser interface, **plus** the critique-focused NLP expansion (400 new AI-assisted annotations), the deterministic ancestry tie-breaker migration, and the controlled original-vs-expanded PostgreSQL comparison described in report Sections 5.1, 6.3, and 8.5. `feature/nlp-critique-v2` (the branch this work was developed on) was merged into `main` with zero conflicts — a fresh clone of `main` alone now has everything.
- **Frozen commit for grading:** record `git rev-parse HEAD` on `main` at submission time and cite that hash as the frozen version. (This repository snapshot was exported/inspected without a single tagged release; see Appendix B of the report, "Known Repository Gaps.")
- **What is NOT in version control:** the large frozen graph export (`k1_edges.csv`, `k2_edges.csv`, `contexts_sentences.csv`, ~2 GB uncompressed) that produced the reported PostgreSQL counts (1,057,824 papers / 2,153,961 edges / 1,700,304 context rows) is gitignored and must be supplied out-of-band to fully rebuild the database. Everything else needed to reproduce the classifier and interface is committed.

---

## 2. Architecture & execution path

Offline preparation is separated from online lookup so the browser never runs a model at request time:

```
Seed retraction export → DOI normalization + candidate expansion → 2-hop paper/edge/context records
         (data/pipeline.py, data/scan_pipeline.py)
                              ↓
600-item annotation/adjudication → TF-IDF / DistilBERT training → edge-level aggregation
         (annotation/, nlp/)
                              ↓
PostgreSQL or Neo4j ancestry index (precomputed materialized view)
         (db/postgres/, db/neo4j/)
                              ↓
FastAPI backend → browser mode selection (Mode 1 / Mode 2) + evidence view
         (web/api/main.py, web/static/)
```

| Path | Responsibility |
|---|---|
| `data/pipeline.py` | Queries Semantic Scholar, normalizes DOIs, extracts 1–2 hop paper/edge/context records |
| `data/scan_pipeline.py` | Alternative DuckDB-oriented scan/candidate path |
| `annotation/` | Annotation guide (v1 → v2.1), 600-row gold set construction, adjudication |
| `nlp/train_baseline.py`, `nlp/train_transformer.py` | TF-IDF+logistic-regression and DistilBERT classifier training |
| `nlp/predict_baseline.py` | Batch context-level inference + Critique-wins edge aggregation |
| `db/postgres/` | Schema, CSV import, 5-phase optimization, benchmark, intent loader, `retracted_ancestry` materialized view |
| `db/neo4j/` | Schema, import, 4-phase optimization, benchmark (comparison engine) |
| `web/api/main.py`, `web/api/sources.py`, `web/api/export_pdf.py` | FastAPI endpoints; swappable `sample` / `postgres` data source; formal PDF export |
| `web/static/` | Browser UI: DOI lookup, demo-paper toggle, Mode 1 / Mode 2, path + evidence panels, context-aware risk score, PDF download |
| `web/README.md` | How to run the interface (sample and PostgreSQL) |

On `main` (merged from the critique-v2 feature branch): `nlp/sample_critique_candidates.py`, `nlp/prepare_critique_v2_experiment.py`, `nlp/compare_critique_v2.py`, `nlp/train_binary_critique_v2.py`, and `db/postgres/migrations/deterministic_ancestry.sql` implement the critique-expansion experiment and the deterministic `ORDER BY hop ASC, via_doi ASC NULLS FIRST` tie-breaker used for the paired comparison in report Section 8.5.

The one Critique rule applied consistently throughout: `blocked = (classified_intent = Critique OR via_intent = Critique)`. Missing/NULL intent is treated as unclassified, not as a critique.

---

## 3. Environment & dependencies

- **Python:** 3.11+ (development also exercised 3.14; no single pinned version across all contributors — see Limitations).
- **Dependencies** are split by component:
  - `nlp/requirements.txt` — pandas, NumPy, scikit-learn, joblib, PyTorch, Transformers
  - `web/requirements.txt` — FastAPI, Uvicorn, psycopg2-binary, fpdf2
  - Database scripts additionally require `psycopg2-binary` (PostgreSQL) and `neo4j` (Neo4j driver)
- **Databases:** PostgreSQL 16 (primary) and Neo4j 5.x / 2026-era (comparison engine), both run via Docker in the team's reproduction tests.
- **No single pinned environment manifest** (exact OS/CPU/RAM/package-version combination) was recorded across every benchmark run; this report does not fabricate one. Capture `pip freeze` and `git rev-parse HEAD` at reproduction time and attach them as evidence.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r nlp/requirements.txt -r web/requirements.txt
pip install psycopg2-binary neo4j   # database components only
```

---

## 4. Reproduction procedure

**A. UI smoke test, no database (fastest path, always available):**
```bash
# defaults to sample data if RETRACTGRAPH_SOURCE is unset
python -m uvicorn web.api.main:app --host 127.0.0.1 --port 8000
# then open http://127.0.0.1:8000 — confirms interface and mode logic, not database behavior
# See web/README.md for PostgreSQL mode, demo DOIs, and PDF export
```

**B. Classifier retraining (original 600-row gold set, committed in-repo):**
```bash
python nlp/prepare_matt_training_data.py
python nlp/train_baseline.py --train nlp/data/gold_train.csv --validation nlp/data/gold_validation.csv \
  --output nlp/artifacts/tfidf_logreg_gold_reference.joblib
python nlp/predict_baseline.py --input annotation/ancestry_edges.csv \
  --model nlp/artifacts/tfidf_logreg_gold_reference.joblib \
  --edge-output nlp/artifacts/gold_ancestry_edge_predictions.csv
```
Expect ~390/60/150 train/validation/holdout split (seed 560); holdout accuracy ≈70.0%, weighted F1 ≈0.692, with Critique/Unclear F1 = 0.00 (see report Section 8.2). The 150-row holdout must not be reused for tuning.

**C. Full PostgreSQL rebuild (requires the external frozen CSV archive — not in Git):**
```bash
psql -U meet -d retractgraph -f db/postgres/schema.sql       # drops + recreates; use an empty DB only
python db/postgres/import_data.py                             # loads k1/k2 edges + contexts
psql -U meet -d retractgraph -f db/postgres/optimize.sql      # builds retracted_ancestry materialized view
python db/postgres/load_intents.py nlp/artifacts/gold_ancestry_edge_predictions.csv
python db/postgres/benchmark.py && python db/compare_benchmark.py
RETRACTGRAPH_SOURCE=postgres python -m uvicorn web.api.main:app --host 127.0.0.1 --port 8001
```
Verify row counts against the manifest for whichever export you load — different export dates will not reproduce the exact 1,057,824/2,153,961/1,700,304 counts cited in the report.

**D. Critique-v2 NLP expansion and paired database comparison (now on `main`):**
```bash
python nlp/prepare_critique_v2_experiment.py
python nlp/train_baseline.py --train nlp/data/critique_v2/experiment/expanded_train.csv \
  --validation nlp/data/critique_v2/experiment/expanded_validation.csv \
  --output nlp/artifacts/tfidf_logreg_critique_v2.joblib
python nlp/compare_critique_v2.py --split test       # one-time, already-opened 100-row test — do not re-tune on it
```
For the full deterministic-ancestry, original-vs-expanded database comparison (requires a second, cloned PostgreSQL database `retractgraph_v2` plus the migration script `db/postgres/migrations/deterministic_ancestry.sql`), follow `REPRODUCE.md` Section "Reproduce the original-versus-expanded Critique database comparison" step by step — it is long and destructive-operation-sensitive (drops/rebuilds materialized views), so it is not condensed here. `CRITIQUE_V2_RESULTS.md` documents the expected numeric output (8,725 matched pairs, 27 vs. 39 blocked entries, 14 newly blocked / 2 restored).

**Neo4j (optional comparison engine):** `db/neo4j/schema.cypher` → `db/neo4j/import_data.py` → `db/neo4j/optimize.cypher` → `db/neo4j/benchmark.py`. Uses a separate, non-identical corpus snapshot from the PostgreSQL build; do not treat cross-engine latency numbers as apples-to-apples (see report Section 9.3).

---

## 5. Verification & ownership

| Area | Owner | Verified by |
|---|---|---|
| Annotation / classifier (gold set, TF-IDF/DistilBERT, critique-v2 expansion) | Matthew Tranquada / Mahin Roddur (NLP-annotation team) | `annotation/gold_set_600_adjudication_summary.md`, `reports/annotation_and_classifier_development_report.md`, holdout + targeted-test metrics in report §8.2 |
| Database (PostgreSQL + Neo4j schema, optimization, benchmarking, deterministic ancestry migration) | Meet Brahmbhatt | `db/README.md`, `db/SESSION_NOTES.md`, `db/postgres/benchmark_log.csv`, `reports/db_report_section.md` |
| Web interface (FastAPI backend, browser UI, mode toggle, evidence panel, PDF export) | Zijun Wei | `web/README.md`, `reports/web_interface_report_section.md`, sample-mode smoke test above |
| Data pipeline (Semantic Scholar acquisition, DOI normalization, CSV export) | Daniel Cheung (shared with team) | `data/pipeline.py`, `data/scan_pipeline.py`; frozen export itself is external (see §1) |
| Presentation / report assembly | AMS 560 Group 7 (shared) | `reports/`, final report PDF |

Each component's committed README (`db/README.md`, `nlp/README.md`, `annotation/README.md`, `web/README.md`) and, for the critique-v2 branch, `REPRODUCE.md` and `CRITIQUE_V2_RESULTS.md`, are the authoritative detailed instructions — this file is the single entry point the course asks for, not a replacement for them.

**What has NOT been independently verified:** the expanded critique classifier's system-level effect on retrieval precision (database filtering changes were observed and are reproducible; whether those changes are *correct* was only spot-checked on 2 of 14 newly-blocked paths, see report §8.5); post-migration PostgreSQL latency after the deterministic-ancestry schema change (not re-benchmarked); Neo4j parity with the final PostgreSQL snapshot (different corpus). These gaps are stated here deliberately, matching the report's Limitations section, rather than omitted.
