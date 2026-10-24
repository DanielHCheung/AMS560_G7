#!/usr/bin/env python3
"""Generate the 600-item ancestry-relevant annotation set with cited titles.

Sampling methodology
--------------------
The annotation population is restricted to citation contexts that occur on
retracted-ancestry paths. These are the citation relationships whose semantic
classification can affect the project's context-aware ancestry mode.

The ancestry input contains multiple context rows for some citation edges.
Therefore, sampling is performed at the ``citation_id`` level rather than the
raw-row level. This prevents citation edges with many extracted context
sentences from being overrepresented in the human gold set.

The final sample contains 600 unique citation IDs:

1. Representative subset (450)
   - Sampled from the ancestry-relevant citation-edge population.
   - Stratified approximately according to the observed ``edge_role``
     distribution.
   - Intended to provide the main evaluation set for naturally occurring
     ancestry-relevant citation contexts.

2. Targeted subset (150)
   - Sampled from remaining citation IDs whose available contexts contain
     lexical cues associated with difficult or potentially rare relations,
     such as contrast, disagreement, limitations, failed replication, or
     negative results.
   - Stratified across edge roles so that the targeted set is not dominated by
     the most common role.
   - Targeting is only a sampling strategy. It does not determine the gold
     label, and annotators remain free to assign Reliance, Mention, Critique,
     or Unclear / Insufficient Context.

For every selected citation ID, exactly one context sentence is included in the
600-item human annotation worksheet. Representative items use a randomly
selected available context. Targeted items use a randomly selected context that
contains one of the targeting cues.

A fixed random seed (560) is used so the sample can be reproduced exactly from
the same input files.

Annotator blinding
------------------
The human annotation CSV intentionally excludes:
- ``edge_role``;
- retraction severity;
- representative/targeted sampling stratum;
- targeting-cue indicators.

Those fields are written only to a separate manifest for later analysis.
Annotators are shown the citation context and cited-paper title, along with
identifier fields, and assign labels independently.

The ``cited_title`` field is joined from ``contexts_sentences.csv`` using
``citation_id`` after the 600 citation IDs have been selected.

Important interpretation
------------------------
The combined 600-item set is not intended to estimate the natural class
prevalence of Reliance, Mention, Critique, and Unclear because 150 items are
deliberately targeted toward difficult cases. Performance on the representative
subset should be reported separately from performance on the targeted subset.

Manual labels in this dataset are context-level labels. If a citation edge has
multiple contexts in the full ancestry dataset, combining those context-level
predictions into one edge-level semantic state is a separate downstream
aggregation step and is not performed by this sampling script.
"""

from pathlib import Path
import argparse
import csv
import random
import re
from collections import defaultdict

SEED = 560

TARGET_PATTERNS = [
    r"\bin contrast\b", r"\bcontrary to\b", r"\bhowever\b",
    r"\bfailed to\b", r"\bdid not\b", r"\bnot consistent\b",
    r"\binconsistent with\b", r"\bcontradict", r"\bdisagree",
    r"\blimit(?:ed|ation|ations)?\b", r"\bweakness", r"\bshortcoming",
    r"\boverestimat", r"\bunderestimat", r"\bcannot confirm\b",
    r"\bcould not confirm\b", r"\bno significant\b", r"\bno association\b",
    r"\bno effect\b", r"\bwas not observed\b", r"\bnot observed\b",
    r"\bfailed\b", r"\bquestion(?:ed|s|ing)?\b",
]
TARGET_RE = re.compile("|".join(TARGET_PATTERNS), re.I)

REP_QUOTAS = {
    "direct_retracted": 110,
    "hop2_mid_to_retracted": 72,
    "hop2_source_to_mid": 268,
}
TARGET_QUOTAS = {
    "direct_retracted": 50,
    "hop2_mid_to_retracted": 40,
    "hop2_source_to_mid": 60,
}

def load_titles(contexts_path: Path, wanted_ids: set[str]) -> dict[str, str]:
    """Scan contexts_sentences.csv once and collect cited_title for selected IDs."""
    titles = {}
    with contexts_path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        required = {"citation_id", "cited_title"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"contexts file is missing columns: {sorted(missing)}")

        for row in reader:
            cid = (row.get("citation_id") or "").strip()
            if cid in wanted_ids and cid not in titles:
                titles[cid] = (row.get("cited_title") or "").strip()
                if len(titles) == len(wanted_ids):
                    break

    missing_ids = wanted_ids - set(titles)
    if missing_ids:
        raise ValueError(
            f"Could not find titles for {len(missing_ids)} selected citation IDs."
        )
    return titles

def main():
    here = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        type=Path,
        default=here / "ancestry_edges_to_annotate.csv",
        help="Ancestry-relevant context rows.",
    )
    parser.add_argument(
        "--contexts",
        type=Path,
        default=here / "data" / "contexts_sentences.csv",
        help="Original context export containing cited_title.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=here / "ancestry_annotation_set_600.csv",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=here / "ancestry_annotation_set_600_manifest.csv",
    )
    args = parser.parse_args()

    with args.input.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    by_cid = defaultdict(list)
    for row in rows:
        cid = (row.get("citation_id") or "").strip()
        if cid:
            by_cid[cid].append(row)

    def edge_role(cid):
        return by_cid[cid][0]["edge_role"]

    def cue_rows(cid):
        return [
            row for row in by_cid[cid]
            if TARGET_RE.search(row.get("context_sentence") or "")
        ]

    rng = random.Random(SEED)

    # Targeted subset:
    # Select unique citation edges with at least one difficult/critique-like
    # context cue. The cue only controls sampling; it is never treated as a label.
    targeted = []
    for role, quota in TARGET_QUOTAS.items():
        pool = [
            cid for cid in by_cid
            if edge_role(cid) == role and cue_rows(cid)
        ]
        if len(pool) < quota:
            raise ValueError(
                f"Not enough targeted candidates for {role}: "
                f"{len(pool)} < {quota}"
            )
        targeted.extend(rng.sample(sorted(pool), quota))

    targeted_set = set(targeted)

    # Representative subset:
    # Sample unique citation edges from the remaining ancestry population using
    # edge-role quotas that approximately preserve the population composition.
    representative = []
    for role, quota in REP_QUOTAS.items():
        pool = [
            cid for cid in by_cid
            if edge_role(cid) == role and cid not in targeted_set
        ]
        if len(pool) < quota:
            raise ValueError(
                f"Not enough representative candidates for {role}: "
                f"{len(pool)} < {quota}"
            )
        representative.extend(rng.sample(sorted(pool), quota))

    # Convert selected citation IDs into one annotation item per edge.
    # This avoids overweighting citation IDs that have many extracted contexts.
    records = []
    for cid in representative:
        records.append(("representative", cid, rng.choice(by_cid[cid])))
    for cid in targeted:
        records.append(("targeted", cid, rng.choice(cue_rows(cid))))

    # Mix representative and targeted items so worksheet row order does not
    # reveal which sampling stratum an item came from.
    rng.shuffle(records)

    wanted_ids = {cid for _, cid, _ in records}
    titles = load_titles(args.contexts, wanted_ids)

    annotation_rows = []
    manifest_rows = []

    for i, (stratum, cid, row) in enumerate(records, start=1):
        aid = f"ANN-{i:04d}"

        annotation_rows.append({
            "annotation_id": aid,
            "citation_id": row["citation_id"],
            "source_doi": row["source_doi"],
            "cited_doi": row["cited_doi"],
            "cited_title": titles[cid],
            "context_sentence": row["context_sentence"],
            "hop": row["hop"],
            "label": "",
            "confidence": "",
            "reason": "",
            "rule_needed": "",
            "annotator": "",
        })

        manifest_rows.append({
            "annotation_id": aid,
            "citation_id": row["citation_id"],
            "sampling_stratum": stratum,
            "edge_role": row["edge_role"],
            "retraction_severity": row["retraction_severity"],
            "hop": row["hop"],
            "n_contexts_for_citation_id": len(by_cid[cid]),
            "target_cue_present": (
                "yes"
                if TARGET_RE.search(row.get("context_sentence") or "")
                else "no"
            ),
        })

    annotation_fields = [
        "annotation_id", "citation_id", "source_doi", "cited_doi",
        "cited_title", "context_sentence", "hop", "label", "confidence",
        "reason", "rule_needed", "annotator",
    ]
    manifest_fields = [
        "annotation_id", "citation_id", "sampling_stratum", "edge_role",
        "retraction_severity", "hop", "n_contexts_for_citation_id",
        "target_cue_present",
    ]

    with args.output.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=annotation_fields)
        writer.writeheader()
        writer.writerows(annotation_rows)

    with args.manifest.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=manifest_fields)
        writer.writeheader()
        writer.writerows(manifest_rows)

    print("Rows:", len(annotation_rows))
    print("Unique citation IDs:", len(wanted_ids))
    print("Titles found:", len(titles))
    print("Representative:", sum(
        r["sampling_stratum"] == "representative" for r in manifest_rows
    ))
    print("Targeted:", sum(
        r["sampling_stratum"] == "targeted" for r in manifest_rows
    ))

if __name__ == "__main__":
    main()
