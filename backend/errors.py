"""One error shape for every error response:

    {"error": {"status": 409, "code": "duplicate_file", "message": "...", "details": null}}

Routers raise `api_error(status, code, message, details)`; plain HTTPExceptions (including Starlette's own
404/405), request validation errors (422) and unexpected exceptions (500) are converted to the same shape.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("casemind")

# Default code per status when a router does not give a more specific one.
DEFAULT_CODES = {
    400: "bad_request", 404: "not_found", 405: "method_not_allowed", 409: "conflict", 413: "file_too_large",
    410: "file_missing", 415: "unsupported_file_type", 416: "range_not_satisfiable", 422: "validation_error", 500: "internal_error",
    502: "upstream_error",
}

# Every specific code the API uses (documented in docs/api/API_NOTES.md).
ERROR_CODES = {
    "bad_request": "The request is malformed (e.g. no files sent).",
    "not_found": "The case, file, finding or route does not exist.",
    "method_not_allowed": "Wrong HTTP method for this path.",
    "conflict": "Generic conflict.",
    "duplicate_file": "409: a file with identical content (same SHA-256) is already in this case.",
    "pipeline_running": "409: a pipeline run is already in progress for this case.",
    "not_ready": "409: the case has no analysis yet (run the pipeline first), e.g. before a report or a question.",
    "file_too_large": "413: the file exceeds MAX_UPLOAD_MB.",
    "unsupported_file_type": "415: the file extension is not a supported evidence type.",
    "range_not_satisfiable": "416: the requested byte range is outside the file.",
    "validation_error": "422: the request body or query parameters are invalid; details lists each problem.",
    "not_available": "404: the resource exists but has no data yet (e.g. transcript before the pipeline ran).",
    "wrong_file_type": "400: the endpoint does not apply to this file type (e.g. transcript of a video).",
    "empty_file": "400: an uploaded file is empty (0 bytes); nothing was stored for it.",
    "file_missing": "410: the stored original of an evidence file is missing from evidence storage.",
    "snapshot_invalid": "409: a snapshot failed its integrity check (or is incomplete); nothing was imported.",
    "upstream_error": "502: the Gemini API call failed (details has the reason).",
    "internal_error": "500: unexpected server error; the message has the exception text.",
}


class ErrorBody(BaseModel):
    status: int = Field(description="HTTP status code, repeated here for convenience")
    code: str = Field(description="Stable machine-readable code; see API_NOTES.md")
    message: str = Field(description="Readable message, safe to show to the officer")
    details: Any | None = Field(default=None, description="Extra data (e.g. validation problems), or null")


class ErrorResponse(BaseModel):
    error: ErrorBody


ERROR_RESPONSES: dict[int | str, dict] = {
    "4XX": {"model": ErrorResponse, "description": "Client error (see API_NOTES.md for codes)"},
    "5XX": {"model": ErrorResponse, "description": "Server or Gemini error"},
}


def api_error(status: int, code: str, message: str, details: Any = None) -> HTTPException:
    """Build an HTTPException that renders as the standard error shape. Use: raise api_error(...)."""
    return HTTPException(status_code=status, detail={"code": code, "message": message, "details": details})


def _body(status: int, code: str, message: str, details: Any = None) -> dict:
    return {"error": {"status": status, "code": code, "message": message, "details": details}}


def install(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def _http(_request: Request, exc: StarletteHTTPException):
        d = exc.detail
        if isinstance(d, dict) and "message" in d:
            body = _body(exc.status_code, d.get("code") or DEFAULT_CODES.get(exc.status_code, "error"),
                         str(d["message"]), d.get("details"))
        elif isinstance(d, dict):  # e.g. {"kind": ..., "message": ...} without our keys
            body = _body(exc.status_code, DEFAULT_CODES.get(exc.status_code, "error"), str(d), d)
        else:
            body = _body(exc.status_code, DEFAULT_CODES.get(exc.status_code, "error"), str(d))
        return JSONResponse(status_code=exc.status_code, content=body, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation(_request: Request, exc: RequestValidationError):
        problems = [{"location": ".".join(str(p) for p in e.get("loc", ())), "message": e.get("msg", ""),
                     "type": e.get("type", "")} for e in exc.errors()]
        msg = "; ".join(f"{p['location']}: {p['message']}" for p in problems) or "Invalid request"
        return JSONResponse(status_code=422, content=_body(422, "validation_error", msg, problems))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        # Never fail silently: log and return a readable message.
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500,
                            content=_body(500, "internal_error", f"Internal error: {type(exc).__name__}: {exc}"))
