"""LLM provider interface and the grounding checks applied to every provider's output."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

from .. import dates
from ..models import Category, Email, Priority

SENTIMENTS = ("positive", "neutral", "negative")


@dataclass
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None


@dataclass
class AnalysisResult:
    category: str
    priority: str
    sentiment: str
    intent: str
    confidence: float
    summary: str
    entities: list = field(default_factory=list)
    tasks: list = field(default_factory=list)
    deadlines: list = field(default_factory=list)
    meeting: dict | None = None
    provider: str = "mock"
    model: str = "mock-rules-v1"
    is_mock: bool = True
    fallback_reason: str = ""
    usage: Usage = field(default_factory=Usage)


@dataclass
class DraftRequest:
    email: Email
    tone: str
    category: str
    history: list = field(default_factory=list)  # earlier Emails, same sender and thread
    signature: str = "The Support Team"


@dataclass
class DraftResult:
    body: str
    provider: str = "mock"
    model: str = "mock-rules-v1"
    is_mock: bool = True
    fallback_reason: str = ""
    usage: Usage = field(default_factory=Usage)


class AIProvider(Protocol):
    name: str

    def analyze(self, email: Email) -> AnalysisResult: ...
    def draft_reply(self, request: DraftRequest) -> DraftResult: ...


def _squash(text: str) -> str:
    return " ".join(text.lower().split())


def ground(result: AnalysisResult, email: Email) -> AnalysisResult:
    """Drop anything extracted that is not literally in the email. Dates are re-derived here."""
    source = _squash(f"{email.sender_name} {email.sender} {email.subject}\n{email.body}")

    def present(value) -> bool:
        return isinstance(value, str) and bool(value.strip()) and _squash(value) in source

    if result.category not in set(Category):
        result.category = Category.OTHER
    if result.priority not in set(Priority):
        result.priority = Priority.NORMAL
    if result.sentiment not in SENTIMENTS:
        result.sentiment = "neutral"
    result.confidence = min(max(float(result.confidence), 0.0), 1.0)
    result.entities = [
        {"type": str(e.get("type", "other"))[:40], "value": e["value"]}
        for e in result.entities
        if isinstance(e, dict) and present(e.get("value"))
    ]
    result.tasks = [
        {"description": t["description"]}
        for t in result.tasks
        if isinstance(t, dict) and present(t.get("description"))
    ]
    deadlines = []
    for item in result.deadlines:
        if isinstance(item, dict) and present(item.get("phrase")):
            due = dates.resolve(item["phrase"], email.sent_at)
            deadlines.append({"phrase": item["phrase"], "due_at": due.isoformat() if due else None})
    result.deadlines = deadlines
    meeting = result.meeting
    if isinstance(meeting, dict) and present(meeting.get("evidence")):
        when = meeting.get("when_phrase")
        result.meeting = {
            "evidence": meeting["evidence"],
            "when_phrase": when if present(when) else None,
        }
    else:
        result.meeting = None
    result.summary = " ".join(str(result.summary).split())[:600]
    result.intent = re.sub(r"[^a-z_ ]", "", str(result.intent).lower())[:60] or "unknown"
    return result
