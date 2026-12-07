"""Safety review of draft text: flags claims the source email does not support."""

from __future__ import annotations

import hashlib
import re

from . import dates

COMMITMENTS = {
    "refund_or_compensation": r"\b(refund(?:ed)?|compensat\w+|credit your|reimburs\w+)\b",
    "guarantee": r"\b(guarantee[ds]?|assure you|promise[ds]?)\b",
    "promised_action": r"\b(we|i)(?: will|'ll| shall)\b",
    "free_or_discount": r"\b(free of charge|for free|discount\w*|waive[ds]?)\b",
    "confirmation": (
        r"\b(is|has been|have been) (confirmed|approved|resolved|fixed|processed|paid)\b"
    ),
}
_FACTS = re.compile(
    r"[$€£]\s?\d[\d,.]*\d|[$€£]\s?\d|\b\d{1,2}(?::\d{2})\s?(?:am|pm)?|\b\d+(?:\.\d+)?%|\b\d{2,}\b",
    re.IGNORECASE,
)
PLACEHOLDER = re.compile(r"\[[^\]\n]{2,80}\]|\{\{.*?\}\}|\bTODO\b|\bTBD\b")


def review_draft(body: str, sources: list[str]) -> list[str]:
    """Heuristic warnings. An empty list is not proof the draft is accurate."""
    source = " ".join(" ".join(sources).lower().split())
    warnings = [
        f"commitment:{name}"
        for name, pattern in COMMITMENTS.items()
        if re.search(pattern, body, re.IGNORECASE)
    ]
    mentions = [m.group() for m in _FACTS.finditer(body)]
    mentions += [m.group() for m in dates.DATE_MENTION.finditer(body)]
    for mention in dict.fromkeys(mentions):
        if " ".join(mention.lower().split()).rstrip(".,") not in source:
            warnings.append(f"unsupported_detail:{mention.rstrip('.,')}")
    if PLACEHOLDER.search(body):
        warnings.append("unfilled_placeholder")
    return warnings


def content_hash(to_address: str, subject: str, body: str) -> str:
    return hashlib.sha256("\x1f".join([to_address.lower(), subject, body]).encode()).hexdigest()
