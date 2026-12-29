from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re

from app.schemas import (
    AnalyzeTicketRequest,
    EvidenceVerdict,
    Transaction,
    TransactionStatus,
    TransactionType,
)

_BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_NUMBER_PATTERN = re.compile(
    r"(?<!\w)(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?!\w)"
)
_REFERENCE_PATTERN = re.compile(r"\b(?:txn|tkt)[\s_-]*[a-z0-9]+\b", re.IGNORECASE)
_ISO_DATE_PATTERN = re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}(?:[T ][0-9:.+\-Z]+)?\b")
_CLOCK_PATTERN = re.compile(
    r"\b\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)\b"
    r"|\b(?:at|around)\s+\d{1,2}:\d{2}\b"
    r"|\b\d{1,2}:\d{2}\b",
    re.IGNORECASE,
)
_PHONE_DIGITS_PATTERN = re.compile(r"(?<!\w)\+?\d[\d\s().-]{6,}\d(?!\w)")
_DUPLICATE_PATTERN = re.compile(
    r"\b(?:twice|two\s+times|duplicate|duplicated|double\s+(?:charge|payment|deduction)|"
    r"deducted\s+twice|paid\s+twice|charged\s+twice)\b"
    r"|দুইবার|দুবার|একই\s+(?:লেনদেন|পেমেন্ট)",
    re.IGNORECASE,
)
_WRONG_TRANSFER_CLAIM = re.compile(
    r"\bwrong\s+(?:number|person|recipient|account|transfer)\b"
    r"|\b(?:sent|transferred)\s+.{0,40}\bby mistake\b"
    r"|ভুল\s*(?:নম্বর|ব্যক্তি|প্রাপক|অ্যাকাউন্ট|ট্রান্সফার)",
    re.IGNORECASE,
)
_STATUS_CUES: tuple[tuple[TransactionStatus, re.Pattern[str]], ...] = (
    (
        TransactionStatus.FAILED,
        re.compile(
            r"\b(?:failed|failure|declined|unsuccessful|didn't go through)\b|"
            r"ব্যর্থ|বিফল",
            re.IGNORECASE,
        ),
    ),
    (
        TransactionStatus.PENDING,
        re.compile(r"\bpending\b|\bprocessing\b|অপেক্ষমাণ|প্রক্রিয়াধীন|প্রক্রিয়াধীন", re.IGNORECASE),
    ),
    (
        TransactionStatus.REVERSED,
        re.compile(r"\breversed\b|\breversal completed\b|ফেরত এসেছে", re.IGNORECASE),
    ),
    (
        TransactionStatus.COMPLETED,
        re.compile(r"\bcompleted successfully\b|\bsuccessful transaction\b", re.IGNORECASE),
    ),
)


@dataclass(frozen=True)
class EvidenceAnalysis:
    relevant_transaction_id: str | None
    evidence_verdict: EvidenceVerdict
    transaction: Transaction | None
    reason_codes: tuple[str, ...] = ()
    is_duplicate_payment: bool = False
    contradiction_detected: bool = False


def normalize_numerals(text: str) -> str:
    return text.translate(_BENGALI_DIGITS)


def extract_amounts(text: str) -> list[Decimal]:
    normalized = normalize_numerals(text)
    normalized = _REFERENCE_PATTERN.sub(" ", normalized)
    normalized = _ISO_DATE_PATTERN.sub(" ", normalized)
    normalized = _CLOCK_PATTERN.sub(" ", normalized)
    normalized = _PHONE_DIGITS_PATTERN.sub(" ", normalized)

    amounts: list[Decimal] = []
    for match in _NUMBER_PATTERN.finditer(normalized):
        raw_amount = match.group().replace(",", "")
        if len(raw_amount.split(".", maxsplit=1)[0]) >= 8:
            continue
        try:
            amount = Decimal(raw_amount)
        except InvalidOperation:
            continue
        if amount not in amounts:
            amounts.append(amount)
    return amounts


def preprocess_ticket(
    ticket: AnalyzeTicketRequest,
) -> EvidenceAnalysis:
    transactions = ticket.transaction_history or []
    if not transactions:
        return EvidenceAnalysis(None, EvidenceVerdict.INSUFFICIENT_DATA, None)

    complaint = normalize_numerals(ticket.complaint)
    amounts = extract_amounts(ticket.complaint)
    complaint_times = _extract_times(complaint)
    requested_statuses = {
        status for status, pattern in _STATUS_CUES if pattern.search(complaint)
    }

    duplicate = _find_duplicate_payment(
        complaint,
        transactions,
        amounts,
        complaint_times,
    )
    if duplicate is not None:
        return EvidenceAnalysis(
            relevant_transaction_id=duplicate.transaction_id,
            evidence_verdict=EvidenceVerdict.CONSISTENT,
            transaction=duplicate,
            reason_codes=("transaction_match", "duplicate_payment"),
            is_duplicate_payment=True,
        )

    transaction_id_match = [
        transaction
        for transaction in transactions
        if re.search(
            rf"(?<![A-Za-z0-9]){re.escape(transaction.transaction_id)}(?![A-Za-z0-9])",
            complaint,
            re.IGNORECASE,
        )
    ]
    if transaction_id_match:
        candidates = transaction_id_match
    else:
        candidates = transactions
        if amounts:
            amount_matches = [
                transaction
                for transaction in candidates
                if _transaction_amount(transaction) in amounts
            ]
            if not amount_matches:
                return EvidenceAnalysis(
                    None,
                    EvidenceVerdict.INSUFFICIENT_DATA,
                    None,
                )
            candidates = amount_matches

    scored: list[tuple[int, Transaction, tuple[str, ...]]] = []
    complaint_counterparty_numbers = _extract_phone_numbers(complaint)
    for transaction in candidates:
        score, reasons = _score_transaction(
            transaction,
            complaint,
            amounts,
            complaint_times,
            requested_statuses,
            complaint_counterparty_numbers,
        )
        if score > 0:
            scored.append((score, transaction, reasons))

    if not scored:
        return EvidenceAnalysis(None, EvidenceVerdict.INSUFFICIENT_DATA, None)

    scored.sort(key=lambda result: result[0], reverse=True)
    highest_score = scored[0][0]
    best_matches = [item for item in scored if item[0] == highest_score]
    if len(best_matches) != 1:
        return EvidenceAnalysis(None, EvidenceVerdict.INSUFFICIENT_DATA, None)

    _, selected, match_reasons = best_matches[0]
    repeated_recipient = bool(
        _WRONG_TRANSFER_CLAIM.search(complaint)
        and _has_repeated_recipient_history(selected, transactions)
    )
    status_conflict = bool(
        requested_statuses and selected.status not in requested_statuses
    )
    contradiction = repeated_recipient or status_conflict
    reasons = list(match_reasons)
    if repeated_recipient:
        reasons.append("repeated_recipient_history")
    if status_conflict:
        reasons.append("status_conflict")

    return EvidenceAnalysis(
        relevant_transaction_id=selected.transaction_id,
        evidence_verdict=(
            EvidenceVerdict.INCONSISTENT
            if contradiction
            else EvidenceVerdict.CONSISTENT
        ),
        transaction=selected,
        reason_codes=tuple(dict.fromkeys(reasons)),
        contradiction_detected=contradiction,
    )


def _transaction_amount(transaction: Transaction) -> Decimal:
    return Decimal(str(transaction.amount))


def _score_transaction(
    transaction: Transaction,
    complaint: str,
    amounts: list[Decimal],
    complaint_times: list[int],
    requested_statuses: set[TransactionStatus],
    complaint_counterparty_numbers: set[str],
) -> tuple[int, tuple[str, ...]]:
    score = 0
    reasons: list[str] = []
    if _transaction_amount(transaction) in amounts:
        score += 10
        reasons.append("amount_match")

    transaction_counterparty = transaction.counterparty.casefold()
    if transaction_counterparty and transaction_counterparty in complaint.casefold():
        score += 8
        reasons.append("counterparty_match")
    elif _canonical_phone(transaction.counterparty) in complaint_counterparty_numbers:
        score += 8
        reasons.append("counterparty_match")

    transaction_minutes = _timestamp_minutes(transaction.timestamp)
    if transaction_minutes is not None and complaint_times:
        differences = [
            min(abs(transaction_minutes - minute), 1440 - abs(transaction_minutes - minute))
            for minute in complaint_times
        ]
        closest = min(differences)
        if closest <= 180:
            score += max(1, 5 - closest // 45)
            reasons.append("time_match")

    if requested_statuses:
        if transaction.status in requested_statuses:
            score += 4
            reasons.append("status_match")
        else:
            score -= 2

    if _transaction_type_matches(transaction.type, complaint):
        score += 1
        reasons.append("transaction_type_match")

    if transaction.transaction_id.casefold() in complaint.casefold():
        score += 100
        reasons.append("transaction_id_match")

    return score, tuple(reasons)


def _extract_times(text: str) -> list[int]:
    times: list[int] = []
    for match in _CLOCK_PATTERN.finditer(text):
        value = match.group().lower().replace(".", "")
        time_match = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", value)
        if time_match is None:
            continue
        hour = int(time_match.group(1))
        minute = int(time_match.group(2) or 0)
        meridiem = time_match.group(3)
        if meridiem:
            if not 1 <= hour <= 12 or minute > 59:
                continue
            hour = hour % 12 + (12 if meridiem == "pm" else 0)
        elif hour > 23 or minute > 59:
            continue
        minute_of_day = hour * 60 + minute
        if minute_of_day not in times:
            times.append(minute_of_day)
    return times


def _timestamp_minutes(timestamp: str) -> int | None:
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.hour * 60 + parsed.minute


def _extract_phone_numbers(text: str) -> set[str]:
    return {
        canonical
        for match in _PHONE_DIGITS_PATTERN.finditer(text)
        if (canonical := _canonical_phone(match.group()))
    }


def _canonical_phone(value: str) -> str:
    digits = normalize_numerals(value)
    digits = re.sub(r"\D", "", digits)
    if digits.startswith("880") and len(digits) == 13:
        return "0" + digits[3:]
    return digits


def _transaction_type_matches(transaction_type: TransactionType, complaint: str) -> bool:
    patterns = {
        TransactionType.TRANSFER: r"\b(?:send|sent|transfer|transferred)\b|ট্রান্সফার|পাঠিয়েছি|পাঠিয়েছি",
        TransactionType.PAYMENT: r"\b(?:pay|paid|payment|bill|recharge)\b|পেমেন্ট|বিল|রিচার্জ",
        TransactionType.CASH_IN: r"\bcash[\s-]?in\b|ক্যাশ ইন|ক্যাশ-ইন",
        TransactionType.CASH_OUT: r"\bcash[\s-]?out\b|ক্যাশ আউট|ক্যাশ-আউট",
        TransactionType.SETTLEMENT: r"\bsettlement\b|\bsettled\b|সেটেলমেন্ট",
        TransactionType.REFUND: r"\brefund\b|\brefunded\b|রিফান্ড",
    }
    return bool(re.search(patterns[transaction_type], complaint, re.IGNORECASE))


def _find_duplicate_payment(
    complaint: str,
    transactions: list[Transaction],
    amounts: list[Decimal],
    complaint_times: list[int],
) -> Transaction | None:
    if not _DUPLICATE_PATTERN.search(complaint):
        return None

    duplicate_candidates: dict[str, tuple[Transaction, int]] = {}
    for index, first in enumerate(transactions):
        if (
            first.type != TransactionType.PAYMENT
            or first.status != TransactionStatus.COMPLETED
        ):
            continue
        first_timestamp = _parse_timestamp(first.timestamp)
        if first_timestamp is None:
            continue
        for other in transactions[index + 1 :]:
            if (
                other.status != TransactionStatus.COMPLETED
                or other.type != first.type
                or other.amount != first.amount
                or other.counterparty.casefold() != first.counterparty.casefold()
            ):
                continue
            other_timestamp = _parse_timestamp(other.timestamp)
            if other_timestamp is None:
                continue
            elapsed = (other_timestamp - first_timestamp).total_seconds()
            if elapsed == 0 or abs(elapsed) > 60:
                continue
            later = other if elapsed > 0 else first
            if amounts and _transaction_amount(later) not in amounts:
                continue
            later_minutes = _timestamp_minutes(later.timestamp)
            if later_minutes is None:
                continue
            if complaint_times:
                time_score = max(
                    (
                        max(
                            0,
                            5
                            - min(
                                abs(later_minutes - minute),
                                1440 - abs(later_minutes - minute),
                            )
                            // 45,
                        )
                        for minute in complaint_times
                    ),
                    default=0,
                )
            else:
                time_score = 0
            duplicate_candidates[later.transaction_id] = (later, time_score)

    if not duplicate_candidates:
        return None
    best_score = max(score for _, score in duplicate_candidates.values())
    best = [
        transaction
        for transaction, score in duplicate_candidates.values()
        if score == best_score
    ]
    return best[0] if len(best) == 1 else None


def _parse_timestamp(timestamp: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _has_repeated_recipient_history(
    selected: Transaction,
    transactions: list[Transaction],
) -> bool:
    if (
        selected.type != TransactionType.TRANSFER
        or selected.status != TransactionStatus.COMPLETED
    ):
        return False
    selected_time = _parse_timestamp(selected.timestamp)
    previous_transfers = 0
    for transaction in transactions:
        if (
            transaction.transaction_id == selected.transaction_id
            or transaction.type != TransactionType.TRANSFER
            or transaction.status != TransactionStatus.COMPLETED
            or transaction.counterparty.casefold() != selected.counterparty.casefold()
        ):
            continue
        transaction_time = _parse_timestamp(transaction.timestamp)
        if selected_time is not None and transaction_time is not None:
            if transaction_time > selected_time:
                continue
            if selected_time - transaction_time > timedelta(days=30):
                continue
        previous_transfers += 1
    return previous_transfers >= 2