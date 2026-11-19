import argparse
import os
import time
from pathlib import Path
from typing import Literal, Optional

import pandas as pd
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parent.parent
ANNOTATION_DIR = REPO_ROOT / "annotation"
GUIDE_FILE = ANNOTATION_DIR / "annotation_guide_v2.md"
MR_FILE = ANNOTATION_DIR / "annotation_set_600_MR.csv"
MT_FILE = ANNOTATION_DIR / "annotation_set_600_MT.csv"
OUTPUT_FILE = ANNOTATION_DIR / "gemini_v2_annotations_600.csv"

DEFAULT_MODEL = "gemini-3.6-flash"
PROMPT_VERSION = "ams560-citation-v2-functional-dependency"

DIRECT_RELIANCE_FUNCTIONS = {
    "method_adoption",
    "definition_or_criterion_adoption",
    "specific_result_dependency",
    "substantive_comparison",
    "hypothesis_or_design_basis",
}
BACKGROUND_FUNCTIONS = {"background_fact", "literature_positioning"}


class FunctionAssessment(BaseModel):
    interpretable: bool
    primary_function: Literal[
        "method_adoption",
        "definition_or_criterion_adoption",
        "specific_result_dependency",
        "substantive_comparison",
        "hypothesis_or_design_basis",
        "background_fact",
        "literature_positioning",
        "critique_or_limitation",
        "insufficient_context",
    ]
    challenge_directed_at_cited_work: bool
    direct_dependency: Literal["yes", "no", "ambiguous"]
    source_specific: Literal["yes", "no", "ambiguous"]
    confidence: Literal["High", "Medium", "Low"]
    reason: str = Field(description="One concise sentence explaining the citation function.")


class DependencyCheck(BaseModel):
    verdict: Literal["direct_dependency", "background_context_only", "ambiguous"]
    confidence: Literal["High", "Medium", "Low"]
    reason: str = Field(
        description=(
            "One concise sentence explaining whether this specific cited contribution "
            "is directly used or merely supplies replaceable background/context."
        )
    )


def parse_args():
    parser = argparse.ArgumentParser(
        description="AMS 560 v2 citation-context adjudication with Gemini."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--limit",
        type=int,
        default=3,
        help="Annotate first N rows (default: 3). Use --all for all 600.",
    )
    group.add_argument("--all", action="store_true", help="Annotate all 600 rows.")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    return parser.parse_args()


def clean_text(value) -> str:
    return "" if pd.isna(value) else str(value)


def normalized_source(df: pd.DataFrame) -> pd.DataFrame:
    cols = [
        "annotation_id",
        "citation_id",
        "source_doi",
        "cited_doi",
        "cited_title",
        "context_sentence",
        "hop",
    ]
    out = df[cols].copy()
    for col in cols:
        out[col] = out[col].fillna("").astype(str)
    return out


def make_function_prompt(row: pd.Series) -> str:
    return f"""
ANNOTATION ID:
{row['annotation_id']}

CITED TITLE:
{clean_text(row['cited_title'])}

CONTEXT SENTENCE:
{clean_text(row['context_sentence'])}

Using Citation Context Annotation Guide v2, extract the citation function and
its dependency signals. Do NOT choose the final four-way label directly.
Return only the structured function assessment required by the schema.
"""


def make_dependency_prompt(row: pd.Series) -> str:
    return f"""
ANNOTATION ID:
{row['annotation_id']}

CITED TITLE:
{clean_text(row['cited_title'])}

CONTEXT SENTENCE:
{clean_text(row['context_sentence'])}

Perform an independent skeptical dependency check under Citation Context
Annotation Guide v2.

Does the citing paper DIRECTLY depend on a specific contribution from this cited
work in its method, definition, hypothesis/design, argument, interpretation,
conclusion, or substantive comparison?

Or is the citation mainly replaceable BACKGROUND/CONTEXT: a general fact,
canonical mechanism, field-level statement, literature positioning, or other
support that could usually be replaced by another credible source without
materially changing the local method, reasoning, or interpretation?

Apply the removal/substitution test strictly. Return one verdict:
- direct_dependency
- background_context_only
- ambiguous

Do not assume factual support alone implies direct dependency.
"""


def call_structured(client, model, system_instruction, prompt, schema_model, max_attempts=5):
    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0,
                    response_mime_type="application/json",
                    response_json_schema=schema_model.model_json_schema(),
                    thinking_config=types.ThinkingConfig(thinking_level="MEDIUM"),
                ),
            )
            if not response.text:
                raise RuntimeError("Gemini returned an empty response.")
            return schema_model.model_validate_json(response.text)
        except Exception as exc:
            last_error = exc
            print(f"attempt {attempt}/{max_attempts} failed: {exc}")
            if attempt < max_attempts:
                time.sleep(2 ** (attempt - 1))
    raise RuntimeError(f"Gemini failed after {max_attempts} attempts: {last_error}")


def first_pass_prelabel(a: FunctionAssessment) -> str:
    if (not a.interpretable) or a.primary_function == "insufficient_context":
        return "Unclear / Insufficient Context"
    if a.challenge_directed_at_cited_work or a.primary_function == "critique_or_limitation":
        return "Critique"
    if a.primary_function in BACKGROUND_FUNCTIONS:
        return "Mention"
    if a.primary_function in DIRECT_RELIANCE_FUNCTIONS:
        return "Tentative Reliance"
    return "Unclear / Insufficient Context"


def final_map(a: FunctionAssessment, check: Optional[DependencyCheck]) -> str:
    pre = first_pass_prelabel(a)
    if pre in {"Unclear / Insufficient Context", "Critique", "Mention"}:
        return pre
    if check is None:
        return "Unclear / Insufficient Context"
    if check.verdict == "direct_dependency":
        return "Reliance"
    if check.verdict == "background_context_only":
        return "Mention"
    return "Unclear / Insufficient Context"


def review_flags(a: FunctionAssessment, check: Optional[DependencyCheck], auto_label: str):
    reasons = []
    if auto_label == "Unclear / Insufficient Context":
        reasons.append("auto-label is Unclear")
    if a.confidence != "High":
        reasons.append(f"first-pass confidence={a.confidence}")
    if a.direct_dependency == "ambiguous":
        reasons.append("first-pass dependency ambiguous")
    if a.source_specific == "ambiguous":
        reasons.append("source specificity ambiguous")
    if a.primary_function in DIRECT_RELIANCE_FUNCTIONS and a.direct_dependency == "no":
        reasons.append("direct-use function conflicts with dependency=no")
    if a.primary_function in BACKGROUND_FUNCTIONS and a.direct_dependency == "yes":
        reasons.append("background function conflicts with dependency=yes")
    if a.primary_function == "critique_or_limitation" and not a.challenge_directed_at_cited_work:
        reasons.append("critique function but challenge flag is false")
    if check is not None:
        if check.confidence != "High":
            reasons.append(f"skeptical-check confidence={check.confidence}")
        if check.verdict == "ambiguous":
            reasons.append("skeptical check ambiguous")
        if a.direct_dependency == "yes" and check.verdict == "background_context_only":
            reasons.append("first pass dependency=yes but skeptical check says background")
        if a.direct_dependency == "no" and check.verdict == "direct_dependency":
            reasons.append("first pass dependency=no but skeptical check says direct")
    if auto_label == "Reliance" and a.source_specific != "yes":
        reasons.append("Reliance without clear source specificity")
    return bool(reasons), "; ".join(reasons)


def main():
    args = parse_args()

    for path in (GUIDE_FILE, MR_FILE, MT_FILE):
        if not path.exists():
            raise FileNotFoundError(f"Missing required file: {path}")

    guide_text = GUIDE_FILE.read_text(encoding="utf-8")
    system_instruction = guide_text + """

AUTOMATED ADJUDICATION INSTRUCTION

Do not output the final label directly. Extract the functional and dependency
fields required by the response schema.

Be conservative about Reliance:
- factual support alone is not direct dependency;
- ordinary background/context should not be upgraded to direct dependency;
- use ambiguous when the context cannot distinguish direct use from background.
"""

    mr = pd.read_csv(MR_FILE)
    mt = pd.read_csv(MT_FILE)
    required = [
        "annotation_id", "citation_id", "source_doi", "cited_doi",
        "cited_title", "context_sentence", "hop"
    ]

    for name, df in (("MR", mr), ("MT", mt)):
        missing = [c for c in required if c not in df.columns]
        if missing:
            raise ValueError(f"{name} file missing columns: {missing}")
        if len(df) != 600:
            raise ValueError(f"{name} file has {len(df)} rows; expected 600.")
        if df["annotation_id"].duplicated().any():
            raise ValueError(f"{name} file contains duplicate annotation_id values.")

    if not normalized_source(mr).equals(normalized_source(mt)):
        raise ValueError("MR and MT source rows do not match exactly.")

    print("Human files verified: 600 matching annotation rows.")

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")

    client = genai.Client(api_key=api_key)
    items = mr.copy() if args.all else mr.head(args.limit).copy()

    records = []
    completed = set()
    if OUTPUT_FILE.exists():
        existing = pd.read_csv(OUTPUT_FILE)
        if "annotation_id" not in existing.columns:
            raise ValueError(f"{OUTPUT_FILE} exists but has no annotation_id column.")
        records = existing.to_dict("records")
        completed = set(existing["annotation_id"].astype(str))
        print(f"Resuming: {len(completed)} rows already completed.")

    print(f"Rows selected this run: {len(items)}")
    print(f"Model: {args.model}\n")

    for position, (_, row) in enumerate(items.iterrows(), start=1):
        annotation_id = str(row["annotation_id"])
        if annotation_id in completed:
            print(f"{annotation_id}: already completed, skipping")
            continue

        print(f"[{position}/{len(items)}] {annotation_id}: first pass...")
        try:
            assessment = call_structured(
                client, args.model, system_instruction,
                make_function_prompt(row), FunctionAssessment
            )
        except Exception as exc:
            print(f"{annotation_id}: FIRST PASS FAILED: {exc}")
            continue

        prelabel = first_pass_prelabel(assessment)
        dependency_check = None

        if (
            assessment.interpretable
            and assessment.primary_function in DIRECT_RELIANCE_FUNCTIONS
            and not assessment.challenge_directed_at_cited_work
        ):
            print(f"{annotation_id}: skeptical dependency check...")
            try:
                dependency_check = call_structured(
                    client, args.model, system_instruction,
                    make_dependency_prompt(row), DependencyCheck
                )
            except Exception as exc:
                print(f"{annotation_id}: SECOND PASS FAILED: {exc}")
                continue

        auto_label = final_map(assessment, dependency_check)
        needs_review, review_reason = review_flags(
            assessment, dependency_check, auto_label
        )

        record = {
            "annotation_id": annotation_id,
            "primary_function": assessment.primary_function,
            "interpretable": assessment.interpretable,
            "challenge_directed_at_cited_work": assessment.challenge_directed_at_cited_work,
            "direct_dependency_pass1": assessment.direct_dependency,
            "source_specific": assessment.source_specific,
            "function_confidence": assessment.confidence,
            "function_reason": assessment.reason,
            "first_pass_prelabel": prelabel,
            "dependency_check_verdict": dependency_check.verdict if dependency_check else "",
            "dependency_check_confidence": dependency_check.confidence if dependency_check else "",
            "dependency_check_reason": dependency_check.reason if dependency_check else "",
            "v2_auto_label": auto_label,
            "needs_review": needs_review,
            "review_reason": review_reason,
            "gemini_model": args.model,
            "prompt_version": PROMPT_VERSION,
        }

        records.append(record)
        completed.add(annotation_id)
        pd.DataFrame(records).to_csv(OUTPUT_FILE, index=False)

        suffix = " [REVIEW]" if needs_review else ""
        print(f"{annotation_id}: {assessment.primary_function} -> {auto_label}{suffix}")

    print("\n" + "=" * 72)
    print(f"Saved v2 annotations to:\n{OUTPUT_FILE}")
    print(f"Total completed rows: {len(records)}")

    if records:
        results = pd.DataFrame(records)
        print("\nCurrent v2 auto-label distribution:")
        print(results["v2_auto_label"].value_counts(dropna=False).to_string())
        print("\nRows flagged for manual review:")
        print(int(results["needs_review"].fillna(False).sum()))

    print("=" * 72)


if __name__ == "__main__":
    main()
