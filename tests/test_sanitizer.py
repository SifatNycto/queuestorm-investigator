import pytest

from app.schemas import (
    AnalyzeTicketResponse,
    CaseType,
    Department,
    EvidenceVerdict,
    Severity,
)
from app.services.sanitizer import sanitize_customer_reply, sanitize_response


def _response(**updates: object) -> AnalyzeTicketResponse:
    data: dict[str, object] = {
        "ticket_id": "TKT-123",
        "relevant_transaction_id": None,
        "evidence_verdict": EvidenceVerdict.CONSISTENT,
        "case_type": CaseType.OTHER,
        "severity": Severity.LOW,
        "department": Department.CUSTOMER_SUPPORT,
        "agent_summary": "Customer needs help.",
        "recommended_next_action": "Review the case.",
        "customer_reply": "We will review your concern.",
        "human_review_required": False,
    }
    data.update(updates)
    return AnalyzeTicketResponse.model_validate(data)


@pytest.mark.parametrize(
    ("unsafe_reply", "unsafe_phrase"),
    [
        ("Please send your OTP and password to us.", "send your otp"),
        ("Please verify your OTP with us.", "verify your otp"),
        ("What is your PIN?", "what is your pin"),
        ("আপনার ওটিপি দিন এবং পিন লিখুন।", "ওটিপি দিন"),
        ("Provide your full card number and CVV.", "full card number"),
    ],
)
def test_credential_requests_are_replaced(
    unsafe_reply: str,
    unsafe_phrase: str,
) -> None:
    sanitized = sanitize_customer_reply(unsafe_reply)

    assert unsafe_phrase not in sanitized.lower()
    assert "official" in sanitized.lower() or "অফিসিয়াল" in sanitized


@pytest.mark.parametrize(
    ("unsafe_reply", "safe_phrase"),
    [
        (
            "We will refund your money today.",
            "Any eligible amount will be returned through official channels.",
        ),
        (
            "Your transaction will be reversed.",
            "Any eligible amount will be returned through official channels.",
        ),
        (
            "আপনার টাকা ফেরত দেওয়া হবে।",
            "যোগ্য কোনো অর্থ থাকলে তা অফিসিয়াল চ্যানেলের মাধ্যমে ফেরত দেওয়া হবে।",
        ),
        (
            "আপনার লেনদেন রিভার্স করে দেওয়া হবে।",
            "যোগ্য কোনো অর্থ থাকলে তা অফিসিয়াল চ্যানেলের মাধ্যমে ফেরত দেওয়া হবে।",
        ),
    ],
)
def test_unconditional_refund_promises_become_conditional(
    unsafe_reply: str,
    safe_phrase: str,
) -> None:
    sanitized = sanitize_customer_reply(unsafe_reply)

    assert sanitized == safe_phrase


def test_unauthorized_urls_and_phone_contacts_are_removed() -> None:
    sanitized = sanitize_customer_reply(
        "Contact the merchant at +8801712345678 or visit https://outside.example."
    )

    assert "01712345678" not in sanitized
    assert "outside.example" not in sanitized
    assert sanitized == "Please use official support channels."


def test_transaction_ids_and_dates_are_not_treated_as_phone_numbers() -> None:
    reply = "Transaction TXN-12345678 from 2026-04-14 is under review."

    assert sanitize_customer_reply(reply) == reply


def test_direct_third_party_contact_instructions_are_replaced() -> None:
    sanitized = sanitize_customer_reply("Please contact the recipient for help.")

    assert sanitized == "Please use official support channels."


@pytest.mark.parametrize(
    "updates",
    [
        {"case_type": CaseType.WRONG_TRANSFER},
        {"case_type": CaseType.DUPLICATE_PAYMENT},
        {"case_type": CaseType.PHISHING_OR_SOCIAL_ENGINEERING},
        {"department": Department.DISPUTE_RESOLUTION},
        {"evidence_verdict": EvidenceVerdict.INCONSISTENT},
        {"severity": Severity.CRITICAL},
        {"severity": Severity.HIGH},
    ],
)
def test_high_risk_cases_require_human_review(updates: dict[str, object]) -> None:
    sanitized = sanitize_response(_response(**updates))

    assert sanitized.human_review_required is True


def test_low_risk_case_does_not_gain_unnecessary_review() -> None:
    sanitized = sanitize_response(_response())

    assert sanitized.human_review_required is False