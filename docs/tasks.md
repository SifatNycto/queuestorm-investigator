# Tasks & Implementation Roadmap — QueueStorm Investigator

Prioritized for maximum point accumulation and penalty avoidance within a 4.5-hour hackathon window.

---

## Rubric Weight & ROI Focus

| Category | Hackathon Value / Impact | Risk / Penalty | Priority |
| :--- | :--- | :--- | :--- |
| **Evidence Reasoning** | **35 Points** (Core evaluation) | Incorrect match or guessing on ambiguous data | **P0** |
| **Output Sanitizer** | Critical (Negative rubric) | **-15 pts** (PIN/OTP), **-10 pts** (Refund promise), **-10 pts** (3rd party) | **P0** |
| **API Contract & Schema** | Pass / Fail Gate | 400/422/500 errors disqualify endpoint | **P0** |
| **Deterministic Fallback** | Availability & Reliability | Timeouts (>30s) or unhandled exceptions fail tests | **P1** |
| **Multilingual (Bangla/Mixed)** | Evaluation Coverage | Failure to handle native Bangla complaints correctly | **P1** |
| **Packaging & Documentation** | Evaluation & Compliance | Missing Dockerfile, RUNBOOK, or MODELS section | **P2** |

---

## 4.5-Hour Vertical Sprint Slices

### Slice 1: API Contract, Strict Enums & Error Boundaries (0:00 – 0:45) · [P0]
- [ ] Initialize `requirements.txt` (`fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `httpx`, `pytest`).
- [ ] Implement `app/schemas.py`:
  - Enforce exact string enums for `evidence_verdict`, `case_type`, `severity`, `department`, `language`, `channel`, `user_type`.
  - Validate required input fields (`ticket_id`, `complaint`) and required output fields.
- [ ] Implement `app/main.py` with:
  - `GET /health` -> `200 {"status": "ok"}`
  - `POST /analyze-ticket` stub
  - Custom error handlers: `400` on missing required JSON fields, `422` on empty complaint (`complaint.strip() == ""`), `500` sanitized without stack traces.
- [ ] Write `tests/test_health.py` and `tests/test_schemas.py`.

### Slice 2: Evidence Preprocessor & Deterministic Fallback Engine (0:45 – 1:30) · [P0 / 35 pts]
- [ ] Implement `app/services/preprocessor.py`:
  - Multilingual number/amount extraction (English and Bengali numerals: ০-৯).
  - Transaction matcher: score candidates by amount, time proximity, counterparty, and status.
  - Ambiguity resolver: if 2+ transactions match equally (Sample 08), set `relevant_transaction_id = null` and verdict to `insufficient_data`.
  - Contradiction detector: repeated transfers to counterparty (Sample 02) -> set `evidence_verdict = inconsistent`.
  - Duplicate payment detector: identical payments within seconds (Sample 10) -> pick second transaction.
- [ ] Implement `app/services/fallback.py`:
  - Rule-based heuristic classifier producing 100% compliant `AnalyzeTicketResponse` outputs without external network dependencies.
- [ ] Write `tests/test_preprocessor.py`.

### Slice 3: Hard Post-LLM Safety Sanitizer (1:30 – 2:15) · [P0 / Penalty Shield]
- [ ] Implement `app/services/sanitizer.py`:
  - **Credential Scrubber (-15 pts guard):** Regex detector for `PIN`, `OTP`, `password`, `cvv`, `card number`, `পিন`, `ওটিপি`. Rewrites or appends standard warning: *"Please do not share your PIN or OTP with anyone."*
  - **Refund Guarantee Neutralizer (-10 pts guard):** Regex scanner for promises (*"we will refund"*, *"money will be reversed"*, *"টাকা ফেরত দেওয়া হবে"*). Rewrites to safe conditional phrasing: *"any eligible amount will be returned through official channels"*.
  - **Third-Party Contact Stripper (-10 pts guard):** Removes external unauthorized URLs or phone numbers.
  - **Escalation Rules:** Automatically enforces `human_review_required = True` when:
    - `case_type in ["wrong_transfer", "phishing_or_social_engineering"]`
    - `severity in ["high", "critical"]`
    - `evidence_verdict in ["inconsistent"]`
    - Transaction is pending with dispute.
- [ ] Write `tests/test_sanitizer.py` verifying all edge penalty triggers are neutralized.

### Slice 4: LLM Service & Prompt Injection Defense (2:15 – 3:15) · [P1]
- [ ] Implement `app/services/llm_service.py`:
  - Async HTTP client with strict 8.0-second timeout ceiling.
  - Context isolation: wrap `complaint` inside `<untrusted_complaint>` tags.
  - System prompt enforcing role preservation, exact enums, and native language reply mirroring (e.g., Bangla reply for Bangla complaint).
  - Exception & timeout catch: gracefully return `None` to trigger deterministic fallback.
- [ ] Implement `app/services/pipeline.py` uniting Preprocessor -> LLM -> Fallback -> Sanitizer.

### Slice 5: Sample Pack Validation & Output Artifact (3:15 – 4:00) · [P0]
- [ ] Implement `tests/test_sample_cases.py` loading all 10 sample cases from `docs/SUST_Preli_Sample_Cases.json`.
- [ ] Verify test results for each case against expected output:
  - SAMPLE-01: Wrong transfer matching TXN-9101, consistent.
  - SAMPLE-02: Established recipient contradiction, inconsistent.
  - SAMPLE-03: Failed recharge with balance deducted, safe customer reply.
  - SAMPLE-04: Merchant change of mind, no refund promise.
  - SAMPLE-05: Phishing OTP call, critical severity, null transaction.
  - SAMPLE-06: Vague complaint, insufficient data.
  - SAMPLE-07: Bangla cash-in pending, native Bangla response.
  - SAMPLE-08: Ambiguous transfer candidates, null transaction.
  - SAMPLE-09: Merchant settlement pending, merchant_operations route.
  - SAMPLE-10: Duplicate payment 12s apart, picks TXN-10002.
- [ ] Generate deliverable: `outputs/sample_outputs.json`.

### Slice 6: Packaging, Dockerfile & Operational Runbook (4:00 – 4:30) · [P2]
- [ ] Create `Dockerfile` (Python 3.11-slim, non-root user, healthcheck curl/python).
- [ ] Create `.env.example` documenting all configuration keys.
- [ ] Create `RUNBOOK.md` with operational triage, troubleshooting, and offline verification commands.
- [ ] Update `README.md` including the mandatory `MODELS` section.
- [ ] Final end-to-end verification via local test suite and container startup test.
