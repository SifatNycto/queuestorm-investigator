# QueueStorm Investigator Runbook

## Local development (PowerShell)

Run from the repository root. Python 3.11+ is required.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`app/config.py` reads process environment variables and does not load `.env` files.
The LLM is optional; leave `LLM_API_KEY` unset to use the deterministic fallback.
To enable it for this shell:

```powershell
# Replace the placeholder locally; never commit the real key.
$env:LLM_API_KEY = "<your Groq API key>"
$env:LLM_MODEL_ID = "llama-3.3-70b-versatile"
$env:LLM_TIMEOUT_SECONDS = "8.0"
$env:ENVIRONMENT = "development"
```

Check health from a second PowerShell window:

```powershell
$health = Invoke-RestMethod http://127.0.0.1:8000/health
if ($health.status -ne "ok") { throw "Health check failed" }
$health | ConvertTo-Json -Compress
```

Expected response: `{"status":"ok"}`.

Stop the local server with `Ctrl+C`.

## Tests

```powershell
python -m pytest -q
```

The sample-case test runs all ten reference tickets offline and writes
`outputs/sample_outputs.json`.

## Docker

Build the image:

```powershell
docker build --tag queuestorm-investigator:local .
```

Run it in the foreground with the safe, key-free example environment:

```powershell
docker run --name queuestorm-investigator `
    --publish 8000:8000 `
    --env-file .env.example `
    queuestorm-investigator:local
```

From another PowerShell window, validate the HTTP endpoint:

```powershell
$health = Invoke-RestMethod http://127.0.0.1:8000/health
if ($health.status -ne "ok") { throw "Container health check failed" }
$health | ConvertTo-Json -Compress
```

Expected response: `{"status":"ok"}`. Docker also runs a health check against this
endpoint. To inspect it:

```powershell
docker inspect --format='{{.State.Health.Status}}' queuestorm-investigator
```

To run with an API key, create a private env file that is not checked in, set
`LLM_API_KEY` and `LLM_MODEL_ID`, then pass that file with `--env-file`. Never bake a
key into the Dockerfile or image. Stop the foreground container with `Ctrl+C`.
Remove its stopped container before the next run:

```powershell
docker rm queuestorm-investigator
```

## Troubleshooting

### Port 8000 is already in use

For Docker, map a different host port and query that port:

```powershell
docker run --rm --publish 8001:8000 --env-file .env.example queuestorm-investigator:local
Invoke-RestMethod http://127.0.0.1:8001/health
```

For local development, stop the other process or run Uvicorn with `--port 8001`.

### Container exits or health stays unhealthy

Inspect startup output and the health state:

```powershell
docker logs queuestorm-investigator
docker inspect --format='{{.State.Health.Status}}' queuestorm-investigator
```

Rebuild after code or dependency changes:

```powershell
docker build --no-cache --tag queuestorm-investigator:local .
```

### LLM analysis is unavailable

The service falls back locally when credentials or a model ID are absent, or the
provider times out, is unreachable, or returns invalid JSON. Verify the process
environment (or the private Docker env file) has `LLM_API_KEY` and `LLM_MODEL_ID`.
Do not print or paste the API key into logs or issue reports. Health does not depend
on the LLM provider.

### Request validation errors

- `400`: malformed JSON or missing `ticket_id` / `complaint`.
- `422`: empty complaint, field type mismatch, or invalid enum / payload.

Check the request shape against `app/schemas.py` and the sample pack in
`docs/SUST_Preli_Sample_Cases.json`.