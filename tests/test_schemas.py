import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.schemas import (
    AnalyzeTicketRequest,
    AnalyzeTicketResponse,
    CaseType,
    Department,
    EvidenceVerdict,
    Severity,
)


def test_request_requires_ticket_id_and_non_empty_complaint() -> None:
    with pytest.raises(ValidationError):
        AnalyzeTicketRequest(complaint="A payment failed.")
    with pytest.raises(ValidationError):
        AnalyzeTicketRequest(ticket_id="TKT-123", complaint=" \t ")


def test_request_accepts_optional_fields_and_rejects_invalid_enum() -> None:
    request = AnalyzeTicketRequest(
        ticket_id="TKT-123",
        complaint="A payment failed.",
        language="bn",
        transaction_history=[
            {
                "transaction_id": "TXN-1",
                "timestamp": "2026-04-14T14:08:22Z",
                "type": "payment",
                "amount": 500,
                "counterparty": "merchant-1",
                "status": "completed",
            }
        ],
    )

    assert request.language.value == "bn"
    assert request.transaction_history[0].transaction_id == "TXN-1"
    with pytest.raises(ValidationError):
        AnalyzeTicketRequest(
            ticket_id="TKT-123",
            complaint="A payment failed.",
            language="fr",
        )


def test_response_requires_all_contract_fields_and_allows_null_transaction_id() -> None:
    response_data = {
        "ticket_id": "TKT-123",
        "relevant_transaction_id": None,
        "evidence_verdict": "insufficient_data",
        "case_type": "other",
        "severity": "low",
        "department": "customer_support",
        "agent_summary": "Insufficient transaction details.",
        "recommended_next_action": "Request more details.",
        "customer_reply": "Please provide more information through official support.",
        "human_review_required": False,
    }
    response = AnalyzeTicketResponse(**response_data)

    assert response.relevant_transaction_id is None
    with pytest.raises(ValidationError):
        AnalyzeTicketResponse(
            **{
                key: value
                for key, value in response_data.items()
                if key != "relevant_transaction_id"
            }
        )
    with pytest.raises(ValidationError):
        AnalyzeTicketResponse(**{**response_data, "evidence_verdict": "unknown"})


def test_contract_enum_values_match_sample_pack() -> None:
    assert [value.value for value in EvidenceVerdict] == [
        "consistent",
        "inconsistent",
        "insufficient_data",
    ]
    assert [value.value for value in CaseType] == [
        "wrong_transfer",
        "payment_failed",
        "refund_request",
        "duplicate_payment",
        "merchant_settlement_delay",
        "agent_cash_in_issue",
        "phishing_or_social_engineering",
        "other",
    ]
    assert [value.value for value in Severity] == [
        "low",
        "medium",
        "high",
        "critical",
    ]
    assert [value.value for value in Department] == [
        "customer_support",
        "dispute_resolution",
        "payments_ops",
        "merchant_operations",
        "agent_operations",
        "fraud_risk",
    ]


def test_sample_pack_inputs_and_outputs_match_contract_models() -> None:
    sample_path = Path(__file__).parents[1] / "docs" / "SUST_Preli_Sample_Cases.json"
    sample_pack = json.loads(sample_path.read_text(encoding="utf-8"))

    for case in sample_pack["cases"]:
        AnalyzeTicketRequest.model_validate(case["input"])
        AnalyzeTicketResponse.model_validate(case["expected_output"])


def test_settings_are_loaded_from_named_environment_variables(monkeypatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "unit-test-key")
    monkeypatch.setenv("LLM_MODEL_ID", "unit-test-model")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "3.5")
    monkeypatch.setenv("ENVIRONMENT", "test")

    settings = Settings()

    assert settings.llm_api_key == "unit-test-key"
    assert settings.llm_model_id == "unit-test-model"
    assert settings.llm_timeout_seconds == 3.5
    assert settings.environment == "test"