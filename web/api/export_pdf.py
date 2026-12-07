"""Build a short PDF summary of a RetractGraph lookup."""

from __future__ import annotations

from datetime import date, datetime, timezone
from io import BytesIO


def _safe(text) -> str:
    if text is None:
        return ""
    # Core PDF fonts are Latin-1; replace unsupported characters.
    return str(text).encode("latin-1", "replace").decode("latin-1")


def _intent(value) -> str:
    return value or "Insufficient context"


def build_lookup_pdf(paper: dict, ancestry: dict) -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    width = pdf.epw

    def write(text, bold=False, size=10, h=5):
        pdf.set_font("Helvetica", "B" if bold else "", size)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(width, h, _safe(text))

    write("RetractGraph lookup report", bold=True, size=16, h=10)
    write(f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", size=10, h=6)
    pdf.ln(2)

    mode = ancestry.get("mode", "")
    mode_label = "Graph-only" if mode == "graph" else "Context-aware"
    write("Queried paper", bold=True, size=12, h=8)
    write(f"Title: {paper.get('title') or 'Untitled paper'}")
    write(f"DOI: {paper.get('doi')}")
    write(f"Journal: {paper.get('journal') or 'n/a'}")
    write(f"Retracted: {paper.get('is_retracted')}")
    write(f"Mode: {mode_label}")

    if paper.get("has_references") is False:
        pdf.ln(2)
        write(
            "This paper's references are not in the dataset, so its citation ancestry cannot be traced.",
            bold=True,
            size=11,
        )
        return bytes(pdf.output())

    risk = ancestry.get("risk") or {}
    pdf.ln(2)
    write("Summary", bold=True, size=12, h=8)
    write(
        f"Retracted ancestors shown: {len(ancestry.get('paths') or [])}. "
        f"Paths removed by Critique filter: {len(ancestry.get('removed') or [])}. "
        f"Context-aware risk score: {float(risk.get('score') or 0):.4f} "
        f"from {risk.get('ancestors', 0)} ancestor(s). "
        "The risk score is always context-aware; the mode toggle only changes the path list."
    )

    def write_paths(title: str, paths: list):
        pdf.ln(2)
        write(title, bold=True, size=12, h=8)
        if not paths:
            write("None.")
            return
        for i, path in enumerate(paths, 1):
            r = path.get("retracted") or {}
            via = path.get("via")
            write(
                f"{i}. Hop {path.get('hop')} · severity {r.get('severity') or 'UNKNOWN'}",
                bold=True,
            )
            write(f"Retracted: {r.get('title') or r.get('doi')} ({r.get('doi')})")
            if via:
                write(
                    f"Via: {via.get('title') or via.get('doi')} ({via.get('doi')}); "
                    f"via intent: {_intent(path.get('via_intent'))}"
                )
            write(f"Edge into retracted paper: {_intent(path.get('classified_intent'))}")
            if r.get("reason"):
                write(f"Retraction reason: {r.get('reason')}")
            if r.get("retracted_on"):
                write(f"Retracted on: {r.get('retracted_on')}")
            if path.get("blocked"):
                write("Marked Critique / dropped in context-aware mode.")
            elif path.get("contribution") is not None:
                write(f"Risk contribution: {float(path['contribution']):.4f}")
            pdf.ln(1)

    write_paths("Ancestry paths", ancestry.get("paths") or [])
    if ancestry.get("removed"):
        write_paths("Paths removed (Critique)", ancestry.get("removed") or [])

    pdf.ln(3)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        width,
        4,
        _safe(
            "RetractGraph reports citation chains and evidence; it does not judge whether the queried paper is valid."
        ),
    )
    return bytes(pdf.output())


def pdf_filename(doi: str, mode: str) -> str:
    safe = doi.replace("/", "_").replace("\\", "_")
    return f"retractgraph_{safe}_{mode}_{date.today().isoformat()}.pdf"
