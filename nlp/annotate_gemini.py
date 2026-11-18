import os
import time
from pathlib import Path
from typing import Literal

import pandas as pd
from google import genai
from google.genai import types
from pydantic import BaseModel, Field


# ============================================================
# PATHS / CONFIG
# ============================================================

REPO_ROOT = Path(__file__).resolve().parent.parent
ANNOTATION_DIR = REPO_ROOT / "annotation"

MR_FILE = ANNOTATION_DIR / "annotation_set_600_MR.csv"
MT_FILE = ANNOTATION_DIR / "annotation_set_600_MT.csv"

OUTPUT_FILE = ANNOTATION_DIR / "gemini_annotations_600.csv"

MODEL = "gemini-3.6-flash"
PROMPT_VERSION = "ams560-citation-v1"

# Start with 3.
# After checking the output, change this to None for all 600.
LIMIT = None


# ============================================================
# STRUCTURED OUTPUT
# ============================================================

class CitationAnnotation(BaseModel):
    label: Literal[
        "Reliance",
        "Mention",
        "Critique",
        "Unclear / Insufficient Context",
    ]

    confidence: Literal[
        "High",
        "Medium",
        "Low",
    ]

    reason: str = Field(
        description=(
            "Brief justification for the classification, ideally "
            "one sentence and under 30 words."
        )
    )


# ============================================================
# ANNOTATION INSTRUCTIONS
# ============================================================

SYSTEM_INSTRUCTION = """
You are independently annotating citation-context relationships for a
research dataset.

TASK

Determine how the citing paper uses the sampled cited paper in the provided
citation context.

Use ONLY:

1. context_sentence
2. cited_title

Do not use outside scientific knowledge.

Do not infer from:
- citation count
- retraction status
- Semantic Scholar metadata
- citation hop
- human annotations
- any other model prediction


LABELS

Reliance

Use Reliance when the citing paper materially uses information, evidence,
findings, methods, data, theory, definitions, procedures, conclusions, or a
substantive comparison from the cited work.

Important rules:

- A specific factual claim supported by the citation is Reliance.
- This remains Reliance when the claim occurs in an introduction or
  background section.
- A method or procedure adopted from prior work is Reliance.
- A definition or classification criterion taken from prior work is Reliance.
- A substantive comparison to a previous result is Reliance.
- A grouped set of citations supporting a specific factual claim is Reliance.


Mention

Use Mention when the cited work is acknowledged, situated in the literature,
listed as related work, or used as a general example, without materially
relying on a specific finding, method, definition, result, or conclusion.

Typical examples:

- "Several studies have examined X [1-4]."
- "Numerous approaches have been proposed [3, 7, 9]."
- A literature list whose main purpose is to establish that prior work exists.


Critique

Use Critique when the citing context explicitly challenges, disputes,
contradicts, questions, qualifies, or identifies a limitation or problem in
the cited work.

Important:

- The criticism must actually concern the cited work.
- The word "however" alone is NOT sufficient for Critique.
- A simple contrast is not Critique unless the cited result, method,
  interpretation, or limitation is being challenged or qualified.


Unclear / Insufficient Context

Use Unclear / Insufficient Context when the available citation context does
not provide enough information to confidently determine the relationship.

Use this when the context is:

- incomplete
- malformed
- fragmentary
- table-like
- reference-list-like
- ambiguous between multiple labels


DECISION PROCEDURE

Apply these rules in this order:

1. Is the context interpretable?
   If no:
   -> Unclear / Insufficient Context

2. Is the cited work being challenged, contradicted, questioned, qualified,
   or explicitly limited?
   If yes:
   -> Critique

3. Is the cited work substantively supporting a specific factual claim,
   method, definition, comparison, interpretation, or conclusion?
   If yes:
   -> Reliance

4. Otherwise:
   -> Mention


IMPORTANT DISTINCTION

Do NOT classify a citation as Mention merely because it appears in an
introduction, background section, or review-like sentence.

If the citation provides evidence for a specific factual claim, the correct
label is Reliance.

Classify the relationship for the specific sampled cited paper.

Return:
- label
- confidence
- a concise reason
"""


# ============================================================
# HELPERS
# ============================================================

def normalized_source(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalize source metadata only for verifying that MR and MT
    annotated the exact same 600 items.
    """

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


def make_prompt(row: pd.Series) -> str:
    cited_title = (
        ""
        if pd.isna(row["cited_title"])
        else str(row["cited_title"])
    )

    context_sentence = (
        ""
        if pd.isna(row["context_sentence"])
        else str(row["context_sentence"])
    )

    # Deliberately DO NOT send:
    # - MR label
    # - MT label
    # - human confidence
    # - hop
    # - DOI
    # - citation_id
    #
    # Gemini gets exactly the evidence allowed by the annotation guide.

    return f"""
ANNOTATION ID:
{row["annotation_id"]}

CITED TITLE:
{cited_title}

CONTEXT SENTENCE:
{context_sentence}

Classify this citation context independently according to the supplied
annotation guide.
"""


# ============================================================
# LOAD FILES
# ============================================================

if not MR_FILE.exists():
    raise FileNotFoundError(f"Missing file: {MR_FILE}")

if not MT_FILE.exists():
    raise FileNotFoundError(f"Missing file: {MT_FILE}")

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
            f"{name} file is missing columns: {missing}"
        )


# ============================================================
# VERIFY THE TWO HUMAN FILES
# ============================================================

if len(mr) != 600:
    raise ValueError(
        f"MR file has {len(mr)} rows; expected 600."
    )

if len(mt) != 600:
    raise ValueError(
        f"MT file has {len(mt)} rows; expected 600."
    )

if mr["annotation_id"].duplicated().any():
    raise ValueError("MR file contains duplicate annotation_id values.")

if mt["annotation_id"].duplicated().any():
    raise ValueError("MT file contains duplicate annotation_id values.")

mr_source = normalized_source(mr)
mt_source = normalized_source(mt)

if not mr_source.equals(mt_source):
    raise ValueError(
        "MR and MT source rows do not match exactly. "
        "Do not run Gemini until this is resolved."
    )

print("Human files verified: 600 matching annotation rows.")


# ============================================================
# API CLIENT
# ============================================================

api_key = os.environ.get("GEMINI_API_KEY")

if not api_key:
    raise RuntimeError(
        "GEMINI_API_KEY is not set.\n"
        "In PowerShell run:\n"
        '$env:GEMINI_API_KEY="YOUR_KEY"'
    )

client = genai.Client(api_key=api_key)


# ============================================================
# RESUME EXISTING OUTPUT
# ============================================================

records = []
completed = set()

if OUTPUT_FILE.exists():

    existing = pd.read_csv(OUTPUT_FILE)

    required_output_columns = {
        "annotation_id",
        "gemini_label",
        "gemini_confidence",
        "gemini_reason",
        "gemini_model",
        "prompt_version",
    }

    if not required_output_columns.issubset(existing.columns):
        raise ValueError(
            f"{OUTPUT_FILE} exists but does not have the expected schema."
        )

    records = existing.to_dict("records")

    completed = set(
        existing["annotation_id"]
        .astype(str)
        .tolist()
    )

    print(
        f"Resuming existing Gemini output: "
        f"{len(completed)} rows already completed."
    )


# ============================================================
# SELECT ITEMS
# ============================================================

items = mr.copy()

if LIMIT is not None:
    items = items.head(LIMIT)

print(f"Rows selected for this run: {len(items)}")
print(f"Model: {MODEL}")
print()


# ============================================================
# ANNOTATE
# ============================================================

for position, (_, row) in enumerate(
    items.iterrows(),
    start=1,
):

    annotation_id = str(row["annotation_id"])

    if annotation_id in completed:
        print(f"{annotation_id}: already completed, skipping")
        continue

    prompt = make_prompt(row)

    result = None
    last_error = None

    for attempt in range(1, 6):

        try:

            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0,
                    response_mime_type="application/json",
                    response_json_schema=(
                        CitationAnnotation.model_json_schema()
                    ),
                    thinking_config=types.ThinkingConfig(
                        thinking_level="MEDIUM"
                    ),
                ),
            )

            if not response.text:
                raise RuntimeError(
                    "Gemini returned an empty response."
                )

            result = CitationAnnotation.model_validate_json(
                response.text
            )

            break

        except Exception as exc:

            last_error = exc

            print(
                f"{annotation_id}: "
                f"attempt {attempt}/5 failed: {exc}"
            )

            if attempt < 5:
                time.sleep(2 ** (attempt - 1))


    if result is None:

        print(
            f"{annotation_id}: FAILED permanently: "
            f"{last_error}"
        )

        continue


    record = {
        "annotation_id": annotation_id,
        "gemini_label": result.label,
        "gemini_confidence": result.confidence,
        "gemini_reason": result.reason,
        "gemini_model": MODEL,
        "prompt_version": PROMPT_VERSION,
    }

    records.append(record)
    completed.add(annotation_id)


    # Save after every successful row.
    pd.DataFrame(records).to_csv(
        OUTPUT_FILE,
        index=False,
    )


    print(
        f"[{position}/{len(items)}] "
        f"{annotation_id}: "
        f"{result.label} | "
        f"{result.confidence} | "
        f"{result.reason}"
    )


# ============================================================
# FINISHED
# ============================================================

print()
print("=" * 70)
print(f"Gemini annotations saved to:")
print(OUTPUT_FILE)
print(f"Total completed rows: {len(records)}")
print("=" * 70)