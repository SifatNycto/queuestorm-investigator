import json
from decimal import Decimal
from pathlib import Path

from app.schemas import (
    AnalyzeTicketRequest,
    CaseType,
    EvidenceVerdict,
)
from app.services.fallback import analyze_ticket_fallback
from app.services.preprocessor import extract_amounts, preprocess_ticket


_SAMPLE_PACK = json.loads(
    (Path(__file__).parents[1] / "docs" / "SUST_Preli_Sample_Cases.json").read_text(
        encoding="utf-8"
    )
)


def _sample(sample_id: str) -> AnalyzeTicketRequest:
    case = next(case for case in _SAMPLE_PACK["cases"] if case["id"] == sample_id)
    return AnalyzeTicketRequest.model_validate(case["input"])


def test_extract_amounts_supports_bengali_digits_and_ignores_phone_numbers() -> None:
    amounts = extract_amounts("আমি ৫,০০০ টাকা পাঠিয়েছি; নম্বর 01712345678, TXN-9001।")

    assert amounts == [Decimal("5000")]


def test_preprocessor_matches_amount_and_approximate_time() -> None:
    result = preprocess_ticket(_sample("SAMPLE-01"))

    assert result.relevant_transaction_id == "TXN-9101"
    assert result.evidence_verdict == EvidenceVerdict.CONSISTENT
    assert "time_match" in result.reason_codes


def test_preprocessor_flags_repeated_recipient_as_inconsistent() -> None:
    result = preprocess_ticket(_sample("SAMPLE-02"))

    assert result.relevant_transaction_id == "TXN-9202"
    assert result.evidence_verdict == EvidenceVerdict.INCONSISTENT
    assert result.contradiction_detected is True
    assert "repeated_recipient_history" in result.reason_codes


def test_repeated_recipient_history_is_not_a_contradiction_without_wrong_transfer_claim() -> None:
    ticket_data = _sample("SAMPLE-02").model_dump()
    ticket_data["complaint"] = "I sent 2000 to a recipient."
    ticket = AnalyzeTicketRequest.model_validate(ticket_data)

    result = preprocess_ticket(ticket)

    assert result.relevant_transaction_id == "TXN-9202"
    assert result.evidence_verdict == EvidenceVerdict.CONSISTENT
    assert result.contradiction_detected is False


def test_preprocessor_does_not_guess_between_equal_candidates() -> None:
    result = preprocess_ticket(_sample("SAMPLE-08"))

    assert result.relevant_transaction_id is None
    assert result.evidence_verdict == EvidenceVerdict.INSUFFICIENT_DATA


def test_preprocessor_uses_timestamp_and_counterparty_to_resolve_amount_ties() -> None:
    sample = _sample("SAMPLE-08")
    by_time = preprocess_ticket(
        sample.model_copy(
            update={"complaint": "I sent 1000 around 11:20 yesterday."}
        )
    )
    by_counterparty = preprocess_ticket(
        sample.model_copy(
            update={"complaint": "I sent 1000 to +8801812334455 yesterday."}
        )
    )

    assert by_time.relevant_transaction_id == "TXN-9801"
    assert "time_match" in by_time.reason_codes
    assert by_counterparty.relevant_transaction_id == "TXN-9802"
    assert "counterparty_match" in by_counterparty.reason_codes


def test_preprocessor_selects_later_duplicate_payment() -> None:
    result = preprocess_ticket(_sample("SAMPLE-10"))

    assert result.relevant_transaction_id == "TXN-10002"
    assert result.evidence_verdict == EvidenceVerdict.CONSISTENT
    assert result.is_duplicate_payment is True


def test_duplicate_selection_uses_timestamp_not_input_order() -> None:
    ticket = AnalyzeTicketRequest.model_validate(
        {
            "ticket_id": "TKT-DUP",
            "complaint": "I paid 850 twice.",
            "transaction_history": [
                {
                    "transaction_id": "TXN-LATER",
                    "timestamp": "2026-04-14T08:15:42Z",
                    "type": "payment",
                    "amount": 850,
                    "counterparty": "BILLER-DESCO",
                    "status": "completed",
                },
                {
                    "transaction_id": "TXN-EARLIER",
                    "timestamp": "2026-04-14T08:15:30Z",
                    "type": "payment",
                    "amount": 850,
                    "counterparty": "BILLER-DESCO",
                    "status": "completed",
                },
            ],
        }
    )

    assert preprocess_ticket(ticket).relevant_transaction_id == "TXN-LATER"


def test_duplicate_payment_detection_does_not_apply_to_transfers() -> None:
    ticket_data = _sample("SAMPLE-10").model_dump()
    for transaction in ticket_data["transaction_history"]:
        transaction["type"] = "transfer"
    ticket = AnalyzeTicketRequest.model_validate(ticket_data)

    result = preprocess_ticket(ticket)

    assert result.is_duplicate_payment is False


def test_preprocessor_uses_explicit_failed_status_to_match_transaction() -> None:
    result = preprocess_ticket(_sample("SAMPLE-03"))

    assert result.relevant_transaction_id == "TXN-9301"
    assert result.evidence_verdict == EvidenceVerdict.CONSISTENT
    assert "status_match" in result.reason_codes


def test_explicit_status_breaks_an_amount_match_tie() -> None:
    ticket_data = _sample("SAMPLE-03").model_dump()
    ticket_data["transaction_history"] = [
        {
            "transaction_id": "TXN-FAILED",
            "timestamp": "2026-04-14T16:00:00Z",
            "type": "payment",
            "amount": 1200,
            "counterparty": "MERCHANT-MOBILE-OP",
            "status": "failed",
        },
        {
            "transaction_id": "TXN-COMPLETED",
            "timestamp": "2026-04-14T16:01:00Z",
            "type": "payment",
            "amount": 1200,
            "counterparty": "MERCHANT-MOBILE-OP",
            "status": "completed",
        },
    ]
    ticket = AnalyzeTicketRequest.model_validate(ticket_data)

    result = preprocess_ticket(ticket)

    assert result.relevant_transaction_id == "TXN-FAILED"
    assert "status_match" in result.reason_codes


def test_fallback_returns_valid_offline_response_for_phishing_report() -> None:
    response = analyze_ticket_fallback(_sample("SAMPLE-05"))

    assert response.ticket_id == "TKT-005"
    assert response.case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING
    assert response.relevant_transaction_id is None
    assert response.human_review_required is True
    assert "do not share" in response.customer_reply.lower()