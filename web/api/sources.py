"""Data sources for the RetractGraph web API.

Both sources return the same plain-dict shapes so the frontend does not know
which one is active. Critique filtering for context-aware mode is decided in
SQL (`blocked` column) for PostgreSQL; the sample source mirrors that rule.
"""

import json
import os
from decimal import Decimal
from pathlib import Path

SEVERITY_WEIGHT = {"HIGH": 1.0, "MEDIUM": 0.6, "LOW": 0.3}
INTENT_WEIGHT = {"Reliance": 1.0, "Mention": 0.5}

PAPER_SQL = """
SELECT p.doi, p.title, p.is_retracted, p.retraction_severity, p.retraction_reason,
       p.retraction_date, p.journal,
       EXISTS (SELECT 1 FROM citation_edges e WHERE e.source_doi = p.doi) AS has_references
FROM papers p
WHERE p.doi = %s
"""

ANCESTRY_SQL = """
SELECT a.hop,
       a.retracted_doi,
       a.retracted_title,
       a.severity,
       a.reason,
       a.retracted_on,
       a.via_doi,
       v.title AS via_title,
       a.via_intent,
       a.classified_intent,
       (a.classified_intent = 'Critique' OR a.via_intent = 'Critique') IS TRUE AS blocked,
       CASE a.severity
           WHEN 'HIGH'   THEN 1.0
           WHEN 'MEDIUM' THEN 0.6
           WHEN 'LOW'    THEN 0.3
           ELSE 0.5
       END
       * (1.0 / a.hop)
       * CASE a.classified_intent
           WHEN 'Reliance' THEN 1.0
           WHEN 'Mention'  THEN 0.5
           ELSE 0.75
         END AS contribution
FROM retracted_ancestry a
LEFT JOIN papers v ON v.doi = a.via_doi
WHERE a.source_doi = %s
ORDER BY
    CASE a.severity WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
    a.hop,
    a.retracted_doi
"""

EDGE_SQL = """
SELECT classified_intent, raw_intent
FROM citation_edges
WHERE source_doi = %s AND cited_doi = %s
"""

CONTEXTS_SQL = """
SELECT context_sentence
FROM citation_contexts
WHERE source_doi = %s AND cited_doi = %s
ORDER BY id
LIMIT %s
"""

MAX_SENTENCES = 25


def _contribution(severity, hop, intent):
    return (
        SEVERITY_WEIGHT.get(severity, 0.5)
        * (1.0 / hop)
        * INTENT_WEIGHT.get(intent, 0.75)
    )


def build_ancestry(doi, mode, rows):
    """Split ancestry rows by mode and attach the context-aware risk score.

    `rows` must already carry `blocked` and `contribution`.
    """
    kept = [r for r in rows if not r["blocked"]]
    score = round(sum(float(r["contribution"]) for r in kept), 4)
    paths = rows if mode == "graph" else kept
    removed = [] if mode == "graph" else [r for r in rows if r["blocked"]]
    return {
        "doi": doi,
        "mode": mode,
        "paths": [_path(r) for r in paths],
        "removed": [_path(r) for r in removed],
        "risk": {"ancestors": len(kept), "score": score},
    }


def _path(r):
    return {
        "hop": r["hop"],
        "retracted": {
            "doi": r["retracted_doi"],
            "title": r["retracted_title"],
            "severity": r["severity"],
            "reason": r["reason"],
            "retracted_on": r["retracted_on"],
        },
        "via": {"doi": r["via_doi"], "title": r["via_title"]} if r["via_doi"] else None,
        "via_intent": r["via_intent"],
        "classified_intent": r["classified_intent"],
        "blocked": bool(r["blocked"]),
        "contribution": round(float(r["contribution"]), 4),
    }


class PostgresSource:
    name = "postgres"

    def __init__(self):
        from psycopg2.pool import ThreadedConnectionPool

        self._pool = ThreadedConnectionPool(
            1,
            8,
            dbname=os.getenv("PGDATABASE", "retractgraph"),
            user=os.getenv("PGUSER", "meet"),
            password=os.getenv("PGPASSWORD") or None,
            host=os.getenv("PGHOST", "localhost"),
            port=int(os.getenv("PGPORT", "5432")),
        )

    def _query(self, sql, params):
        from psycopg2.extras import RealDictCursor

        conn = self._pool.getconn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, params)
                return [dict(r) for r in cur.fetchall()]
        finally:
            conn.rollback()
            self._pool.putconn(conn)

    def sample_dois(self):
        return []

    def paper(self, doi):
        rows = self._query(PAPER_SQL, (doi,))
        if not rows:
            return None
        r = rows[0]
        return {
            "doi": r["doi"],
            "title": r["title"] or None,
            "is_retracted": r["is_retracted"],
            "severity": r["retraction_severity"],
            "reason": r["retraction_reason"],
            "retracted_on": r["retraction_date"],
            "journal": r["journal"],
            "has_references": r["has_references"],
        }

    def ancestry(self, doi, mode):
        rows = self._query(ANCESTRY_SQL, (doi,))
        for r in rows:
            if isinstance(r["contribution"], Decimal):
                r["contribution"] = float(r["contribution"])
        return build_ancestry(doi, mode, rows)

    def contexts(self, source, cited):
        edge = self._query(EDGE_SQL, (source, cited))
        sentences = self._query(CONTEXTS_SQL, (source, cited, MAX_SENTENCES))
        return {
            "source": source,
            "cited": cited,
            "edge_found": bool(edge),
            "intent": edge[0]["classified_intent"] if edge else None,
            "raw_intent": edge[0]["raw_intent"] if edge else None,
            "sentences": [s["context_sentence"] for s in sentences],
        }


class SampleSource:
    """Small hand-checked dataset for building screens without the database."""

    name = "sample"

    def __init__(self, path=None):
        path = Path(path or Path(__file__).with_name("sample_data.json"))
        data = json.loads(path.read_text(encoding="utf-8"))
        self._note = data.get("note")
        self._papers = {p["doi"]: p for p in data["papers"]}
        self._ancestry = data["ancestry"]
        self._edges = {(e["source"], e["cited"]): e for e in data["edges"]}
        self._queryable = data["queryable"]

    @property
    def note(self):
        return self._note

    def sample_dois(self):
        return list(self._queryable)

    def paper(self, doi):
        p = self._papers.get(doi)
        if p is None or doi not in self._queryable:
            return None
        return {
            "doi": p["doi"],
            "title": p.get("title"),
            "is_retracted": p.get("is_retracted"),
            "severity": p.get("severity"),
            "reason": p.get("reason"),
            "retracted_on": p.get("retracted_on"),
            "journal": p.get("journal"),
            "has_references": p.get("has_references"),
        }

    def ancestry(self, doi, mode):
        rows = []
        for a in self._ancestry:
            if a["source_doi"] != doi:
                continue
            retracted = self._papers.get(a["retracted_doi"], {})
            via = self._papers.get(a["via_doi"], {}) if a.get("via_doi") else {}
            rows.append({
                "hop": a["hop"],
                "retracted_doi": a["retracted_doi"],
                "retracted_title": retracted.get("title"),
                "severity": retracted.get("severity"),
                "reason": retracted.get("reason"),
                "retracted_on": retracted.get("retracted_on"),
                "via_doi": a.get("via_doi"),
                "via_title": via.get("title"),
                "via_intent": a.get("via_intent"),
                "classified_intent": a.get("classified_intent"),
                "blocked": "Critique" in (a.get("via_intent"), a.get("classified_intent")),
                "contribution": _contribution(
                    retracted.get("severity"), a["hop"], a.get("classified_intent")
                ),
            })
        return build_ancestry(doi, mode, rows)

    def contexts(self, source, cited):
        e = self._edges.get((source, cited))
        return {
            "source": source,
            "cited": cited,
            "edge_found": e is not None,
            "intent": e.get("intent") if e else None,
            "raw_intent": e.get("raw_intent") if e else None,
            "sentences": list(e.get("sentences", [])) if e else [],
        }


def load_source():
    kind = os.getenv("RETRACTGRAPH_SOURCE", "sample").lower()
    if kind == "postgres":
        return PostgresSource()
    if kind == "sample":
        return SampleSource(os.getenv("RETRACTGRAPH_SAMPLE"))
    raise ValueError(f"RETRACTGRAPH_SOURCE must be 'sample' or 'postgres', got {kind!r}")
