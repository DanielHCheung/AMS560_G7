# RetractGraph — End-to-End Reproduction Guide

**AMS 560 / CSE 542, Group 7 · Windows PowerShell 5.1 first · Draft for team review · December 2026**

This guide reproduces: (A) the browser demo; (B) the full **PostgreSQL-backed two-hop graph** from a frozen CSV export; (C) the original four-class citation classifier and its stored edge predictions; (D) the separate **Critique v2** NLP experiments; and, optionally, (E) the Neo4j graph/benchmark implementation.

> **Current reproducibility status — read before claiming “reproducible from GitHub.”** The scripts, original 600-row gold set, and `annotation/ancestry_edges.csv` were present in the uploaded code snapshot. The four Critique-v2 scripts and approved 400-row first-pass CSV were pushed on `feature/nlp-critique-v2` (first commit `6ba2f66`). **Full PostgreSQL reproduction still requires publishing the exact large CSV archive used for the final reported database snapshot**; the CSV directory is ignored by Git. This guide is based on inspected uploaded source and the team's recorded command outputs, **not** a successful fresh-clone-to-finish run or a live verification of GitHub HEAD (repository access was unavailable to the reviewer). Do not mark that verification as complete until a teammate performs it.

## 0. Reproduction matrix

| Scope | Inputs | Status |
|---|---|---|
| Browser UI in `sample` mode | Git checkout | Available without databases |
| Original 600-row NLP training | `annotation/gold_set_600.csv`, split/training scripts | Reproduced locally |
| New 400-row Critique-v2 experiment | Feature branch containing first-pass CSV + scripts | Reproduced locally |
| PostgreSQL full graph + browser | Full, **version-matched** `large_sample_v1_1000` archive | Rebuilt locally previously; archive must be published |
| Original gold-trained edge labels | Model trained from gold; `annotation/ancestry_edges.csv` | Previously reproduced: 8,210 contexts → 4,100 edge records |
| Expanded-model labels in web UI | Expanded model + separate/restorable PostgreSQL copy | **Not yet integration-tested** |
| Neo4j full graph | Same full archive + separate Neo4j service | Scripts exist; fresh-clone procedure not independently verified |
| Exact numbers from original paper/report | Matching dataset, software versions, model and DB snapshot | Not guaranteed by an alternate export |

### Required frozen dataset

The final PostgreSQL rebuild previously reported **1,057,824 papers**, **2,153,961 citation edges**, and **1,700,304 context rows**. To reproduce these specific values, publish the **same source export** that generated them (reportedly the November 29 `large_sample_v1_1000` export), not just any similarly named folder.

An **older October 22, 2026 archive** was also provided and inspected:

- Archive: `large_sample_v1_1000-20261022T043550Z-1-001.zip` (approximately 441 MB compressed; 1.887 GB uncompressed).
- SHA-256: `d645ba6842b06e82d330984e4d8aea919dfea8ec18eb5517b0b20ff1e7053c1a`.
- Its own `run_summary.json` reports **2,352,385 valid edges** and **1,835,695 context sentences**. These are **not the final PostgreSQL counts**. Use it for a functional rebuild if necessary, but clearly label that reproduction as a **different dataset snapshot**.

**Maintainer must fill before release:** exact final archive filename, accessible dataset URL, SHA-256 hash, date, license/permission-to-redistribute check, and expected database row counts. A local/shared-drive-only download is **not** reproducible for an outside reader.

## 1. Requirements and fresh Git clone

- Windows 10/11, PowerShell 5.1+, Git, Python 3.11+ (the project's Windows development also ran Python 3.14), and Docker Desktop with Linux containers.
- Allow ample free disk space for the ~2 GB extracted CSVs, PostgreSQL indexes/data, and optionally a second DB/Neo4j copy. Set sufficient Docker memory and shared memory; resource requirements vary.
- GitHub repository access (the repository might require team access).

```powershell
# In a new PowerShell window; choose a folder other than an existing worktree.
cd "C:\__GRAD\AMS 560"
git clone --branch feature/nlp-critique-v2 --single-branch https://github.com/DanielHCheung/AMS560_G7.git AMS560_G7_reproduction
cd .\AMS560_G7_reproduction

git rev-parse HEAD
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install pandas numpy scipy scikit-learn joblib psycopg2-binary fastapi uvicorn neo4j
```

For DistilBERT reproduction **only**, additionally install `torch` and `transformers` from `nlp/requirements.txt`. Capture `python -m pip freeze > reproduction_packages.txt` and `git rev-parse HEAD` in the submission manifest. Package versions are not completely pinned yet, so cross-platform bit-for-bit predictions are not promised.

## 2. Quick smoke test — UI without databases

In PowerShell terminal A:

```powershell
$env:RETRACTGRAPH_SOURCE = "sample"
python -m uvicorn web.api.main:app --host 127.0.0.1 --port 8000
```

In terminal B:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/status"
Start-Process "http://127.0.0.1:8000/"
```

Expected: `/api/status` says `source: sample`; the browser loads. **This is not proof that PostgreSQL, the full graph, or new NLP deployment works.** Stop terminal A with Ctrl+C before switching it to database mode.

## 3. Stage the frozen full-graph CSVs

Download the **exact frozen archive** from the URL published by the team. At present, no confirmed public download URL is included here. Save the archive in Downloads and check its checksum against the published manifest.

```powershell
# Replace the placeholder with the EXACT archive file supplied by the team.
$archive = "$env:USERPROFILE\Downloads\<FROZEN_LARGE_SAMPLE_ARCHIVE>.zip"
Get-FileHash -LiteralPath $archive -Algorithm SHA256

# The ZIP must contain a top-level `large_sample_v1_1000/` directory.
Expand-Archive -LiteralPath $archive -DestinationPath ".\data" -Force

$dir = ".\data\large_sample_v1_1000"
@("top_n_papers.csv", "k1_edges.csv", "k2_edges.csv", "contexts_sentences.csv") |
  ForEach-Object { "$_ : $(Test-Path (Join-Path $dir $_))" }
```

All four checks must show `True`. `run_summary.json` should be preserved with the archive. **The live Semantic Scholar acquisition scripts are not an exact deterministic replacement for frozen exports**; APIs and coverage change over time.

## 4. Start PostgreSQL 16 and initialize the schema

Choose a local password (don't commit it). The team's prior Docker rebuild mapped **host 55432 → container 5432**. These commands use a new named container; if `ams560-pg` already exists, inspect it and `docker start ams560-pg` instead of running `docker run` again.

```powershell
$env:PGHOST = "127.0.0.1"
$env:PGPORT = "55432"
$env:PGUSER = "meet"
$env:PGDATABASE = "retractgraph"
$env:PGPASSWORD = Read-Host "Choose a local PostgreSQL password"

docker run -d --name ams560-pg --shm-size=1g `
  -e "POSTGRES_USER=meet" `
  -e "POSTGRES_PASSWORD=$env:PGPASSWORD" `
  -e "POSTGRES_DB=retractgraph" `
  -p "127.0.0.1:55432:5432" `
  -v "ams560_pgdata:/var/lib/postgresql/data" `
  postgres:16

docker exec ams560-pg pg_isready -U meet -d retractgraph
```

**Destructive warning:** `db/postgres/schema.sql` drops and recreates tables. Run it **only against a newly created/empty reconstruction database**.

```powershell
docker cp .\db\postgres\schema.sql ams560-pg:/tmp/schema.sql
docker exec ams560-pg psql -U meet -d retractgraph -v ON_ERROR_STOP=1 -f /tmp/schema.sql
```

### Import the large CSVs

**Known code issue:** `db/postgres/import_data.py` hard-codes port `5432`, ignoring `PGPORT`; use this PowerShell wrapper for host port `55432` without editing tracked code. `psycopg2` also reads `PGPASSWORD` from the environment.

```powershell
@'
import os
from db.postgres import import_data as m
m.DB_CONFIG.update({
    "dbname": os.environ["PGDATABASE"],
    "user": os.environ["PGUSER"],
    "host": os.environ["PGHOST"],
    "port": int(os.environ["PGPORT"]),
})
m.main()
'@ | python -
```

This import can take minutes and must not be interrupted. Check counts with:

```powershell
docker exec ams560-pg psql -U meet -d retractgraph -c "SELECT count(*) AS papers FROM papers;"
docker exec ams560-pg psql -U meet -d retractgraph -c "SELECT count(*) AS edges FROM citation_edges;"
docker exec ams560-pg psql -U meet -d retractgraph -c "SELECT count(*) AS contexts FROM citation_contexts;"
```

Compare with the **manifest for your exact frozen export**. Differences across dataset versions do not automatically mean the importer failed.

### Optimize and create the ancestry materialized view

```powershell
docker cp .\db\postgres\optimize.sql ams560-pg:/tmp/optimize.sql
docker exec ams560-pg psql -U meet -d retractgraph -v ON_ERROR_STOP=1 -f /tmp/optimize.sql

docker exec ams560-pg psql -U meet -d retractgraph -c "SELECT count(*) FROM retracted_ancestry;"
docker exec ams560-pg psql -U meet -d retractgraph -c "SELECT indexname FROM pg_indexes WHERE tablename = 'retracted_ancestry';"
```

`optimize.sql` includes costly `CLUSTER`/`VACUUM` operations and constructs a unique `idx_ancestry_unique` required by `load_intents.py`'s `REFRESH MATERIALIZED VIEW CONCURRENTLY`. A previous rebuild hit a Docker shared-memory error during `VACUUM` after the view already existed; **if the script fails, do not silently continue**. Ensure the view exists and the unique index exists before running the loader. Increase Docker resources and rerun or isolate the failed phases with the database teammate. The `--shm-size=1g` option is intended to reduce this particular risk, not guarantee success.

## 5. Rebuild the original selected four-class classifier

Run from the repository root, in the active virtualenv:

```powershell
python .\nlp\prepare_matt_training_data.py
python .\nlp\prepare_gold_training_data.py

python .\nlp\train_baseline.py `
  --train .\nlp\data\gold_train.csv `
  --validation .\nlp\data\gold_validation.csv `
  --output .\nlp\artifacts\tfidf_logreg_gold_reference.joblib `
  --validation-predictions .\nlp\artifacts\gold_reference_validation.csv
```

The recorded gold split is **390 train / 60 validation / 150 holdout**; the local reproduction returned **validation macro-F1 ≈ 0.3944**. Do **not** train on the 150-row original holdout. The historical 70% accuracy / 0.692 weighted F1 was measured on that original holdout in a separate, already reported evaluation.

### Predict graph-edge citation labels

This uses the provided ~8,210-row `annotation/ancestry_edges.csv` and aggregates to ~4,100 unique `(source_doi, cited_doi)` edges:

```powershell
Test-Path .\annotation\ancestry_edges.csv
python .\nlp\predict_baseline.py `
  --input .\annotation\ancestry_edges.csv `
  --model .\nlp\artifacts\tfidf_logreg_gold_reference.joblib `
  --row-output .\nlp\artifacts\gold_ancestry_context_predictions.csv `
  --edge-output .\nlp\artifacts\gold_ancestry_edge_predictions.csv
```

**Warning:** `load_intents.py` **clears every existing** `citation_edges.classified_intent` value before loading the new prediction file. The first reconstruction should be on a fresh database. Do not use this command on a teammate's working database or overwrite an established prediction snapshot without backup.

```powershell
python .\db\postgres\load_intents.py .\nlp\artifacts\gold_ancestry_edge_predictions.csv
```

Previously recorded reference result on the rebuilt final dataset: **4,100 / 4,100 matched**, 2,158 Mention, 1,833 Reliance, 13 Critique, and 96 NULL edges; the materialized view was refreshed. Expect different figures with a changed source snapshot or software stack.

## 6. Run and verify the full PostgreSQL-backed browser

Use a new terminal (activate `.venv`, and set the same `PG*` values as above; environment variables are per-terminal):

```powershell
$env:PGHOST = "127.0.0.1"
$env:PGPORT = "55432"
$env:PGUSER = "meet"
$env:PGDATABASE = "retractgraph"
$env:PGPASSWORD = Read-Host "Local PostgreSQL password"
$env:RETRACTGRAPH_SOURCE = "postgres"

python -m uvicorn web.api.main:app --host 127.0.0.1 --port 8001
```

From a separate terminal:

```powershell
Invoke-RestMethod "http://127.0.0.1:8001/api/status"
Invoke-RestMethod "http://127.0.0.1:8001/api/paper?doi=10.1002/jcp.24162"
Invoke-RestMethod "http://127.0.0.1:8001/api/ancestry?doi=10.1002/jcp.24162&mode=graph"
Invoke-RestMethod "http://127.0.0.1:8001/api/ancestry?doi=10.1002/jcp.24162&mode=context"
Start-Process "http://127.0.0.1:8001/"
```

**PASS:** status says `postgres`, DOI lookup returns metadata, two ancestry modes return JSON, and the browser shows results and context evidence. An empty or blocked path is **not** a scientific exoneration. Database query timings do not equal browser/network response timings.

## 7. Reproduce the new Critique-v2 NLP experiment (separate from deployment)

The branch must contain these committed files:

- `nlp/sample_critique_candidates.py`
- `nlp/prepare_critique_v2_experiment.py`
- `nlp/compare_critique_v2.py`
- `nlp/train_binary_critique_v2.py`
- `nlp/data/critique_v2/critique_candidates_AI_annotated_v2_1.csv` (**first-pass**, user-approved; do not substitute second-pass revisions)

The original 400 labels were **207 Reliance, 83 Mention, 34 Critique, 76 Unclear**. They are **AI-assisted, project-member-approved annotations**, not independently double-human-adjudicated gold labels. The candidate-generation script queries PostgreSQL, but **repeating the training comparison does not require PostgreSQL** once the 400-row CSV is supplied.

```powershell
python .\nlp\prepare_critique_v2_experiment.py

python .\nlp\train_baseline.py `
  --train .\nlp\data\critique_v2\experiment\expanded_train.csv `
  --validation .\nlp\data\critique_v2\experiment\expanded_validation.csv `
  --output .\nlp\artifacts\tfidf_logreg_critique_v2.joblib `
  --validation-predictions .\nlp\artifacts\critique_v2_expanded_val_predictions.csv

python .\nlp\compare_critique_v2.py --split validation
python .\nlp\train_binary_critique_v2.py

# Reproduces the ALREADY-OPENED historic new test comparison.
# Do not select/tune new models based on this test.
python .\nlp\compare_critique_v2.py --split test
```

Expected split: **240 new train + original 390 = 630 expanded train**, plus 60 new validation and 100 new test. On the **same new 100-row targeted/AI-assisted test**: original versus expanded **macro-F1 0.273 → 0.433**, **Critique F1 0.00 → 0.40**, **accuracy 0.50 → 0.51**. Expanded Critique detection: **2 true positives from 8 Critiques**. The binary detector's **0.286 F1** was obtained on **60 new development-validation rows with just five Critiques**; it is **not a new final test result**.

### Optional and isolated: use expanded model in PostgreSQL

**Not yet validated as a system improvement.** First, make a full database backup/clone and choose a **different** database name (for example `retractgraph_v2`); the loader overwrites classification labels. A clone requires substantial extra disk space.

```powershell
# Back up inside the container to avoid PowerShell 5.1 corrupting binary pg_dump output.
docker exec ams560-pg pg_dump -U meet -Fc -f /tmp/retractgraph_before_v2.dump retractgraph
docker cp ams560-pg:/tmp/retractgraph_before_v2.dump .\retractgraph_before_v2.dump

docker exec ams560-pg createdb -U meet retractgraph_v2
docker exec ams560-pg pg_restore -U meet -d retractgraph_v2 /tmp/retractgraph_before_v2.dump

python .\nlp\predict_baseline.py `
  --input .\annotation\ancestry_edges.csv `
  --model .\nlp\artifacts\tfidf_logreg_critique_v2.joblib `
  --row-output .\nlp\artifacts\v2_ancestry_context_predictions.csv `
  --edge-output .\nlp\artifacts\v2_ancestry_edge_predictions.csv

# Configure environment and load ONLY into the restored clone.
$env:PGDATABASE = "retractgraph_v2"
python .\db\postgres\load_intents.py .\nlp\artifacts\v2_ancestry_edge_predictions.csv
```

Confirm the clone contains its ancestry materialized view and its unique index before loading; restore/refresh if necessary. For browser comparison, run one server pointed at `retractgraph` and another at `retractgraph_v2` with different ports. Compare edge distributions, Mode 1/Mode 2 path counts, removed paths, and hand-checked examples. **A larger Critique F1 does not by itself demonstrate fewer false ancestry removals.** Do not call the v2 database “production” or overwrite the original until reviewed.

## 8. Optional Neo4j graph rebuild and benchmark

Neo4j is a **separate comparative backend**; the current FastAPI application uses PostgreSQL or sample mode, not live Neo4j. The original Neo4j report used an earlier, non-identical corpus, so numerical head-to-head results require reloading both engines from the same frozen archive.

The Neo4j importer currently contains a **hard-coded development password**. Do **not** reuse or commit that credential; use the environment-variable override shown here. Its importer does not load the PostgreSQL citation-context sentences or newly classified intent edges. Thus, **Neo4j graph reconstruction is reproducible as a component**, but parity with the PostgreSQL context-aware model requires additional verified label-loading work.

```powershell
$env:NEO4J_PASSWORD = Read-Host "Choose a local Neo4j password"
docker run -d --name ams560-neo4j `
  -p "127.0.0.1:7474:7474" -p "127.0.0.1:7687:7687" `
  -e "NEO4J_AUTH=neo4j/$env:NEO4J_PASSWORD" `
  -v "ams560_neo4j_data:/data" neo4j:5

docker cp .\db\neo4j\schema.cypher ams560-neo4j:/tmp/schema.cypher
docker exec ams560-neo4j cypher-shell -u neo4j -p "$env:NEO4J_PASSWORD" -f /tmp/schema.cypher

@'
import os
from db.neo4j import import_data as m
m.NEO4J_URI = "bolt://127.0.0.1:7687"
m.NEO4J_USER = "neo4j"
m.NEO4J_PASSWORD = os.environ["NEO4J_PASSWORD"]
m.main()
'@ | python -
```

The optional `db/neo4j/optimize.cypher`, `db/neo4j/benchmark.py`, and `db/compare_benchmark.py` exist, but their full fresh-clone behavior has **not** been independently validated with this version. In particular, `optimize.cypher` contains multiple precomputation passes; inspect and test with the DB owner before executing it on a large graph. Do not quote the old cross-database latency figures as if the corpus snapshots were identical.

## 9. Validation checklist (attach evidence to the final submission)

- [ ] Exact Git revision and branch recorded (`git rev-parse HEAD`).
- [ ] All dependencies install successfully from a fresh environment; versions saved.
- [ ] UI sample mode opens and `/api/status` returns `sample`.
- [ ] Frozen full-data archive has an **accessible download URL, checksum, and manifest**.
- [ ] PostgreSQL imports the matching export; paper, edge, context counts recorded.
- [ ] Optimized `retracted_ancestry` view exists and has a unique index.
- [ ] Original gold TF-IDF model regenerated from the 390/60 split.
- [ ] 8,210 ancestry contexts and 4,100 distinct edge predictions reproduced (for compatible snapshot/input).
- [ ] Intent loader matches all 4,100 edges on the final database and refreshes ancestry.
- [ ] PostgreSQL-backed `/api/status`, `/api/paper`, `/api/ancestry` (both modes), `/api/contexts` verified.
- [ ] Expanded four-class and binary Critique experiments reproduced and separately reported.
- [ ] The expanded model's system-level labels and path-removal changes are **either separately validated or explicitly marked as untested**.
- [ ] Optional Neo4j import/optimized benchmark verified on the same corpus, or limitations documented.
- [ ] Security audit: no passwords, API keys, private data, or locally generated dumps committed.
- [ ] Fresh reviewer repeats the guide from a new clone and attaches screenshots/logs.

## 10. Known limitations and troubleshooting

| Symptom | Cause/action |
|---|---|
| GitHub clone returns permission error | Confirm repo visibility/team access; this guide's author could not independently read live GitHub HEAD. |
| `FileNotFoundError` for `k1_edges.csv`, `k2_edges.csv`, `contexts_sentences.csv` | Archive absent or wrong nesting; expected `data/large_sample_v1_1000/`. |
| `connection refused` on `55432` | Check Docker Desktop/container status and port mapping (`docker ps`). |
| `no password supplied` | Set `PGPASSWORD` in **the same terminal** that runs Python. |
| PostgreSQL importer/benchmark still tries `5432` | Import/benchmark scripts contain hard-coded config. Use wrapper here or refactor the scripts to use `PG*`. |
| `No space left on device` during PostgreSQL `VACUUM` | Often Docker shared-memory exhaustion; allocate more `--shm-size`/resources and complete missing optimization phases. |
| `REFRESH MATERIALIZED VIEW CONCURRENTLY` fails | Confirm materialized view exists and unique `idx_ancestry_unique` was created. |
| UI says `sample` instead of `postgres` | Explicitly set `RETRACTGRAPH_SOURCE=postgres` **before** starting Uvicorn. |
| Test prediction distributions differ | Confirm exact dataset/version, original vs expanded model artifact, annotation file, package versions, and edge aggregation. |
| Pandas inplace-deprecation warning | Warning observed under pandas 3.1; it did not prevent the Critique v2 split preparation. |

## 11. Before declaring the repository fully self-contained

Maintainers should: (1) publish the **version-matched** full graph archive with provenance, checksum, and access instructions; (2) remove hard-coded PostgreSQL/Neo4j credentials and port assumptions; (3) publish a pinned dependency lock/environment and container configuration; (4) add automated smoke tests for the model → edge CSV → DB → API path; (5) use a single frozen Git tag/release that includes this guide; and (6) have a second teammate perform a complete clean checkout using no unpublished local files. Store generated models/dumps as named reproducible release artifacts if exact inference results are required; avoid committing multi-GB inputs or passwords directly to Git.

**Scientific interpretation:** RetractGraph identifies two-hop retracted ancestry and shows stored citation evidence. A `Critique` prediction, a filtered path, or a low heuristic risk score **does not prove that a downstream paper is safe or scientifically valid**. The current experiments establish component behavior and some classifier improvements, **not a validated increase in ancestry-retrieval precision**.


<!-- BEGIN DETERMINISTIC_ANCESTRY_REPRODUCTION_2026 -->
## Reproduce the original-versus-expanded Critique database comparison

**Preconditions:** PostgreSQL 16 container `ams560-pg` has baseline database `retractgraph`; the original prediction labels are loaded there; the `retractgraph_v2` database has been separately created/restored from the same snapshot. This procedure **does not** create a graph dataset or train the models; follow the earlier ingestion/training steps in this guide first. Keep database dumps outside version control. Run PowerShell commands from the repository root with the project virtual environment activated.

### 1. Generate and load expanded edge predictions

The expanded model artifact is `nlp/artifacts/tfidf_logreg_critique_v2.joblib`. The ancestry edge-context input is `annotation/ancestry_edges.csv`. Generate predictions:

```powershell
python .\nlp\predict_baseline.py `
  --input ".\annotation\ancestry_edges.csv" `
  --model ".\nlp\artifacts\tfidf_logreg_critique_v2.joblib" `
  --row-output ".\nlp\artifacts\v2_context_predictions.csv" `
  --edge-output ".\nlp\artifacts\v2_edge_predictions.csv"
```

Set the PostgreSQL connection for **the experimental database only** (supply `PGPASSWORD` locally, never in Git or a pasted transcript):

```powershell
$env:PGHOST = "127.0.0.1"
$env:PGPORT = "55432"
$env:PGUSER = "meet"
$env:PGDATABASE = "retractgraph_v2"
$env:PGPASSWORD = Read-Host "PostgreSQL password"
python .\db\postgres\load_intents.py ".\nlp\artifacts\v2_edge_predictions.csv"
```

The loader replaces `citation_edges.classified_intent` labels **in the selected database** and refreshes `retracted_ancestry` concurrently. Verify `PGDATABASE` before running it; do not point this step at the baseline database. In the measured run, 4,100 predicted edge rows matched 4,100 database edges. Use the gold-reference model and corresponding gold edge predictions only if regenerating the baseline from scratch.

### 2. Apply deterministic tie-breaking to BOTH databases

The exact migration file `db/postgres/migrations/deterministic_ancestry.sql` drops/recreates `retracted_ancestry`, its source and intent indexes, and its `(source_doi, retracted_doi)` unique index, inside a transaction. It does not update `citation_edges`. This is a **materialized-view schema migration**, not merely a `REFRESH`: `REFRESH` by itself does not alter the `ROW_NUMBER()` definition. Stop or temporarily avoid API traffic while rebuilding each view.

```powershell
docker cp .\db\postgres\migrations\deterministic_ancestry.sql ams560-pg:/tmp/deterministic_ancestry.sql
foreach ($db in @("retractgraph", "retractgraph_v2")) {
    docker exec ams560-pg psql -v ON_ERROR_STOP=1 -U meet -d $db -f /tmp/deterministic_ancestry.sql
    if ($LASTEXITCODE -ne 0) { throw "Migration failed for $db" }
}
```

The tie-breaker is `ORDER BY hop ASC, via_doi ASC NULLS FIRST`. Verify three indexes exist in each database: `idx_ancestry_source`, `idx_ancestry_source_intent`, and `idx_ancestry_unique`. The observed post-migration materialized-view row count was 8,725 for each database.

### 3. Export the two comparable materialized views

```powershell
New-Item -ItemType Directory -Force .\nlp\artifacts\path_comparison | Out-Null
foreach ($pair in @(@("retractgraph", "original_paths.csv"), @("retractgraph_v2", "expanded_paths.csv"))) {
    $db = $pair[0]
    $dest = Join-Path ".\nlp\artifacts\path_comparison" $pair[1]
    docker exec ams560-pg psql -U meet -d $db -c "\copy (SELECT source_doi, retracted_doi, hop, via_doi, classified_intent, via_intent FROM retracted_ancestry WHERE source_doi IS NOT NULL) TO STDOUT WITH CSV HEADER" |
        Set-Content -Encoding utf8 $dest
    if ($LASTEXITCODE -ne 0) { throw "Export failed for $db" }
}
```

### 4. Reproduce the paired comparison

```powershell
python .\nlp\compare_ancestry_exports.py `
  .\nlp\artifacts\path_comparison\original_paths.csv `
  .\nlp\artifacts\path_comparison\expanded_paths.csv
```

For the measured exports the expected output is 8,725 matching unique pairs; zero `hop`/`via_doi` differences; 27 baseline blocked entries and 39 expanded blocked entries; **14 newly removed and 2 restored**; 25 versus 35 affected source papers; and 9 versus 14 fully cleared source papers. These are comparisons of **representative** ancestry entries and must not be presented as an empirical estimate of classification correctness.

### 5. Qualitatively inspect changed edges

Inspect the path edge DOIs in the source citation-context CSV `annotation/ancestry_edges.csv`, not only the aggregated edge labels. Examples include `10.1016/j.cell.2008.03.029` â†’ `10.1016/j.cell.2007.07.007` (explicit contrasting claim, plausible Critique), and `10.1105/tpc.112.106542` â†’ `10.1104/pp.109.136812` (cites a previous method, likely false-positive Critique). Record human adjudication and note that multiple removed ancestry entries can share one changed classified edge. Re-run UI and timing benchmarks after migration before claiming unchanged latency.
<!-- END DETERMINISTIC_ANCESTRY_REPRODUCTION_2026 -->
