from __future__ import annotations

import logging
import os
import tempfile
from typing import Any

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from validedi import export_json, extract_claims, extract_enrollments, extract_payments, parse, validate

from app.llm_summarizer import summarize_edi_json

logger = logging.getLogger("validedi-service")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

app = FastAPI(
    title="ValidEDI Azure Microservice",
    version="1.0.0",
    description="Parse, validate, and extract healthcare EDI data using validedi 0.3.0.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

SERVICE_API_KEY = os.getenv("SERVICE_API_KEY", "").strip()


class ProcessEDIRequest(BaseModel):
    edi_content: str = Field(..., min_length=10, description="Raw EDI text payload")
    include_raw: bool = Field(default=False, description="Include raw EDI content in export output")
    include_validation_errors: bool = Field(default=True, description="Return detailed validation errors")
    strict: bool = Field(default=False, description="Return HTTP 422 when validation fails")
    summarize: bool = Field(default=False, description="Use LLM to return a plain-text summary instead of JSON")


def _ensure_api_key(provided_key: str | None) -> None:
    if SERVICE_API_KEY and provided_key != SERVICE_API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")


def _serialize_errors(validation_result: Any, include_validation_errors: bool) -> list[dict[str, Any]]:
    if not include_validation_errors:
        return []

    serialized: list[dict[str, Any]] = []
    for err in getattr(validation_result, "errors", []):
        serialized.append(
            {
                "code": getattr(err, "code", None),
                "severity": getattr(err, "severity", None),
                "segment": getattr(err, "segment", None),
                "element": getattr(err, "element", None),
                "loop": getattr(err, "loop", None),
                "position": getattr(err, "position", None),
                "message": getattr(err, "message", None),
            }
        )
    return serialized


def _extract_data(parsed_edi: Any) -> dict[str, Any]:
    tx_type = parsed_edi.envelope.transaction_type
    if tx_type in ("837p", "837i"):
        return {"claims": extract_claims(parsed_edi)}
    if tx_type == "835":
        return {"payments": extract_payments(parsed_edi)}
    if tx_type == "834":
        return {"enrollments": extract_enrollments(parsed_edi)}
    return {}


def _process_edi_source(
    source: str,
    include_raw: bool,
    include_validation_errors: bool,
    strict: bool,
    summarize: bool = False,
) -> dict[str, Any] | str:
    try:
        parsed = parse(source)
        validation_result = validate(parsed)
        exported = export_json(parsed, validation_result=validation_result, include_raw=include_raw)
        extracted = _extract_data(parsed)

        response = {
            "status": "processed",
            "transaction_type": parsed.envelope.transaction_type,
            "is_valid": validation_result.is_valid,
            "error_count": validation_result.error_count,
            "warning_count": validation_result.warning_count,
            "validation_errors": _serialize_errors(validation_result, include_validation_errors),
            "exported": exported,
            "extracted": extracted,
        }

        if strict and not validation_result.is_valid:
            raise HTTPException(status_code=422, detail=response)

        # --- LLM Summarization ---
        if summarize:
            try:
                summary_text = summarize_edi_json(response)
                return {
                    "status": "processed",
                    "transaction_type": parsed.envelope.transaction_type,
                    "is_valid": validation_result.is_valid,
                    "summary": summary_text,
                }
            except Exception as llm_exc:
                logger.exception("LLM summarization failed, returning raw JSON")
                response["llm_error"] = f"Summarization failed: {llm_exc}"
                return response

        return response
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to process EDI payload")
        raise HTTPException(status_code=400, detail=f"Failed to process EDI: {exc}") from exc


def _process_edi_text(
    edi_content: str,
    include_raw: bool,
    include_validation_errors: bool,
    strict: bool,
    summarize: bool = False,
) -> dict[str, Any] | str:
    # Parse text via temp file to avoid parse() treating malformed content as a file path.
    return _process_edi_bytes(
        payload=edi_content.encode("utf-8"),
        include_raw=include_raw,
        include_validation_errors=include_validation_errors,
        strict=strict,
        summarize=summarize,
    )


def _process_edi_bytes(
    payload: bytes,
    include_raw: bool,
    include_validation_errors: bool,
    strict: bool,
    summarize: bool = False,
) -> dict[str, Any] | str:
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".edi") as tmp_file:
            tmp_file.write(payload)
            temp_path = tmp_file.name

        return _process_edi_source(
            source=temp_path,
            include_raw=include_raw,
            include_validation_errors=include_validation_errors,
            strict=strict,
            summarize=summarize,
        )
    finally:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                logger.warning("Failed to delete temp file %s", temp_path)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/edi/process")
def process_edi(
    request: ProcessEDIRequest,
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
) -> dict[str, Any]:
    _ensure_api_key(x_api_key)
    return _process_edi_text(
        edi_content=request.edi_content,
        include_raw=request.include_raw,
        include_validation_errors=request.include_validation_errors,
        strict=request.strict,
        summarize=request.summarize,
    )


@app.post("/v1/edi/process-text")
async def process_edi_text(
    request: Request,
    include_raw: bool = False,
    include_validation_errors: bool = True,
    strict: bool = False,
    summarize: bool = False,
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
) -> dict[str, Any]:
    _ensure_api_key(x_api_key)
    payload = await request.body()
    if not payload:
        raise HTTPException(status_code=400, detail="Request body is empty")

    return _process_edi_bytes(
        payload=payload,
        include_raw=include_raw,
        include_validation_errors=include_validation_errors,
        strict=strict,
        summarize=summarize,
    )


@app.post("/v1/edi/process-file")
async def process_edi_file(
    file: UploadFile = File(...),
    include_raw: bool = False,
    include_validation_errors: bool = True,
    strict: bool = False,
    summarize: bool = False,
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
) -> dict[str, Any]:
    _ensure_api_key(x_api_key)
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    return _process_edi_bytes(
        payload=payload,
        include_raw=include_raw,
        include_validation_errors=include_validation_errors,
        strict=strict,
        summarize=summarize,
    )


@app.post("/v1/edi/summarize", response_class=PlainTextResponse)
def summarize_edi(
    request: ProcessEDIRequest,
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
) -> str:
    """Dedicated endpoint that always returns a plain-text LLM summary."""
    _ensure_api_key(x_api_key)
    result = _process_edi_text(
        edi_content=request.edi_content,
        include_raw=request.include_raw,
        include_validation_errors=request.include_validation_errors,
        strict=request.strict,
        summarize=True,
    )
    # Return just the summary text for the plain-text endpoint
    if isinstance(result, dict) and "summary" in result:
        return result["summary"]
    # Fallback: if summarization failed, return the error info
    import json
    return json.dumps(result, indent=2, default=str)
