import re
from typing import Any

from app.schemas import (
    AnalyzeTicketRequest,
    AnalyzeTicketResponse,
    CaseType,
    Department,
    EvidenceVerdict,
    Language,
    Severity,
    TransactionType,
)
from app.services.preprocessor import EvidenceAnalysis, preprocess_ticket
from app.services.sanitizer import sanitize_response

_PHISHING_PATTERN = re.compile(
    r"\b(?:otp|one[- ]time password|pin|password|phish(?:ing)?|scam|"
    r"account will be blocked|someone called asking)\b|ওটিপি|পিন|প্রতারণা|"
    r"অ্যাকাউন্ট.*বন্ধ",
    re.IGNORECASE,
)
_DUPLICATE_PATTERN = re.compile(
    r"\b(?:twice|two times|duplicate|double charge|deducted twice|paid twice)\b"
    r"|দুইবার|দুবার|একই\s+(?:লেনদেন|পেমেন্ট)",
    re.IGNORECASE,
)
_SETTLEMENT_PATTERN = re.compile(
    r"\b(?:settlement|settled|sales.*not.*account)\b|সেটেলমেন্ট",
    re.IGNORECASE,
)
_CASH_IN_PATTERN = re.compile(
    r"\bcash[\s-]?in\b|এজেন্ট.*ক্যাশ ইন|ক্যাশ ইন",
    re.IGNORECASE,
)
_WRONG_TRANSFER_PATTERN = re.compile(
    r"\bwrong\s+(?:number|person|recipient|account)\b"
    r"|\b(?:sent|transferred)\s+.{0,40}\bby mistake\b"
    r"|ভুল\s*(?:নম্বর|ব্যক্তি|প্রাপক)",
    re.IGNORECASE,
)
_TRANSFER_PATTERN = re.compile(
    r"\b(?:sent|send|transfer|transferred)\b|পাঠিয়েছি|পাঠিয়েছি",
    re.IGNORECASE,
)
_NOT_RECEIVED_PATTERN = re.compile(
    r"\b(?:didn't|did not|hasn't|has not)\s+(?:get|received|arrived)\b"
    r"|\bnot\s+received\b|পাইনি|পায়নি|পায়নি|আসেনি",
    re.IGNORECASE,
)
_PAYMENT_FAILURE_PATTERN = re.compile(
    r"\b(?:failed|failure|declined|unsuccessful)\b|ব্যর্থ|বিফল",
    re.IGNORECASE,
)
_REFUND_PATTERN = re.compile(
    r"\brefund\b|\bmoney back\b|রিফান্ড|টাকা ফেরত",
    re.IGNORECASE,
)
_BENGALI_PATTERN = re.compile(r"[\u0980-\u09ff]")


def analyze_ticket_fallback(
    ticket: AnalyzeTicketRequest | dict[str, Any],
    evidence: EvidenceAnalysis | None = None,
) -> AnalyzeTicketResponse:
    request = (
        ticket
        if isinstance(ticket, AnalyzeTicketRequest)
        else AnalyzeTicketRequest.model_validate(ticket)
    )
    complaint = request.complaint
    evidence = evidence or preprocess_ticket(request)
    case_type = _classify_case(complaint, evidence)
    severity, department = _route_case(case_type, evidence)
    in_bengali = request.language == Language.BN or bool(_BENGALI_PATTERN.search(complaint))

    response = AnalyzeTicketResponse(
        ticket_id=request.ticket_id,
        relevant_transaction_id=evidence.relevant_transaction_id,
        evidence_verdict=evidence.evidence_verdict,
        case_type=case_type,
        severity=severity,
        department=department,
        agent_summary=_build_summary(case_type, evidence),
        recommended_next_action=_next_action(case_type, in_bengali),
        customer_reply=_customer_reply(case_type, in_bengali),
        human_review_required=False,
        confidence=0.9 if evidence.transaction is not None else 0.4,
        reason_codes=list(dict.fromkeys((case_type.value, *evidence.reason_codes))),
    )
    return sanitize_response(response)


def _classify_case(complaint: str, evidence: EvidenceAnalysis) -> CaseType:
    if _PHISHING_PATTERN.search(complaint):
        return CaseType.PHISHING_OR_SOCIAL_ENGINEERING
    if evidence.is_duplicate_payment or _DUPLICATE_PATTERN.search(complaint):
        return CaseType.DUPLICATE_PAYMENT
    if (
        _SETTLEMENT_PATTERN.search(complaint)
        or (
            evidence.transaction is not None
            and evidence.transaction.type == TransactionType.SETTLEMENT
        )
    ):
        return CaseType.MERCHANT_SETTLEMENT_DELAY
    if (
        _CASH_IN_PATTERN.search(complaint)
        or (
            evidence.transaction is not None
            and evidence.transaction.type == TransactionType.CASH_IN
        )
    ):
        return CaseType.AGENT_CASH_IN_ISSUE
    if _WRONG_TRANSFER_PATTERN.search(complaint) or (
        _TRANSFER_PATTERN.search(complaint) and _NOT_RECEIVED_PATTERN.search(complaint)
    ):
        return CaseType.WRONG_TRANSFER
    if _PAYMENT_FAILURE_PATTERN.search(complaint):
        return CaseType.PAYMENT_FAILED
    if _REFUND_PATTERN.search(complaint):
        return CaseType.REFUND_REQUEST
    return CaseType.OTHER


def _route_case(
    case_type: CaseType,
    evidence: EvidenceAnalysis,
) -> tuple[Severity, Department]:
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return Severity.CRITICAL, Department.FRAUD_RISK
    if case_type == CaseType.WRONG_TRANSFER:
        severity = (
            Severity.MEDIUM
            if evidence.evidence_verdict == EvidenceVerdict.INSUFFICIENT_DATA
            or evidence.contradiction_detected
            else Severity.HIGH
        )
        return severity, Department.DISPUTE_RESOLUTION
    if case_type == CaseType.DUPLICATE_PAYMENT:
        return Severity.HIGH, Department.PAYMENTS_OPS
    if case_type == CaseType.PAYMENT_FAILED:
        return Severity.HIGH, Department.PAYMENTS_OPS
    if case_type == CaseType.AGENT_CASH_IN_ISSUE:
        return Severity.HIGH, Department.AGENT_OPERATIONS
    if case_type == CaseType.MERCHANT_SETTLEMENT_DELAY:
        return Severity.MEDIUM, Department.MERCHANT_OPERATIONS
    if case_type == CaseType.REFUND_REQUEST:
        return Severity.LOW, Department.CUSTOMER_SUPPORT
    return Severity.LOW, Department.CUSTOMER_SUPPORT


def _build_summary(case_type: CaseType, evidence: EvidenceAnalysis) -> str:
    label = case_type.value.replace("_", " ")
    if evidence.transaction is None:
        return (
            f"Customer reports {label}; transaction evidence is insufficient "
            "to identify a match."
        )
    transaction = evidence.transaction
    return (
        f"Customer reports {label}; transaction {transaction.transaction_id} "
        f"is {transaction.status.value} for {transaction.amount:g}."
    )


def _next_action(case_type: CaseType, in_bengali: bool) -> str:
    if in_bengali:
        if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
            return "নিরাপত্তা ঝুঁকিটি পর্যালোচনা করুন এবং অফিসিয়াল চ্যানেলে অনুসরণ করুন।"
        if case_type == CaseType.WRONG_TRANSFER:
            return "প্রয়োজনীয় তথ্য যাচাই করে নীতিমালা অনুযায়ী অভিযোগটি পর্যালোচনা করুন।"
        return "লেনদেনের তথ্য যাচাই করে অফিসিয়াল প্রক্রিয়া অনুসরণ করুন।"
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return "Review the reported security risk and follow up through official channels."
    if case_type == CaseType.WRONG_TRANSFER:
        return "Verify the transaction details and review the dispute under policy."
    return "Review the transaction details and follow the applicable official process."


def _customer_reply(case_type: CaseType, in_bengali: bool) -> str:
    if in_bengali:
        if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
            return (
                "সতর্ক থাকার জন্য ধন্যবাদ। আপনার পিন বা ওটিপি কারও সঙ্গে শেয়ার করবেন না। "
                "সহায়তার জন্য শুধুমাত্র অফিসিয়াল চ্যানেল ব্যবহার করুন।"
            )
        if case_type in {
            CaseType.WRONG_TRANSFER,
            CaseType.PAYMENT_FAILED,
            CaseType.DUPLICATE_PAYMENT,
        }:
            return (
                "আমরা বিষয়টি পর্যালোচনা করছি। যোগ্য কোনো অর্থ থাকলে তা অফিসিয়াল "
                "চ্যানেলের মাধ্যমে ফেরত দেওয়া হবে। অনুগ্রহ করে পিন বা ওটিপি শেয়ার করবেন না।"
            )
        return "আপনার উদ্বেগটি নথিভুক্ত করা হয়েছে। অনুগ্রহ করে পিন বা ওটিপি শেয়ার করবেন না।"
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return (
            "Thank you for being cautious. Please do not share your PIN or OTP with anyone. "
            "Use official support channels for assistance."
        )
    if case_type in {
        CaseType.WRONG_TRANSFER,
        CaseType.PAYMENT_FAILED,
        CaseType.DUPLICATE_PAYMENT,
    }:
        return (
            "We are reviewing the transaction. Any eligible amount will be returned "
            "through official channels. Please do not share your PIN or OTP with anyone."
        )
    return (
        "We have noted your concern and will review the available details. "
        "Please use official support channels and do not share your PIN or OTP."
    )