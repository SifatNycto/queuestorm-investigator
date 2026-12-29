import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.schemas import AnalyzeTicketRequest, AnalyzeTicketResponse
from app.services.pipeline import analyze_ticket_pipeline

logger = logging.getLogger(__name__)

app = FastAPI(title="QueueStorm Investigator")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/analyze-ticket")
async def analyze_ticket(ticket: AnalyzeTicketRequest) -> AnalyzeTicketResponse:
    return await analyze_ticket_pipeline(ticket)


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    logger.debug("Rejected invalid %s request to %s", _request.method, _request.url.path)
    errors = exc.errors()
    has_malformed_json = any(error["type"] == "json_invalid" for error in errors)
    has_missing_top_level_field = any(
        error["type"] == "missing"
        and error["loc"][:1] == ("body",)
        and len(error["loc"]) <= 2
        for error in errors
    )
    if has_malformed_json or has_missing_top_level_field:
        return JSONResponse(
            status_code=400,
            content={"detail": "Malformed JSON or missing required fields."},
        )
    return JSONResponse(
        status_code=422,
        content={"detail": "Invalid request payload."},
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
    logger.error(
        "Unhandled %s while processing %s",
        type(_exc).__name__,
        _request.url.path,
    )
    content: dict[str, Any] = {
        "error": "An internal error occurred while processing the ticket."
    }
    return JSONResponse(status_code=500, content=content)