"""Compare two deterministic RetractGraph ancestry materialized-view CSV exports.

Usage: python nlp/compare_ancestry_exports.py original_paths.csv expanded_paths.csv
Requires pandas. No changes to a database.
"""
import argparse
import pandas as pd

KEY = ["source_doi", "retracted_doi"]
COLUMNS = KEY + ["hop", "via_doi", "classified_intent", "via_intent"]


def load(path):
    frame = pd.read_csv(path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    missing = set(COLUMNS) - set(frame.columns)
    if missing:
        raise ValueError(f"{path}: missing required columns {sorted(missing)}")
    frame = frame[COLUMNS].copy()
    dupes = frame.duplicated(KEY).sum()
    if dupes:
        raise ValueError(f"{path}: {dupes} duplicate ancestry pairs")
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original_csv")
    parser.add_argument("expanded_csv")
    args = parser.parse_args()
    original = load(args.original_csv)
    expanded = load(args.expanded_csv)
    merged = original.merge(expanded, on=KEY, how="outer", suffixes=("_original", "_expanded"), indicator=True, validate="one_to_one")
    if not merged["_merge"].eq("both").all():
        raise ValueError(f"Ancestry pair mismatch: {merged['_merge'].value_counts().to_dict()}")
    for field in ("hop", "via_doi"):
        diff = int(merged[f"{field}_original"].ne(merged[f"{field}_expanded"]).sum())
        print(f"{field} differences: {diff}")
        if diff:
            raise ValueError(f"Found {diff} {field} mismatches; compare on a consistent view definition first")
    for side in ("original", "expanded"):
        merged[f"blocked_{side}"] = merged[f"classified_intent_{side}"].eq("Critique") | merged[f"via_intent_{side}"].eq("Critique")
        blocked = merged[f"blocked_{side}"]
        by_source = merged.groupby("source_doi")[f"blocked_{side}"].agg(["sum", "count"])
        print(f"{side}: entries={len(merged)}, blocked={int(blocked.sum())}, affected_papers={merged.loc[blocked, 'source_doi'].nunique()}, fully_cleared_papers={int((by_source['sum'] == by_source['count']).sum())}")
    newly_removed = ~merged.blocked_original & merged.blocked_expanded
    restored = merged.blocked_original & ~merged.blocked_expanded
    print(f"Newly removed: {int(newly_removed.sum())}; restored: {int(restored.sum())}; blocked by both: {int((merged.blocked_original & merged.blocked_expanded).sum())}; retained by both: {int((~merged.blocked_original & ~merged.blocked_expanded).sum())}")
    print("Changed ancestry pairs:")
    print(merged.loc[newly_removed | restored, KEY + ["hop_original", "via_doi_original", "classified_intent_original", "via_intent_original", "classified_intent_expanded", "via_intent_expanded", "blocked_original", "blocked_expanded"]].sort_values(KEY).to_string(index=False))


if __name__ == "__main__":
    main()
