"""LLM-powered summarization of parsed EDI JSON using Groq API."""
from __future__ import annotations

import json
import logging
import os
from typing import Any

from groq import Groq

logger = logging.getLogger("validedi-service")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
GROQ_API_KEY = os.getenv(
    "GROQ_API_KEY",
    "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",
)
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

SYSTEM_PROMPT = """\
You are a healthcare EDI document analyst. You receive a JSON representation of \
a parsed healthcare EDI transaction (such as 837 claims, 835 remittance advices, \
or 834 enrollment files).

Your job is to produce a clear, concise, plain-text summary that a non-technical \
healthcare professional can understand. Include the key information such as:
- Transaction type and purpose
- Parties involved (sender, receiver, providers, patients, payers)
- Financial totals (charges, payments, adjustments)
- Diagnosis and procedure codes with descriptions where possible
- Validation status and any errors/warnings found
- Member/enrollment details if applicable

Format the summary with clear sections and bullet points. Keep it factual and \
precise — do not add information that is not present in the data. If the \
document has validation errors, highlight them prominently.
"""


def _get_client() -> Groq:
    """Return a cached Groq client instance."""
    if not GROQ_API_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is not configured. Set the GROQ_API_KEY environment variable."
        )
    return Groq(api_key=GROQ_API_KEY)


def summarize_edi_json(edi_data: dict[str, Any]) -> str:
    """Send the parsed EDI JSON to Groq LLM and return a plain-text summary.

    Parameters
    ----------
    edi_data:
        The full JSON response dict produced by the EDI processing pipeline,
        including exported data, extracted data, and validation results.

    Returns
    -------
    str
        A human-readable plain-text summary of the EDI document.
    """
    client = _get_client()

    # Trim large raw content to stay within context limits
    trimmed = _trim_for_context(edi_data)
    json_str = json.dumps(trimmed, indent=2, default=str)

    chat_completion = client.chat.completions.create(
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Please summarize the following parsed EDI document in plain text:\n\n"
                    f"```json\n{json_str}\n```"
                ),
            },
        ],
        model=GROQ_MODEL,
        temperature=0.3,
        max_tokens=2048,
    )

    return chat_completion.choices[0].message.content


def _trim_for_context(data: dict[str, Any]) -> dict[str, Any]:
    """Remove excessively large fields to fit within LLM context window."""
    trimmed = dict(data)

    # Remove the raw EDI content if present (already parsed into structured data)
    exported = trimmed.get("exported", {})
    if isinstance(exported, dict):
        exported = dict(exported)
        exported.pop("raw_content", None)
        # Also remove deeply nested loop structures — the extracted data is better
        exported.pop("loops", None)
        trimmed["exported"] = exported

    return trimmed
