# Data pipelines

This folder contains two ways to build a two-hop citation dataset from
Retraction Watch candidates and Semantic Scholar data. Choose one based on the
inputs available; the pipelines have different selection rules and output
schemas.

## Shared input

Both scripts expect a Retraction Watch CSV with `OriginalPaperDOI` and either
`Subject` or `Subject2` columns. They select unique papers whose subject
contains `(BLS)`. The repository-level dataset is named
`retraction_watch-3.csv`; pass its path explicitly if using that file.

Install the Python dependencies from the repository root:

```bash
python3 -m pip install pandas requests python-dotenv duckdb
```

## Pipeline 1: Semantic Scholar API

[`pipeline.py`](./pipeline.py) requests citation counts and references directly
from the Semantic Scholar Graph API. It ranks candidates by citation count,
then follows references for the requested number of hops. This is useful when
you do not have local Semantic Scholar corpus exports.

```bash
python3 data/pipeline.py \
  --csv data/retraction_watch-3.csv \
  --top-n 1000 \
  --hops 2 \
  --output-dir data/output/api-v1
```

The API request rate is limited to 1 request per second by default. If
available, provide an API key in the `SEMANTICS_API` environment variable (or
in a local `.env` file); do not commit credentials. Use `--limit N` for a
smaller test run.

Each run creates a timestamped subfolder inside the output directory with:

- `top_n_papers.csv` and `candidate_citation_counts.csv`
- `k1_edges.csv` and `k2_edges.csv` (depending on `--hops`)
- `contexts_sentences.csv` and `reference_fetch_status.csv`
- `run_summary.json`

The reusable SQLite API cache is stored in the output directory by default.
Unknown citation counts or incomplete reference fetches are reported in the
summary; a run may be marked `PARTIAL`.

## Pipeline 2: local Semantic Scholar corpus scan

[`scan_pipeline.py`](./scan_pipeline.py) scans local paper and citation JSONL
gzip exports using DuckDB. Use this when the corpus files are available; it
avoids making API requests for each paper. The inputs are directories
containing `.gz` files: one for paper metadata and one for citations.

```bash
python3 data/scan_pipeline.py \
  --csv data/retraction_watch-3.csv \
  --papers-dir /path/to/paper-exports \
  --citations-dir /path/to/citation-exports \
  --top-n 1000 \
  --hops 2 \
  --output-dir data/output/scan-v2 \
  --work-dir data/output/scan-v2/scan_work
```

Before ranking, this pipeline excludes candidates whose observed first-hop
references exceed the missing-context threshold (default `0.30`). It writes
resolved edges and contexts separately from unresolved rows, along with
candidate/reference quality reports and `run_summary.json`. Resume a run with
the same input files, options, and `--work-dir`; use a new work directory if
the inputs or selection options change.

## Choosing and using outputs

| | API pipeline | Local-corpus pipeline |
|---|---|---|
| Script | `pipeline.py` | `scan_pipeline.py` |
| Data source | Semantic Scholar API | Local paper and citation `.gz` exports |
| Root selection | Citation-count ranking | Quality filter, then citation-count ranking |
| Incomplete data | Fetch status and run summary | Unresolved-edge files and quality reports |

Both pipelines default to two hops and produce CSVs for downstream work, but
their columns and handling of unresolved records differ. Check the output
headers and `run_summary.json` before passing generated files to another
component. Generated outputs, caches, and DuckDB work files belong under an
output directory rather than being mixed with the source scripts.
