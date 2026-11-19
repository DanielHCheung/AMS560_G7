import argparse
import os
import time
from pathlib import Path
from typing import Literal, Optional

import pandas as pd
from google import genai
from google.genai import types
from pydantic import BaseModel, Field


# ============================================================
# PATHS / DEFAULTS
# ============================================================

REPO_ROOT = Path(__file__).resolve().parent.parent
ANNOTATION_DIR = REPO_ROOT / "annotation"

GUIDE_FILE = ANNOTATION_DIR / "annotation_guide_v2_1.md"

MR_FILE = ANNOTATION_DIR / "annotation_set_600_MR.csv"
MT_FILE = ANNOTATION_DIR / "annotation_set_600_MT.csv"

OUTPUT_FILE = ANNOTATION_DIR / "gemini_v2_1_annotations_600.csv"

DEFAULT_MODEL = "gemini-3.6-flash"
PROMPT_VERSION = "ams560-citation-v2.1-source-specificity"


# ============================================================
# FUNCTION TAXONOMY
# ============================================================

RELIANCE_FUNCTIONS = {
    "method_adoption",
    "definition_or_criterion_adoption",
    "specific_empirical_result",
    "specific_quantitative_result",
    "specific_mechanistic_conclusion",
    "substantive_comparison",
    "hypothesis_design_or_interpretation_basis",
}

MENTION_FUNCTIONS = {
    "generic_background",
    "literature_positioning",
}


# ============================================================
# STRUCTURED OUTPUT
# ============================================================

class FunctionAssessment(BaseModel):
    interpretable: bool

    primary_function: Literal[
        "method_adoption",
        "definition_or_criterion_adoption",
        "specific_empirical_result",
        "specific_quantitative_result",
        "specific_mechanistic_conclusion",
        "substantive_comparison",
        "hypothesis_design_or_interpretation_basis",
        "generic_background",
        "literature_positioning",
        "critique_or_limitation",
        "insufficient_context",
    ]

    challenge_directed_at_cited_work: bool

    source_specific_contribution: Literal[
        "yes",
        "no",
        "ambiguous",
    ]

    confidence: Literal[
        "High",
        "Medium",
        "Low",
    ]

    reason: str = Field(
        description=(
            "One concise sentence explaining the citation function and "
            "whether the context uses a concrete contribution from this "
            "specific cited source."
        )
    )


class SourceSpecificityCheck(BaseModel):
    verdict: Literal[
        "specific_contribution",
        "generic_background",
        "ambiguous",
    ]

    confidence: Literal[
        "High",
        "Medium",
        "Low",
    ]

    reason: str = Field(
        description=(
            "One concise sentence explaining whether the context imports "
            "a concrete source-specific contribution or only generic/"
            "replaceable background."
        )
    )


# ============================================================
# ARGUMENTS
# ============================================================

def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "AMS 560 v2.1 citation-context adjudication using Gemini "
            "function extraction plus an independent source-specificity check."
        )
    )

    mode = parser.add_mutually_exclusive_group()

    mode.add_argument(
        "--limit",
        type=int,
        default=3,
        help=(
            "Annotate only the first N rows. Default: 3. "
            "Use --all for all 600."
        ),
    )

    mode.add_argument(
        "--all",
        action="store_true",
        help="Annotate all 600 rows.",
    )

    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Gemini model. Default: {DEFAULT_MODEL}",
    )

    return parser.parse_args()


# ============================================================
# HELPERS
# ============================================================

def normalize_source(df: pd.DataFrame) -> pd.DataFrame:
    cols = [
        "annotation_id",
        "citation_id",
        "source_doi",
        "cited_doi",
        "cited_title",
        "context_sentence",
        "hop",
    ]

    result = df[cols].copy()

    for col in result.columns:
        result[col] = result[col].fillna("").astype(str)

    return result


def clean_text(value) -> str:
    if pd.isna(value):
        return ""
    return str(value)


def make_function_prompt(row: pd.Series) -> str:
    return f"""
ANNOTATION ID:
{row["annotation_id"]}

CITED TITLE:
{clean_text(row["cited_title"])}

CONTEXT SENTENCE:
{clean_text(row["context_sentence"])}

Using Citation Context Annotation Guide v2.1, extract the citation function.

Important:
- Generic factual support alone is not Reliance.
- A concrete empirical, quantitative, mechanistic, methodological, definitional,
  comparative, or design-relevant contribution from this specific source can be
  Reliance even if it appears in background text.
- Do not decide based only on whether the sentence is in an introduction.
- Do not output a final four-way label directly.

Return only the structured assessment required by the schema.
"""


def make_source_specificity_prompt(row: pd.Series) -> str:
    return f"""
ANNOTATION ID:
{row["annotation_id"]}

CITED TITLE:
{clean_text(row["cited_title"])}

CONTEXT SENTENCE:
{clean_text(row["context_sentence"])}

Perform an independent skeptical source-specificity check.

Question:

Does this citation context use a CONCRETE CONTRIBUTION from this specific cited
paper, such as:
- a specific empirical result,
- a quantitative result,
- a specific mechanistic conclusion,
- a method/procedure,
- a definition/criterion,
- a substantive comparison,
- or a specific finding that motivates the current design or interpretation?

Or does it mainly provide GENERIC / REPLACEABLE BACKGROUND, such as:
- canonical scientific knowledge,
- broad field-level facts,
- general disease/process background,
- literature positioning,
- or a fact that could usually be supported by many alternative sources?

Do NOT use the overly strict test "would the current paper collapse without
this citation." A source-specific reported finding can still count as a
specific contribution even if another paper could have reported something
similar.

Return:
- specific_contribution
- generic_background
- ambiguous
"""


def call_structured(
    client,
    model: str,
    system_instruction: str,
    prompt: str,
    schema_model,
    max_attempts: int = 5,
):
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
                    thinking_config=types.ThinkingConfig(
                        thinking_level="MEDIUM"
                    ),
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

    raise RuntimeError(
        f"Gemini failed after {max_attempts} attempts: {last_error}"
    )


def first_pass_prelabel(a: FunctionAssessment) -> str:
    if (not a.interpretable) or a.primary_function == "insufficient_context":
        return "Unclear / Insufficient Context"

    if (
        a.challenge_directed_at_cited_work
        or a.primary_function == "critique_or_limitation"
    ):
        return "Critique"

    if a.primary_function in MENTION_FUNCTIONS:
        return "Mention"

    if a.primary_function in RELIANCE_FUNCTIONS:
        return "Tentative Reliance"

    return "Unclear / Insufficient Context"


def final_map(
    assessment: FunctionAssessment,
    specificity_check: Optional[SourceSpecificityCheck],
) -> str:
    prelabel = first_pass_prelabel(assessment)

    if prelabel in {
        "Unclear / Insufficient Context",
        "Critique",
        "Mention",
    }:
        return prelabel

    if specificity_check is None:
        return "Unclear / Insufficient Context"

    if specificity_check.verdict == "specific_contribution":
        return "Reliance"

    if specificity_check.verdict == "generic_background":
        return "Mention"

    return "Unclear / Insufficient Context"


def review_flags(
    assessment: FunctionAssessment,
    specificity_check: Optional[SourceSpecificityCheck],
    auto_label: str,
) -> tuple[bool, str]:
    reasons = []

    if auto_label == "Unclear / Insufficient Context":
        reasons.append("auto-label is Unclear")

    if assessment.confidence != "High":
        reasons.append(
            f"first-pass confidence={assessment.confidence}"
        )

    if assessment.source_specific_contribution == "ambiguous":
        reasons.append("first-pass source specificity ambiguous")

    if (
        assessment.primary_function in RELIANCE_FUNCTIONS
        and assessment.source_specific_contribution == "no"
    ):
        reasons.append(
            "Reliance-type function conflicts with source-specific=no"
        )

    if (
        assessment.primary_function in MENTION_FUNCTIONS
        and assessment.source_specific_contribution == "yes"
    ):
        reasons.append(
            "Mention-type function conflicts with source-specific=yes"
        )

    if (
        assessment.primary_function == "critique_or_limitation"
        and not assessment.challenge_directed_at_cited_work
    ):
        reasons.append(
            "critique function but challenge flag is false"
        )

    if specificity_check is not None:
        if specificity_check.confidence != "High":
            reasons.append(
                f"source-check confidence={specificity_check.confidence}"
            )

        if specificity_check.verdict == "ambiguous":
            reasons.append("source-specificity check ambiguous")

        if (
            assessment.source_specific_contribution == "yes"
            and specificity_check.verdict == "generic_background"
        ):
            reasons.append(
                "first pass says source-specific=yes but second pass says generic"
            )

        if (
            assessment.source_specific_contribution == "no"
            and specificity_check.verdict == "specific_contribution"
        ):
            reasons.append(
                "first pass says source-specific=no but second pass says specific"
            )

    if (
        auto_label == "Reliance"
        and assessment.source_specific_contribution != "yes"
    ):
        reasons.append(
            "Reliance without first-pass source-specific=yes"
        )

    return bool(reasons), "; ".join(reasons)


# ============================================================
# MAIN
# ============================================================

def main():
    args = parse_args()

    if not GUIDE_FILE.exists():
        raise FileNotFoundError(
            f"Missing v2.1 guide: {GUIDE_FILE}"
        )

    if not MR_FILE.exists():
        raise FileNotFoundError(
            f"Missing MR file: {MR_FILE}"
        )

    if not MT_FILE.exists():
        raise FileNotFoundError(
            f"Missing MT file: {MT_FILE}"
        )

    guide_text = GUIDE_FILE.read_text(encoding="utf-8")

    system_instruction = (
        guide_text
        + """

AUTOMATED ADJUDICATION INSTRUCTION

Do not output the final label directly.

Extract:
- primary citation function,
- whether the context is interpretable,
- whether the cited work is explicitly challenged,
- whether the context uses a concrete source-specific contribution,
- confidence,
- concise reason.

Be conservative in both directions:
- generic factual support alone is not Reliance;
- concrete attributed findings are not merely Mention just because they appear
  in background text;
- use ambiguity/Unclear when extraction quality does not support a defensible
  distinction.
"""
    )

    mr = pd.read_csv(MR_FILE)
    mt = pd.read_csv(MT_FILE)

    required_columns = [
        "annotation_id",
        "citation_id",
        "source_doi",
        "cited_doi",
        "cited_title",
        "context_sentence",
        "hop",
    ]

    for name, df in [("MR", mr), ("MT", mt)]:
        missing = [
            col
            for col in required_columns
            if col not in df.columns
        ]

        if missing:
            raise ValueError(
                f"{name} file missing columns: {missing}"
            )

    if len(mr) != 600:
        raise ValueError(
            f"MR file has {len(mr)} rows; expected 600."
        )

    if len(mt) != 600:
        raise ValueError(
            f"MT file has {len(mt)} rows; expected 600."
        )

    if mr["annotation_id"].duplicated().any():
        raise ValueError(
            "MR file contains duplicate annotation_id values."
        )

    if mt["annotation_id"].duplicated().any():
        raise ValueError(
            "MT file contains duplicate annotation_id values."
        )

    if not normalize_source(mr).equals(normalize_source(mt)):
        raise ValueError(
            "MR and MT source rows do not match exactly."
        )

    print("Human files verified: 600 matching annotation rows.")

    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set."
        )

    client = genai.Client(api_key=api_key)

    if args.all:
        items = mr.copy()
    else:
        items = mr.head(args.limit).copy()

    records = []
    completed = set()

    if OUTPUT_FILE.exists():
        existing = pd.read_csv(OUTPUT_FILE)

        if "annotation_id" not in existing.columns:
            raise ValueError(
                f"{OUTPUT_FILE} exists but has no annotation_id column."
            )

        records = existing.to_dict("records")
        completed = set(
            existing["annotation_id"].astype(str).tolist()
        )

        print(
            f"Resuming: {len(completed)} rows already completed."
        )

    print(f"Rows selected this run: {len(items)}")
    print(f"Model: {args.model}")
    print()

    for position, (_, row) in enumerate(
        items.iterrows(),
        start=1,
    ):
        annotation_id = str(row["annotation_id"])

        if annotation_id in completed:
            print(f"{annotation_id}: already completed, skipping")
            continue

        print(
            f"[{position}/{len(items)}] {annotation_id}: first pass..."
        )

        try:
            assessment = call_structured(
                client=client,
                model=args.model,
                system_instruction=system_instruction,
                prompt=make_function_prompt(row),
                schema_model=FunctionAssessment,
            )
        except Exception as exc:
            print(
                f"{annotation_id}: FIRST PASS FAILED: {exc}"
            )
            continue

        prelabel = first_pass_prelabel(assessment)

        specificity_check = None

        if (
            assessment.interpretable
            and assessment.primary_function in RELIANCE_FUNCTIONS
            and not assessment.challenge_directed_at_cited_work
        ):
            print(
                f"{annotation_id}: source-specificity check..."
            )

            try:
                specificity_check = call_structured(
                    client=client,
                    model=args.model,
                    system_instruction=system_instruction,
                    prompt=make_source_specificity_prompt(row),
                    schema_model=SourceSpecificityCheck,
                )
            except Exception as exc:
                print(
                    f"{annotation_id}: SECOND PASS FAILED: {exc}"
                )
                continue

        auto_label = final_map(
            assessment,
            specificity_check,
        )

        needs_review, review_reason = review_flags(
            assessment,
            specificity_check,
            auto_label,
        )

        record = {
            "annotation_id": annotation_id,

            "primary_function": assessment.primary_function,
            "interpretable": assessment.interpretable,
            "challenge_directed_at_cited_work": (
                assessment.challenge_directed_at_cited_work
            ),
            "source_specific_contribution_pass1": (
                assessment.source_specific_contribution
            ),
            "function_confidence": assessment.confidence,
            "function_reason": assessment.reason,

            "first_pass_prelabel": prelabel,

            "source_specificity_verdict": (
                specificity_check.verdict
                if specificity_check is not None
                else ""
            ),
            "source_specificity_confidence": (
                specificity_check.confidence
                if specificity_check is not None
                else ""
            ),
            "source_specificity_reason": (
                specificity_check.reason
                if specificity_check is not None
                else ""
            ),

            "v2_1_auto_label": auto_label,
            "needs_review": needs_review,
            "review_reason": review_reason,

            "gemini_model": args.model,
            "prompt_version": PROMPT_VERSION,
        }

        records.append(record)
        completed.add(annotation_id)

        pd.DataFrame(records).to_csv(
            OUTPUT_FILE,
            index=False,
        )

        print(
            f"{annotation_id}: "
            f"{assessment.primary_function} -> "
            f"{auto_label}"
            + (" [REVIEW]" if needs_review else "")
        )

    print()
    print("=" * 72)
    print(f"Saved v2.1 annotations to:\n{OUTPUT_FILE}")
    print(f"Total completed rows: {len(records)}")

    if records:
        results = pd.DataFrame(records)

        print()
        print("Current v2.1 auto-label distribution:")
        print(
            results["v2_1_auto_label"]
            .value_counts(dropna=False)
            .to_string()
        )

        print()
        print("Rows flagged for manual review:")
        print(
            int(results["needs_review"].fillna(False).sum())
        )

        print()
        print("Primary-function distribution:")
        print(
            results["primary_function"]
            .value_counts(dropna=False)
            .to_string()
        )

    print("=" * 72)


if __name__ == "__main__":
    main()
