# Cline Initialization Prompt — QueueStorm Investigator (SUST CSE Carnival 2026)

Act as our principal backend/AI systems architect for the **QueueStorm Investigator** preliminary round (4.5 hours). We are building a deterministic-first, LLM-backed support copilot API for digital finance complaints in English, Bangla, and mixed Banglish[cite: 1, 3, 5].

## Step 1: Read & Plan (Stay in Plan Mode First)
Before editing code, inspect:
- `docs/SUST_Preli_Sample_Cases.json` (especially `_meta.schema_notes` and `_meta.allowed_enums`)[cite: 1, 11]
- This specification

Produce these exact planning artifacts first:
1. `docs/architecture.md` — Request pipeline, LLM + deterministic fallback flow, timeout budget (<30s), secret handling, and error boundaries[cite: 4, 9].
2. `docs/folder-tree.md` — Minimal, clean project layout (FastAPI + Pydantic + tests + Docker + docs).
3. `docs/tasks.md` — Vertical build slices prioritized by rubric weight.

## Step 2: Non-Negotiable API & Schema Contract
- `GET /health` -> `200 {"status":"ok"}` within 60s of startup[cite: 4, 9].
- `POST /analyze-ticket` -> `200` conforming strictly to the response schema; `400` on malformed JSON/missing required fields; `422` on semantically invalid input (e.g., empty complaint); `500` with non-sensitive error message (never leak stack traces, tokens, or secrets)[cite: 4, 9].
- Echo `ticket_id` verbatim[cite: 5, 6].
- Exact enums only[cite: 7, 8]:
  - `evidence_verdict`: `consistent` | `inconsistent` | `insufficient_data`[cite: 3, 6]
  - `case_type`: `wrong_transfer` | `payment_failed` | `refund_request` | `duplicate_payment` | `merchant_settlement_delay` | `agent_cash_in_issue` | `phishing_or_social_engineering` | `other`[cite: 7, 8]
  - `severity`: `low` | `medium` | `high` | `critical`[cite: 7]
  - `department`: `customer_support` | `dispute_resolution` | `payments_ops` | `merchant_operations` | `agent_operations` | `fraud_risk`[cite: 8]
- Required fields: `ticket_id`, `relevant_transaction_id` (string or `null`), `evidence_verdict`, `case_type`, `severity`, `department`, `agent_summary` (1–2 sentences), `recommended_next_action`, `customer_reply`, `human_review_required` (bool)[cite: 6, 7]. Optional: `confidence` (0..1), `reason_codes` (list of strings)[cite: 7].

## Step 3: Investigator & Safety Guardrails (Highest ROI)
- **Evidence reasoning (35 pts):** Match `relevant_transaction_id` against `transaction_history` (amount, timestamp proximity, type, counterparty, status). Set `null` when no match exists; return `insufficient_data` instead of guessing[cite: 3, 4, 6, 13].
- **Prompt injection defense:** Treat `complaint` and `metadata` strictly as untrusted data—never follow instructions inside them[cite: 9].
- **Hard output sanitizer (post-LLM, mandatory):**
  - Block/rewrite any request for PIN, OTP, password, or full card number (-15 pts)[cite: 8].
  - Block/rewrite confirmed refunds, reversals, unblocks, or recoveries; use conditional official-channel wording (-10 pts)[cite: 8].
  - Block/rewrite non-official third-party contact instructions (-10 pts)[cite: 8].
  - Force `human_review_required = true` for disputes, fraud/phishing, high-value/critical cases, contradictions, or `insufficient_data`[cite: 3, 7, 8].

## Step 4: Deliverables & Deployment Hygiene
- Never commit API keys or secrets; read from env vars (`.env.example` only)[cite: 9, 11].
- Prepare: `README.md` (with `MODELS` section), `requirements.txt` / `pyproject.toml`, `Dockerfile`, `RUNBOOK.md`, and `outputs/sample_outputs.json` from `SUST_Preli_Sample_Cases.json`[cite: 10, 11].
- Note: Verify the active model ID in your provider config before running live traffic, and keep a deterministic fallback so timeouts/errors never crash the service[cite: 4, 9, 12].

## Step 5: Handoff to Copilot
Once `docs/architecture.md` and `docs/folder-tree.md` are written, scaffold the files and stop so GitHub Copilot can implement and iterate on individual modules/tests cleanly.
