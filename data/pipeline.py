"""Rank BLS papers by incoming citation count, then follow REFERENCES for k hops.

Unknown counts are -1, real zero remains 0. MISS is retried on the next run;
MISS-404 means this identifier was not found by Semantic Scholar and is permanent.
SQLite stores sortable counts in citation_counts and reference payloads in cache.
Reference caches contain useful data or confirmed zero references / HTTP 404.
Empty failures and unfinished fetches are not stored. Useful old failure
payloads are accepted as OK by user policy. References have no user cap.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests
from dotenv import load_dotenv

load_dotenv()
S2_BASE = "https://api.semanticscholar.org/graph/v1/paper"
S2_REF_FIELDS = "contexts,intents,isInfluential,title,externalIds"
EDGE_COLUMNS = ["source_doi", "source_id", "source_paper_id", "cited_paper_id",
                "cited_doi", "cited_title", "is_influential", "intents", "contexts"]
CONTEXT_COLUMNS = ["hop", "source_doi", "source_paper_id", "cited_doi",
                   "cited_title", "is_influential", "context_sentence"]
SCRIPT_DIR = Path(__file__).resolve().parent
_LOG_LOCK = threading.Lock()


def _status_log(paper, stage, message):
    """Print complete lines immediately, without interleaving worker output."""
    with _LOG_LOCK:
        print(f"[{time.strftime('%H:%M:%S')}] [{paper}] [{stage}] {message}",
              file=sys.stderr, flush=True)


def now():
    return datetime.now(timezone.utc).isoformat()


def clean_doi(raw):
    if raw is None or pd.isna(raw):
        return None
    doi = str(raw).strip()
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|(?:dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.I)
    return doi.lower().strip() if doi and doi.lower() != "nan" else None


class Cache:
    """One connection per thread; committed writes serialized across workers."""
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.local = threading.local()
        self.write_lock = threading.Lock()
        con = self._conn()
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        con.execute("""CREATE TABLE IF NOT EXISTS citation_counts (
            doi TEXT PRIMARY KEY,
            citation_count INTEGER NOT NULL CHECK(citation_count >= -1),
            status TEXT NOT NULL CHECK(status IN ('OK','MISS','MISS-404','NO-CITATION-COUNT')),
            updated_at TEXT NOT NULL,
            CHECK((status = 'OK' AND citation_count >= 0) OR
                  (status != 'OK' AND citation_count = -1)))""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_citation_count ON citation_counts(citation_count DESC, doi)")
        con.commit()
        self._migrate_legacy_counts()

    def _conn(self):
        if not hasattr(self.local, "con"):
            self.local.con = sqlite3.connect(str(self.path), timeout=30)
            # FULL protects committed WAL transactions against power loss too.
            self.local.con.execute("PRAGMA synchronous=FULL")
        return self.local.con

    def get(self, key):
        row = self._conn().execute("SELECT value FROM cache WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def set(self, key, value):
        with self.write_lock, self._conn() as con:
            con.execute("INSERT OR REPLACE INTO cache VALUES (?,?)", (key, json.dumps(value)))

    def delete(self, key):
        with self.write_lock, self._conn() as con:
            con.execute("DELETE FROM cache WHERE key=?", (key,))

    def get_count(self, doi):
        return self._conn().execute(
            "SELECT citation_count,status FROM citation_counts WHERE doi=?", (doi,)).fetchone()

    def set_count(self, doi, count, status):
        with self.write_lock, self._conn() as con:
            con.execute("INSERT OR REPLACE INTO citation_counts VALUES (?,?,?,?)", (doi, count, status, now()))

    def _migrate_legacy_counts(self):
        # Old MISS-404 mixed HTTP 404 with missing counts. Its meaning cannot be
        # recovered, so migrate it as MISS once; new genuine 404s stay permanent.
        with self.write_lock, self._conn() as con:
            for key, payload in con.execute("SELECT key,value FROM cache WHERE key LIKE 's2citcount::%'").fetchall():
                value = json.loads(payload)
                valid = type(value) is int and value >= 0
                con.execute("INSERT OR IGNORE INTO citation_counts VALUES (?,?,?,?)",
                            (key.split("::", 1)[1], value if valid else -1, "OK" if valid else "MISS", now()))

    def save(self):
        with self.write_lock:
            self._conn().execute("PRAGMA wal_checkpoint(PASSIVE)")


class AuthError(RuntimeError):
    pass


class S2Client:
    """A shared rate limiter applies to all worker threads and retry attempts."""
    def __init__(self, rps=1.0, retries=3, timeout=20):
        self.headers = {"x-api-key": os.getenv("SEMANTICS_API")} if os.getenv("SEMANTICS_API") else {}
        # print(os.getenv("SEMANTICS_API"))
        if not 0 < rps <= 1:
            raise ValueError("Shared request rate must be greater than 0 and at most 1 RPS")
        self.interval = 1.0 / rps
        self.retries, self.timeout = retries, timeout
        self.lock = threading.Lock()
        self.rate_condition = threading.Condition(self.lock)
        self.next_request = 0.0
        self.cancelled = threading.Event()
        self.checked = False
        self.check_lock = threading.Lock()

    def _wait(self, paper):
        # Condition.wait releases the lock while blocked, allowing a worker
        # receiving 429 to immediately postpone all queued requests.
        logged = False
        with self.rate_condition:
            while True:
                if self.cancelled.is_set():
                    raise AuthError("Requests stopped after an authentication failure.")
                delay = self.next_request - time.monotonic()
                if delay <= 0:
                    self.next_request = time.monotonic() + self.interval
                    return
                if not logged:
                    _status_log(paper, "RATE_WAIT", f"Waiting for shared rate limit/cooldown ({delay:.2f}s remaining)")
                    logged = True
                self.rate_condition.wait(timeout=min(delay, 1.0))

    def _request(self, paper, suffix="", params=None):
        # Accept raw DOI input as well as explicit DOI: and S2 identifiers.
        if isinstance(paper, str) and re.match(r"^10\.\d{4,9}/", paper, re.I):
            paper = f"DOI:{clean_doi(paper)}"
        url = f"{S2_BASE}/{quote(paper, safe=':')}{suffix}"
        for attempt in range(self.retries):
            self._wait(paper)
            _status_log(paper, "HTTP", f"Attempt {attempt + 1}/{self.retries}, endpoint={suffix or '/paper'}")
            try:
                response = requests.get(url, params=params, headers=self.headers, timeout=self.timeout)
                _status_log(paper, "HTTP_RESULT", f"HTTP {response.status_code}")
                if response.status_code in (401, 403):
                    self.cancelled.set()
                    raise AuthError(f"Semantic Scholar returned {response.status_code}; check SEMANTICS_API.")
                if response.status_code == 404:
                    return "MISS-404", None
                if response.status_code == 200:
                    data = response.json()
                    valid = isinstance(data, dict)
                    if suffix == "/references":
                        valid = valid and isinstance(data.get("data"), list)
                    if valid and "error" not in data:
                        return "OK", data
                    # Log response structure and API messages, never headers,
                    # API keys or the complete reference payload.
                    if isinstance(data, dict):
                        details = {
                            "keys": list(data)[:20],
                            "data_type": type(data.get("data")).__name__,
                            "error": str(data.get("error", ""))[:300],
                            "message": str(data.get("message", ""))[:300],
                        }
                    else:
                        details = {"json_type": type(data).__name__}
                    _status_log(paper, "BAD_RESPONSE", json.dumps(details, ensure_ascii=False))
                if response.status_code != 429 and 400 <= response.status_code < 500:
                    print(f"HTTP {response.status_code} for {paper}; retryable failure.", file=sys.stderr)
                    return "MISS", None
                delay = 2 ** (attempt + 1)
                if response.status_code == 429:
                    try:
                        delay = max(delay, float(response.headers.get("Retry-After", 0)))
                    except ValueError:
                        pass
                    with self.rate_condition:
                        self.next_request = max(self.next_request, time.monotonic() + delay)
                        self.rate_condition.notify_all()
                    _status_log(paper, "GLOBAL_COOLDOWN", f"HTTP 429: all workers paused for at least {delay:.1f}s")
            except (requests.RequestException, ValueError) as exc:
                _status_log(paper, "HTTP_ERROR", f"{type(exc).__name__}: {exc}")
                delay = 2 ** (attempt + 1)
            if attempt + 1 < self.retries:
                _status_log(paper, "RETRY_WAIT", f"Waiting {delay:.1f}s before retry")
                if self.cancelled.wait(delay):
                    raise AuthError("Requests stopped after an authentication failure.")
        _status_log(paper, "RETRIES_EXHAUSTED", f"All {self.retries} attempts failed")
        return "MISS", None

    def get(self, paper, suffix="", params=None):
        # Fully cached runs work offline. Check connectivity only before the
        # first actual fetch, and fail before caching thousands of failures.
        with self.check_lock:
            if not self.checked:
                status, _ = self._request("DOI:10.1038/nature12373", params={"fields": "title"})
                if status != "OK":
                    raise RuntimeError("Semantic Scholar connectivity check failed; rerun later.")
                self.checked = True
        return self._request(paper, suffix, params)


def s2_get_citation_count(doi, cache, client):
    cached = cache.get_count(doi)
    if cached and cached[1] in ("OK", "MISS-404"):
        return cached
    # Missing count values are also retryable on future runs.
    status, data = client.get(f"DOI:{doi}", params={"fields": "citationCount"})
    count = data.get("citationCount") if status == "OK" else None
    if status == "OK" and (type(count) is not int or count < 0):
        status, count = "NO-CITATION-COUNT", -1
    elif status != "OK":
        count = -1
    cache.set_count(doi, count, status)
    return count, status


@dataclass
class ReferenceResult:
    status: str
    references: list[dict] = field(default_factory=list)
    complete: bool = False


def _usable_refs(items):
    """Accept references without DOI or contexts, but reject malformed lists."""
    if not isinstance(items, list) or any(not isinstance(ref, dict) for ref in items):
        return None
    return [ref for ref in items if any(ref.get(k) for k in
            ("cited_paper_id", "cited_doi", "cited_title", "contexts"))]


def s2_get_references(paper, cache, client, page_size=1000):
    """Fetch M references per call; cache only successful lists or HTTP 404.

    A short page ends the fetch. A full page requests the next batch.
    Failed requests never cache partial data. Retries, timeouts and the shared
    request limiter are handled by client.get().
    """
    if type(page_size) is not int or not 1 <= page_size <= 1000:
        raise ValueError("page_size must be an integer between 1 and 1000")
    if isinstance(paper, str) and re.match(r"^10\.\d{4,9}/", paper, re.I):
        paper = f"DOI:{clean_doi(paper)}"
    started = time.monotonic()

    def log(stage, message):
        _status_log(paper, stage, f"{message}; elapsed={time.monotonic() - started:.2f}s")

    key = f"s2ref:v2::{paper}"
    legacy_key = f"s2ref::{paper[4:]}" if paper.startswith("DOI:") else None
    not_found = False
    log("START", "Checking cache")
    for candidate_key in (key, legacy_key):
        if candidate_key is None:
            continue
        value = cache.get(candidate_key)
        if value == "MISS-404" or (isinstance(value, dict) and value.get("status") == "MISS-404"):
            not_found = True
            continue
        if isinstance(value, list):
            refs = _usable_refs(value)
            reusable = refs is not None
        elif isinstance(value, dict):
            # Read old field names only to repair existing databases. New
            # records always use references, never the former partial format.
            lists = [_usable_refs(value[k]) for k in ("references", "partial_references") if k in value]
            lists = [items for items in lists if items is not None]
            refs = max(lists, key=len) if lists else None
            reusable = refs is not None and (value.get("status") == "OK" or bool(refs))
        else:
            refs, reusable = None, False
        if reusable:
            modern_ok = (candidate_key == key and isinstance(value, dict)
                         and value.get("status") == "OK" and "references" in value
                         and "partial_references" not in value)
            if not modern_ok:
                # User policy accepts useful old cache lists without refetching.
                cache.set(key, {"status": "OK", "references": refs,
                                "complete": True, "updated_at": now()})
                log("CACHE_REPAIRED", f"Saved useful old cache as OK, refs={len(refs)}")
            else:
                log("CACHE_HIT", f"refs={len(refs)}; no API request")
            return ReferenceResult("OK", refs, True)
        if value == "MISS" or (isinstance(value, dict) and value.get("status") in ("MISS", "PARTIAL")):
            # Remove empty failure markers from previous versions.
            if refs == [] or value == "MISS":
                cache.delete(candidate_key)
                log("CACHE_CLEANED", "Removed empty failure record")
    if not_found:
        log("CACHE_404", "Confirmed cached 404; skipped")
        return ReferenceResult("MISS-404")

    out, offset, page_number = [], 0, 0

    def failed(reason):
        log("MISS", f"{reason}; discarded {len(out)} in-memory refs; no cache write")
        return ReferenceResult("MISS")

    while True:
        page_number += 1
        log("FETCH", f"page={page_number}, offset={offset}, M={page_size}")
        request_started = time.monotonic()
        try:
            status, data = client.get(paper, "/references",
                                      {"fields": S2_REF_FIELDS, "offset": offset, "limit": page_size})
        except Exception as exc:
            log("ABORT", f"{type(exc).__name__}: {exc}; no cache write")
            raise
        log("RESPONSE", f"status={status}, request_time={time.monotonic() - request_started:.2f}s")
        if status == "MISS-404" and offset == 0:
            cache.set(key, {"status": "MISS-404", "updated_at": now()})
            log("NOT_FOUND", "Saved HTTP 404")
            return ReferenceResult("MISS-404")
        if status != "OK":
            # A later-page 404 cannot prove that an already found paper is absent.
            return failed(f"page={page_number}, status={status}")
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            return failed("Invalid response data")
        batch = data["data"]
        page = []
        for item in batch:
            if not isinstance(item, dict):
                return failed("Invalid reference item")
            cited = item.get("citedPaper") or {}
            if not isinstance(cited, dict):
                return failed("Invalid citedPaper")
            ext = cited.get("externalIds") or {}
            contexts, intents = item.get("contexts") or [], item.get("intents") or []
            if (not isinstance(ext, dict) or not isinstance(contexts, list)
                    or not isinstance(intents, list)
                    or any(not isinstance(x, str) for x in contexts + intents)):
                return failed("Invalid reference fields")
            page.append({"cited_paper_id": cited.get("paperId"),
                         "cited_doi": clean_doi(ext.get("DOI")), "cited_title": cited.get("title"),
                         "contexts": contexts, "intents": intents,
                         "is_influential": item.get("isInfluential")})
        out.extend(_usable_refs(page))
        log("PAGE", f"received={len(batch)}, total_useful={len(out)}")
        if len(batch) < page_size:
            cache.set(key, {"status": "OK", "references": out,
                            "complete": True, "updated_at": now()})
            log("DONE", f"Saved OK, refs={len(out)}, pages={page_number}")
            return ReferenceResult("OK", out, True)
        nxt = data.get("next")
        if nxt is not None and (type(nxt) is not int or nxt <= offset):
            return failed(f"Invalid pagination cursor: {nxt}")
        offset = nxt if nxt is not None else offset + len(batch)


def parallel_map(fn, items, threads, stage):
    """executor.map preserves input order for reproducible files and ties."""
    with ThreadPoolExecutor(max_workers=threads) as executor:
        for i, result in enumerate(executor.map(fn, items), 1):
            if i % 10 == 0 or i == len(items):
                print(f"[{stage}] {i}/{len(items)}", file=sys.stderr, flush=True)
            yield result


def load_bls_papers(csv_path):
    df = pd.read_csv(csv_path)
    subject = "Subject2" if "Subject2" in df.columns else "Subject"
    if subject not in df or "OriginalPaperDOI" not in df:
        raise ValueError("Input requires Subject/Subject2 and OriginalPaperDOI columns.")
    df = df[df[subject].fillna("").astype(str).str.contains(r"\(BLS\)")].copy()
    df["clean_doi"] = df["OriginalPaperDOI"].apply(clean_doi)
    # Top N refers to unique papers, not repeated Retraction Watch records.
    return df.dropna(subset=["clean_doi"]).drop_duplicates("clean_doi").reset_index(drop=True)


def select_top_n_by_citations(df, cache, client, top_n, threads=1):
    results = list(parallel_map(lambda doi: s2_get_citation_count(doi, cache, client),
                                df["clean_doi"].tolist(), threads, "citation-count"))
    ranked = df.copy()
    ranked["citation_count"] = [count for count, status in results]
    ranked["citation_status"] = [status for count, status in results]
    ranked = ranked.sort_values(["citation_count", "clean_doi"], ascending=[False, True], kind="stable")
    # -1 sorts below real zero. Unknown papers may fill the last slots if fewer
    # than N known papers exist; this follows the requested sentinel semantics.
    top = ranked.head(top_n).copy()
    top.insert(0, "rank", range(1, len(top) + 1))
    unresolved = int(ranked["citation_status"].isin(["MISS", "NO-CITATION-COUNT"]).sum())
    top["ranking_complete"] = unresolved == 0
    return top, ranked, unresolved


def run_citation_hops(seed_df, cache, client, max_hops=2, threads=1):
    results, statuses = {}, []
    frontier = [{"doi": row["clean_doi"], "paper_id": None, "record_id": row.get("Record ID")}
                for _, row in seed_df.iterrows()]
    visited_dois, visited_ids = set(seed_df["clean_doi"]), set()
    for hop in range(1, max_hops + 1):
        if not frontier:
            break
        print(f"Hop {hop}: expanding {len(frontier)} papers", file=sys.stderr, flush=True)
        def worker(source):
            paper = f"DOI:{source['doi']}" if source["doi"] else source["paper_id"]
            return source, s2_get_references(paper, cache, client)
        edges, next_frontier = [], []
        for source, result in parallel_map(worker, frontier, threads, f"k={hop}"):
            statuses.append({"hop": hop, "source_doi": source["doi"], "source_paper_id": source["paper_id"],
                             "status": result.status, "complete": result.complete, "reference_count": len(result.references)})
            # Expand only successful reference results.
            if result.status != "OK":
                continue
            for ref in result.references:
                doi, pid = ref.get("cited_doi"), ref.get("cited_paper_id")
                edges.append({"source_doi": source["doi"], "source_id": source["record_id"],
                              "source_paper_id": source["paper_id"], **ref,
                              "contexts": " ||| ".join(ref.get("contexts") or []), "intents": ";".join(ref.get("intents") or [])})
                seen = (doi and doi in visited_dois) or (pid and pid in visited_ids)
                if doi:
                    visited_dois.add(doi)
                if pid:
                    visited_ids.add(pid)
                if not seen and (doi or pid):
                    next_frontier.append({"doi": doi, "paper_id": pid, "record_id": None})
        results[hop] = pd.DataFrame(edges, columns=EDGE_COLUMNS)
        frontier = next_frontier
    return results, pd.DataFrame(statuses, columns=["hop", "source_doi", "source_paper_id", "status", "complete", "reference_count"])


def write_context_sentences(results, path):
    rows = []
    for hop, df in results.items():
        for _, edge in df.iterrows():
            for sentence in edge["contexts"].split(" ||| "):
                if sentence.strip():
                    rows.append({"hop": hop, **{key: edge[key] for key in CONTEXT_COLUMNS if key not in ("hop", "context_sentence")},
                                 "context_sentence": sentence.strip()})
    pd.DataFrame(rows, columns=CONTEXT_COLUMNS).to_csv(path, index=False)


def positive_int(value):
    n = int(value)
    if n <= 0:
        raise argparse.ArgumentTypeError("Must be a positive integer.")
    return n


def positive_float(value):
    n = float(value)
    if not 0 < n < float("inf"):
        raise argparse.ArgumentTypeError("Must be a finite positive number.")
    return n


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", default="retraction_watch.csv")
    parser.add_argument("--top-n", type=positive_int, default=1000)
    parser.add_argument("--hops", type=positive_int, default=2)
    parser.add_argument("--threads", type=positive_int, default=4)
    parser.add_argument("--limit", type=positive_int, help="Test using only the first N unique BLS candidates.")
    parser.add_argument("--rps", type=positive_float, default=1.0, help="Shared request rate across all threads; at most 1 RPS.")
    parser.add_argument("--output-dir", type=Path, default=SCRIPT_DIR / "output")
    parser.add_argument("--cache", type=Path, help="Reuse an existing cache.sqlite3.")
    parser.add_argument("--require-complete-ranking", action="store_true", help="Stop before hops if any citation count remains unknown.")
    args = parser.parse_args(argv)
    if args.rps > 1:
        parser.error("--rps cannot exceed 1 request per second")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    cache = Cache(args.cache or args.output_dir / "cache.sqlite3")
    # Unique run directories prevent old CSVs from being mistaken for new output.
    import tempfile
    run_dir = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%S_"), dir=args.output_dir))
    print(f"Output: {run_dir}\nCache: {cache.path}", file=sys.stderr)
    client = S2Client(args.rps, retries=3, timeout=20)
    def stop(signum, frame):
        client.cancelled.set()
        raise KeyboardInterrupt
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    summary = {"started_at": now(), "run_status": "RUNNING", "top_n": args.top_n,
               "hops_requested": args.hops, "ranking_complete": False}
    try:
        candidates = load_bls_papers(args.csv)
        if args.limit:
            candidates = candidates.head(args.limit)
        top, ranked, unresolved = select_top_n_by_citations(candidates, cache, client, args.top_n, args.threads)
        top.to_csv(run_dir / "top_n_papers.csv", index=False)
        ranked.to_csv(run_dir / "candidate_citation_counts.csv", index=False)
        summary.update(candidates=len(candidates), selected=len(top), unresolved_counts=unresolved, ranking_complete=unresolved == 0)
        if unresolved:
            print(f"WARNING: {unresolved} counts remain unknown (-1); Top N is provisional.", file=sys.stderr)
        if unresolved and args.require_complete_ranking:
            summary["run_status"] = "INCOMPLETE_RANKING"
            return 2
        results, statuses = run_citation_hops(top, cache, client, args.hops, args.threads)
        for hop, edges in results.items():
            edges.to_csv(run_dir / f"k{hop}_edges.csv", index=False)
        statuses.to_csv(run_dir / "reference_fetch_status.csv", index=False)
        write_context_sentences(results, run_dir / "contexts_sentences.csv")
        misses = int((statuses["status"] == "MISS").sum())
        unverified = int(((statuses["status"] == "OK") & ~statuses["complete"].astype(bool)).sum())
        summary.update(reference_misses=misses, unverified_reference_lists=unverified,
                       hops_completed=len(results), graph_complete=misses == 0 and unverified == 0,
                       run_status="COMPLETE" if not (unresolved or misses or unverified) else "PARTIAL")
        print(f"Finished: {summary['run_status']} -> {run_dir}", file=sys.stderr)
        return 0
    except KeyboardInterrupt:
        summary["run_status"] = "INTERRUPTED"
        return 130
    except Exception as exc:
        summary.update(run_status="FAILED", error=str(exc))
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        summary["finished_at"] = now()
        (run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        cache.save()


if __name__ == "__main__":
    sys.exit(main())
