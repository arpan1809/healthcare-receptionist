"""Sanitize LLM-provided dates/times before database queries."""

import re
from datetime import date, datetime, timedelta

_INVALID_DATE_TOKENS = {
    "unknown",
    "tbd",
    "n/a",
    "na",
    "none",
    "not provided",
    "not sure",
    "asap",
    "as soon as possible",
    "soon",
    "any",
    "flexible",
}

_INVALID_FIELD_TOKENS = _INVALID_DATE_TOKENS | {
    "caller",
    "patient",
    "user",
    "unsure",
}

_TIME_ALIASES = {
    "morning": "09:00",
    "afternoon": "14:00",
    "evening": "16:00",
    "noon": "12:00",
    "midday": "12:00",
}


def is_valid_field(raw: str | None) -> bool:
    value = (raw or "").strip().lower()
    return bool(value) and value not in _INVALID_FIELD_TOKENS


def extract_date_time_from_speech(text: str) -> tuple[str, str]:
    """Pull date and time from natural speech like '28 july 10 am'."""
    lowered = (text or "").lower()
    slot_date = ""
    slot_time = ""

    date_match = re.search(
        r"(\d{1,2})(?:st|nd|rd|th)?\s+(january|february|march|april|may|june|july|"
        r"august|september|october|november|december|jan|feb|mar|apr|may|jun|jul|"
        r"aug|sep|oct|nov|dec)",
        lowered,
    )
    if date_match:
        slot_date = sanitize_date(f"{date_match.group(1)} {date_match.group(2)}")

    if not slot_date:
        month_match = re.search(
            r"(january|february|march|april|may|june|july|august|september|"
            r"october|november|december|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
            r"\s+(\d{1,2})(?:st|nd|rd|th)?",
            lowered,
        )
        if month_match:
            slot_date = sanitize_date(f"{month_match.group(1)} {month_match.group(2)}")

    time_match = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", lowered)
    if time_match:
        hour = int(time_match.group(1)) % 12
        minute = int(time_match.group(2) or 0)
        if time_match.group(3) == "pm":
            hour += 12
        slot_time = f"{hour:02d}:{minute:02d}"

    return slot_date or "", slot_time or ""


def sanitize_date(raw: str | None, fallback: date | None = None) -> str | None:
    """Return YYYY-MM-DD or None if the value is not usable."""
    value = (raw or "").strip().lower()
    if not value or value in _INVALID_DATE_TOKENS:
        return (fallback or (date.today() + timedelta(days=1))).isoformat()

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            datetime.strptime(value, "%Y-%m-%d")
            return value
        except ValueError:
            pass

    # 28 july / 28 July 2026
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", value, flags=re.I)
    for fmt in ("%d %B %Y", "%d %b %Y", "%d %B", "%d %b"):
        try:
            parsed = datetime.strptime(cleaned.title(), fmt)
            if fmt in ("%d %B", "%d %b"):
                year = date.today().year
                candidate = parsed.replace(year=year).date()
                if candidate < date.today():
                    candidate = candidate.replace(year=year + 1)
                return candidate.isoformat()
            return parsed.date().isoformat()
        except ValueError:
            continue

    # October 22 / October 22nd / 22 Oct 2026
    for fmt in ("%B %d %Y", "%B %d, %Y", "%b %d %Y", "%b %d, %Y", "%d %B %Y"):
        cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", value, flags=re.I)
        try:
            return datetime.strptime(cleaned.title(), fmt).date().isoformat()
        except ValueError:
            continue

    # Month day only -> assume current or next year
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", value, flags=re.I)
    for fmt in ("%B %d", "%b %d"):
        try:
            parsed = datetime.strptime(cleaned.title(), fmt)
            year = date.today().year
            candidate = parsed.replace(year=year).date()
            if candidate < date.today():
                candidate = candidate.replace(year=year + 1)
            return candidate.isoformat()
        except ValueError:
            continue

    return (fallback or (date.today() + timedelta(days=1))).isoformat()


def sanitize_time(raw: str | None) -> str:
    """Return HH:MM 24h or empty string to mean 'next available'."""
    value = (raw or "").strip().lower()
    if not value or value in _INVALID_DATE_TOKENS:
        return ""

    if value in _TIME_ALIASES:
        return _TIME_ALIASES[value]

    match = re.fullmatch(r"(\d{1,2}):(\d{2})", value)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"

    match = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", value)
    if match:
        hour = int(match.group(1)) % 12
        minute = int(match.group(2) or 0)
        if match.group(3) == "pm":
            hour += 12
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"

    match = re.fullmatch(r"(\d{1,2}):(\d{2})\s*(am|pm)", value)
    if match:
        hour = int(match.group(1)) % 12
        minute = int(match.group(2))
        if match.group(3) == "pm":
            hour += 12
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"

    match = re.fullmatch(r"(\d{1,2})\s*(am|pm)", value)
    if match:
        hour = int(match.group(1)) % 12
        if match.group(2) == "pm":
            hour += 12
        return f"{hour:02d}:00"

    if "morning" in value:
        return "09:00"
    if "afternoon" in value:
        return "14:00"

    return ""
