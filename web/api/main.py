"""RetractGraph web API.

Run from the repository root:
    uvicorn web.api.main:app --reload
Set RETRACTGRAPH_SOURCE=postgres to query the database instead of the sample.
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .export_pdf import build_lookup_pdf, pdf_filename
from .sources import load_source

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
DOI_PREFIX = re.compile(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)

app = FastAPI(title="RetractGraph")


@lru_cache(maxsize=1)
def source():
    return load_source()


def get_source():
    try:
        return source()
    except Exception as exc:
        raise HTTPException(503, f"Data source unavailable: {exc}") from exc


def normalize_doi(raw: str) -> str:
    doi = DOI_PREFIX.sub("", raw.strip()).strip().lower()
    if not doi.startswith("10.") or "/" not in doi:
        raise HTTPException(422, f"Not a DOI: {raw!r}")
    return doi


@app.get("/api/status")
def status():
    src = get_source()
    return {
        "source": src.name,
        "note": getattr(src, "note", None),
        "sample_dois": src.sample_dois(),
    }


@app.get("/api/paper")
def paper(doi: str = Query(...)):
    doi = normalize_doi(doi)
    src = get_source()
    result = src.paper(doi)
    if result is None:
        where = "the sample data" if src.name == "sample" else "the citation graph"
        raise HTTPException(404, f"{doi} is not in {where}")
    return result


@app.get("/api/ancestry")
def ancestry(doi: str = Query(...), mode: Literal["graph", "context"] = "context"):
    return get_source().ancestry(normalize_doi(doi), mode)


@app.get("/api/contexts")
def contexts(source_doi: str = Query(..., alias="source"), cited_doi: str = Query(..., alias="cited")):
    return get_source().contexts(normalize_doi(source_doi), normalize_doi(cited_doi))


@app.get("/api/export.pdf")
def export_pdf(doi: str = Query(...), mode: Literal["graph", "context"] = "context"):
    doi = normalize_doi(doi)
    src = get_source()
    paper = src.paper(doi)
    if paper is None:
        where = "the sample data" if src.name == "sample" else "the citation graph"
        raise HTTPException(404, f"{doi} is not in {where}")
    ancestry = src.ancestry(doi, mode)
    try:
        pdf = build_lookup_pdf(paper, ancestry)
    except Exception as exc:
        raise HTTPException(500, f"PDF export failed: {exc}") from exc
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{pdf_filename(doi, mode)}"'},
    )


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
