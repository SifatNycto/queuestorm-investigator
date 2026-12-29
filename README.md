# QueueStorm Investigator

QueueStorm Investigator is a FastAPI service that analyzes digital-finance support
complaints. It matches complaint details against supplied transaction history,
optionally requests an LLM analysis, and sanitizes every response before returning it.

## Requirements

- Python 3.11 or newer
- Docker (optional, for container use)
- A Groq API key to enable remote LLM analysis; without one, the deterministic
  fallback runs locally

## Setup and local run

In PowerShell from the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The application reads process environment variables; it does not load a local `.env`
file. To enable the remote LLM, set `LLM_API_KEY` in the process environment before
starting Uvicorn. `LLM_MODEL_ID` defaults to no model unless configured; the example
value is `llama-3.3-70b-versatile`. Omitting the key or model uses the offline
fallback.

Check the service from another PowerShell window:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health |
    ConvertTo-Json -Compress
```

Expected output:

```json
{"status":"ok"}
```

Run the test suite:

```powershell
python -m pytest -q
```

For operational commands and recovery steps, see [RUNBOOK.md](RUNBOOK.md).

## Tech stack

- Python 3.11+
- FastAPI and Uvicorn for the HTTP API
- Pydantic v2 and `pydantic-settings` for validation and configuration
- HTTPX for asynchronous OpenAI-compatible provider calls
- Docker based on `python:3.11-slim` for container deployment

## Docker

Build and run with the safe, key-free environment example:

```powershell
docker build -t queuestorm-investigator:local .
docker run --rm --name queuestorm-investigator `
    --publish 8000:8000 `
    --env-file .env.example `
    queuestorm-investigator:local
```

In another PowerShell window, verify health:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health |
    ConvertTo-Json -Compress
```

The container listens on port `8000`, runs as a non-root user, and has a Docker
health check for `/health`. To use the remote LLM in Docker, supply a private env
file with `LLM_API_KEY` set; do not put real credentials in `.env.example` or the
image.

## API

- `GET /health` returns `{"status":"ok"}`.
- `POST /analyze-ticket` accepts the required `ticket_id` and `complaint`, plus
  optional language, channel, user type, campaign context, transaction history,
  and metadata.
- A valid response contains the analysis fields defined by
  [`app/schemas.py`](app/schemas.py). Missing required request fields or malformed
  JSON return `400`; empty complaints and other invalid payloads return `422`.

## Evidence and safety logic

The preprocessor extracts English and Bengali numerals and scores transaction
candidates using amount, timestamp, counterparty, and explicit status evidence. It
does not guess between equally plausible candidates, flags repeated-recipient and
status contradictions, and identifies matching duplicate payments.

The pipeline preserves the preprocessor's transaction match and verdict, then uses
the LLM when configured or the deterministic offline fallback otherwise. Pydantic
validates LLM output. A final sanitizer removes credential requests and unauthorized
contacts, rewrites unconditional refund/reversal promises, and requires human review
for disputes, fraud/phishing, contradictions, and high/critical severity.

## Assumptions and limitations

- The optional remote model is served through the Groq OpenAI-compatible
  Chat Completions endpoint. The endpoint is currently fixed in
  `app/services/llm_service.py`; changing providers requires changing that endpoint.
- Evidence extraction and the fallback are deterministic heuristics, not a payment
  ledger or policy engine. They can miss paraphrases, unusual number formats, and
  ambiguous timestamps. A human must review escalated cases.
- The service does not persist tickets, authenticate callers, or rate-limit requests.
- Local `.env` files are not loaded by `app/config.py`; export variables in the
  process environment. Docker `--env-file` injects variables into the container.

## MODELS

| Model | Where it runs | Why it is used | Fallback and cost |
| --- | --- | --- | --- |
| `llama-3.3-70b-versatile` (configurable with `LLM_MODEL_ID`) | Remote Groq API, only when both `LLM_API_KEY` and `LLM_MODEL_ID` are set | Optional multilingual complaint classification and response drafting; the model ID is the project's key-free example configuration | Missing credentials, timeout, network failure, or invalid output selects the local deterministic fallback. Remote requests may incur provider charges; actual pricing depends on the provider account and current rates. |
| Deterministic rule-based analyzer (no learned model) | Locally in the application process | Keeps analysis available without external connectivity and provides a stable schema-valid fallback | No model/API usage charge; responses are heuristic and may need human review. |