"""Deterministic deadline phrase detection. Phrases are resolved against the sent date."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_M = "|".join(MONTHS)
_W = "|".join(WEEKDAYS)
_DATE = (
    rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|(?:{_M})\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?|"
    rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_M})(?:\s+\d{{4}})?|(?:next\s+)?(?:{_W})|tomorrow|today|"
    r"end of (?:the )?(?:day|week|month))"
)
DEADLINE = re.compile(
    rf"\b(?:(?:by|before|no later than|due(?: on| by)?|deadline(?: is|:)?|until)\s+{_DATE}"
    r"|within\s+\d{1,3}\s+(?:hours?|days?))\b",
    re.IGNORECASE,
)
DATE_MENTION = re.compile(rf"\b{_DATE}\b", re.IGNORECASE)


def resolve(phrase: str, reference: datetime) -> datetime | None:
    """Due time (17:00 in the sender's offset) or None when the phrase is invalid."""
    text = phrase.lower()
    end = reference.replace(hour=17, minute=0, second=0, microsecond=0)
    within = re.search(r"within\s+(\d+)\s+(hour|day)", text)
    if within:
        amount = int(within[1])
        return reference + timedelta(**{f"{within[2]}s": amount})
    try:
        iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
        if iso:
            return end.replace(year=int(iso[1]), month=int(iso[2]), day=int(iso[3]))
        md = re.search(rf"({_M})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?", text)
        dm = re.search(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({_M})(?:\s+(\d{{4}}))?", text)
        if md or dm:
            month, day, year = (md[1], md[2], md[3]) if md else (dm[2], dm[1], dm[3])
            month_no = MONTHS.index(month) + 1
            result = end.replace(year=int(year or end.year), month=month_no, day=int(day))
            if not year and result.date() < reference.date():
                result = result.replace(year=result.year + 1)
            return result
    except ValueError:
        return None
    if "tomorrow" in text:
        return end + timedelta(days=1)
    if "today" in text or re.search(r"end of (the )?day", text):
        return end
    if re.search(r"end of (the )?week", text):
        return end + timedelta(days=(4 - end.weekday()) % 7)
    if re.search(r"end of (the )?month", text):
        first_next = (end.replace(day=1) + timedelta(days=32)).replace(day=1)
        return first_next - timedelta(days=1)
    for index, name in enumerate(WEEKDAYS):
        if name in text:
            return end + timedelta(days=(index - end.weekday()) % 7 or 7)
    return None
