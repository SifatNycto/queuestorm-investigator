import re
from typing import Any

from app.schemas import (
    AnalyzeTicketResponse,
    CaseType,
    Department,
    EvidenceVerdict,
    Severity,
)

_CREDENTIAL = (
    r"(?:one[- ]time password|otp|pin|password|passcode|cvv|"
    r"full card number|card number|ওটিপি|পিন|পাসওয়ার্ড|পাসওয়ার্ড|কার্ড নম্বর)"
)
_ENGLISH_REQUEST = re.compile(
    rf"\b(?:share|send|provide|tell|enter|submit|give|disclose|text|"
    rf"reply\s+with|type|confirm|verify|ask\s+for|request|reveal|what(?:'s|\s+is)|"
    rf"we\s+need|i\s+need|you\s+must\s+provide)"
    rf"\b.{{0,70}}\b{_CREDENTIAL}\b"
    rf"|\b{_CREDENTIAL}\b.{{0,70}}\b(?:to\s+us|with\s+us|please\s+send|please\s+share)\b",
    re.IGNORECASE,
)
_SAFE_ENGLISH_WARNING = re.compile(
    rf"\b(?:do\s+not|don't|never|must\s+not|should\s+not)\s+"
    rf"(?:share|send|provide|tell|give|disclose)\b.{{0,70}}\b{_CREDENTIAL}\b",
    re.IGNORECASE,
)
_BENGALI_REQUEST = re.compile(
    rf"{_CREDENTIAL}.{{0,35}}(?:দিন|পাঠান|বলুন|জানান|লিখুন|শেয়ার করুন|শেয়ার করুন|দিতে হবে)"
    rf"|(?:দিন|পাঠান|বলুন|জানান|লিখুন|শেয়ার করুন|শেয়ার করুন|দিতে হবে).{{0,35}}{_CREDENTIAL}",
    re.IGNORECASE,
)
_REFUND_GUARANTEE = re.compile(
    r"\b(?:we(?:'ll| will)\s+(?:refund|reverse|return)|"
    r"(?:your\s+)?(?:refund|money|amount|payment|transaction|charge|balance)"
    r"\s+will\s+be\s+"
    r"(?:refunded|returned|reversed)|you(?:'ll| will)\s+get\s+"
    r"(?:your\s+)?money\s+back|refund\s+is\s+guaranteed|"
    r"we\s+guarantee\s+(?:a\s+)?refund)\b"
    r"|টাকা\s+ফেরত\s+(?:দেওয়া|দেয়া|দেওয়া)\s+হবে"
    r"|(?:আপনি|তুমি)\s+টাকা\s+ফেরত\s+পাবেন"
    r"|রিফান্ড\s+করে\s+দেব"
    r"|(?:টাকা|অর্থ|লেনদেন|পেমেন্ট).{0,25}(?:রিভার্স|ফেরত|উল্টে).{0,30}"
    r"(?:হবে|দেওয়া হবে|দেয়া হবে|করে দেব)"
    r"|রিভার্স(?:\s+করে)?\s+(?:দেওয়া|দেয়া)\s+হবে",
    re.IGNORECASE,
)
_ACCOUNT_UNBLOCK_PROMISE = re.compile(
    r"\b(?:your\s+)?account\s+will\s+be\s+unblocked\b"
    r"|(?:আপনার\s+)?অ্যাকাউন্ট\s+খুলে\s+দেওয়া\s+হবে",
    re.IGNORECASE,
)
_SAFE_REFUND_PHRASE = re.compile(
    r"any eligible amount will be returned through official channels"
    r"|যোগ্য কোনো অর্থ থাকলে তা অফিসিয়াল চ্যানেলের মাধ্যমে ফেরত দেওয়া হবে",
    re.IGNORECASE,
)
_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>()]+", re.IGNORECASE)
_PHONE = re.compile(r"(?<![\w-])\+?\d[\d\s().-]{6,}\d(?![\w-])")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_EXTERNAL_CONTACT = re.compile(
    r"\b(?:whatsapp|telegram|signal|wechat|imo)\b|হোয়াটসঅ্যাপ|হোয়াটসঅ্যাপ|টেলিগ্রাম",
    re.IGNORECASE,
)
_CONTACT_INSTRUCTION = re.compile(
    r"\b(?:contact|call|text|message|reach|email)\b.{0,45}"
    r"\b(?:merchant|seller|recipient|caller|number|person|third[- ]party|outside|external)\b"
    r"|(?:যোগাযোগ|কল|মেসেজ).{0,35}(?:বিক্রেতা|প্রাপক|নম্বর|ব্যক্তি)",
    re.IGNORECASE,
)
_BENGALI = re.compile(r"[\u0980-\u09ff]")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?।])\s+")


def sanitize_customer_reply(reply: str) -> str:
    sentences = _SENTENCE_SPLIT.split(reply)
    safe_sentences: list[str] = []
    for sentence in sentences:
        sentence = _sanitize_credentials(sentence)
        sentence = _sanitize_refund_guarantee(sentence)
        sentence = _sanitize_contacts(sentence)
        if sentence:
            safe_sentences.append(sentence)
    return " ".join(safe_sentences).strip()


def sanitize_response(
    response: AnalyzeTicketResponse | dict[str, Any],
) -> AnalyzeTicketResponse:
    validated = (
        response
        if isinstance(response, AnalyzeTicketResponse)
        else AnalyzeTicketResponse.model_validate(response)
    )
    human_review_required = validated.human_review_required or (
        validated.case_type
        in {
            CaseType.WRONG_TRANSFER,
            CaseType.DUPLICATE_PAYMENT,
            CaseType.PHISHING_OR_SOCIAL_ENGINEERING,
        }
        or validated.department in {Department.DISPUTE_RESOLUTION, Department.FRAUD_RISK}
        or validated.evidence_verdict == EvidenceVerdict.INCONSISTENT
        or validated.severity in {Severity.HIGH, Severity.CRITICAL}
    )
    return validated.model_copy(
        update={
            "customer_reply": sanitize_customer_reply(validated.customer_reply),
            "human_review_required": human_review_required,
        }
    )


def _sanitize_credentials(sentence: str) -> str:
    sentence_without_safe_warning = _SAFE_ENGLISH_WARNING.sub("", sentence)
    requests_credentials = _ENGLISH_REQUEST.search(sentence_without_safe_warning) or (
        _BENGALI_REQUEST.search(sentence_without_safe_warning)
    )
    if not requests_credentials:
        return sentence
    if _BENGALI.search(sentence):
        return (
            "আপনার পিন বা ওটিপি কারও সঙ্গে শেয়ার করবেন না। "
            "সহায়তার জন্য শুধুমাত্র অফিসিয়াল চ্যানেল ব্যবহার করুন।"
        )
    return (
        "Please do not share your PIN or OTP with anyone. "
        "Use official support channels for assistance."
    )


def _sanitize_refund_guarantee(sentence: str) -> str:
    if _ACCOUNT_UNBLOCK_PROMISE.search(sentence):
        if _BENGALI.search(sentence):
            return "অ্যাকাউন্ট সংক্রান্ত ব্যবস্থা কেবল অফিসিয়াল চ্যানেলে যাচাইয়ের পর নেওয়া হবে।"
        return "Any account action will be taken only after review through official channels."
    unsafe_text = _SAFE_REFUND_PHRASE.sub("", sentence)
    if not _REFUND_GUARANTEE.search(unsafe_text):
        return sentence
    if _BENGALI.search(sentence):
        return "যোগ্য কোনো অর্থ থাকলে তা অফিসিয়াল চ্যানেলের মাধ্যমে ফেরত দেওয়া হবে।"
    return "Any eligible amount will be returned through official channels."


def _sanitize_contacts(sentence: str) -> str:
    has_contact_data = bool(_URL.search(sentence) or _contains_phone_number(sentence))
    has_external_contact = bool(
        _EXTERNAL_CONTACT.search(sentence) or _CONTACT_INSTRUCTION.search(sentence)
    )
    if not has_contact_data and not has_external_contact:
        return sentence
    if _BENGALI.search(sentence):
        return "সহায়তার জন্য শুধুমাত্র অফিসিয়াল চ্যানেল ব্যবহার করুন।"
    return "Please use official support channels."


def _contains_phone_number(sentence: str) -> bool:
    return any(
        not _ISO_DATE.fullmatch(match.group())
        for match in _PHONE.finditer(sentence)
    )