# RetractGraph — Web Interface

**Owner:** Zijun Wei (Visualization)  
**Report section:** `reports/web_interface_report_section.md`

The browser UI and FastAPI backend for paper lookup, Mode 1 / Mode 2 ancestry, citation evidence, context-aware risk score, and formal PDF export. The interface never runs the NLP model at request time; it reads precomputed database fields (or a small sample fixture).

---

## Layout

```text
web/
├── README.md
├── requirements.txt          # fastapi, uvicorn, psycopg2-binary, fpdf2
├── api/
│   ├── main.py               # HTTP API + static hosting
│   ├── sources.py            # sample | postgres data sources
│   ├── export_pdf.py         # formal lookup-report PDF
│   └── sample_data.json      # offline smoke-test fixture
└── static/
    ├── index.html
    ├── app.js
    └── styles.css
```

### API

| Endpoint | Returns |
|---|---|
| `GET /api/status` | Active source (`sample` / `postgres`) |
| `GET /api/paper?doi=` | Paper metadata + `has_references` |
| `GET /api/ancestry?doi=&mode=graph\|context` | Paths, removed Critique paths, context-aware risk |
| `GET /api/contexts?source=&cited=` | Citation sentences for an edge |
| `GET /api/export.pdf?doi=&mode=` | Formal PDF report download |

---

## Run (sample data, no database)

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
pip install -r web/requirements.txt
python -m uvicorn web.api.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Sample mode includes `10.1038/nrc1840` (mode switch) and `10.1038/oby.2006.71` (empty ancestry).

---

## Run (PostgreSQL)

Requires a loaded `retractgraph` database (see root `README.md` §4.C and `db/README.md`).

**PowerShell:**
```powershell
$env:RETRACTGRAPH_SOURCE="postgres"
$env:PGPASSWORD="retractgraph"    # if your local Postgres requires it
.\.venv\Scripts\python -m uvicorn web.api.main:app --host 127.0.0.1 --port 8000
```

**bash:**
```bash
export RETRACTGRAPH_SOURCE=postgres
export PGPASSWORD=retractgraph    # if needed
python -m uvicorn web.api.main:app --host 127.0.0.1 --port 8000
```

Optional connection overrides: `PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE` (defaults match `db/postgres`: user `meet`, db `retractgraph`, localhost:5432).

There should be **no** yellow sample-data banner. Useful demo DOIs:

| DOI | Expected |
|---|---|
| `10.1016/j.virol.2008.07.035` | Graph-only 1 → context-aware 0 (Critique) |
| `10.1002/jcp.24162` | 11 ancestors |
| `10.1016/j.molcel.2009.08.017` | 7 ancestors |
| `10.1038/oby.2006.71` | 0 ancestors (traceable) |

**Download PDF** writes a formal text report for the current DOI and mode (not a screenshot of the page).

---

## Notes

- The risk score is always the **context-aware** total; the mode toggle only changes which paths are listed.
- Papers with no outgoing edges in the dataset show “cannot be traced,” which is not the same as zero retracted ancestors.
- Critique filtering uses the same rule as the DB: a path is blocked if `classified_intent` or `via_intent` is Critique.
