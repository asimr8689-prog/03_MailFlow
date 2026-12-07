"""Plain dataclass domain records. Repositories persist these as-is."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class Category(StrEnum):
    INQUIRY = "inquiry"
    SUPPORT = "support"
    SALES = "sales"
    COMPLAINT = "complaint"
    INVOICE = "invoice"
    MEETING = "meeting"
    SPAM = "spam"
    OTHER = "other"


class Priority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class Tone(StrEnum):
    PROFESSIONAL = "professional"
    FRIENDLY = "friendly"
    CONCISE = "concise"
    FORMAL = "formal"


class EmailStatus(StrEnum):
    RECEIVED = "received"
    PROCESSED = "processed"
    REPLIED = "replied"
    FAILED = "failed"


class DraftStatus(StrEnum):
    PENDING = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    SENDING = "sending"
    SENT = "sent"
    SEND_UNCERTAIN = "send_uncertain"


class FollowUpStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid.uuid4().hex


@dataclass(kw_only=True)
class Record:
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    version: int = 1


@dataclass(kw_only=True)
class Email(Record):
    dedupe_key: str
    message_id: str
    thread_id: str
    sender: str
    sender_name: str = ""
    recipients: list = field(default_factory=list)
    subject: str = ""
    body: str = ""
    attachments: list = field(default_factory=list)  # metadata dicts only
    flags: list = field(default_factory=list)  # safety findings from ingestion
    sent_at: datetime
    received_at: datetime = field(default_factory=utcnow)
    source: str = "api"
    status: str = EmailStatus.RECEIVED
    queue: str = ""
    needs_human: bool = False
    human_reasons: list = field(default_factory=list)
    escalated: bool = False
    processing_ms: float | None = None


@dataclass(kw_only=True)
class Analysis(Record):
    email_id: str
    category: str
    priority: str
    sentiment: str
    intent: str
    confidence: float
    summary: str
    entities: list = field(default_factory=list)  # {type, value}
    tasks: list = field(default_factory=list)  # {description}
    deadlines: list = field(default_factory=list)  # {phrase, due_at|None}
    meeting: dict | None = None  # {evidence, when_phrase|None}
    provider: str = "mock"
    model: str = "mock-rules-v1"
    is_mock: bool = True
    fallback_reason: str = ""


@dataclass(kw_only=True)
class Draft(Record):
    email_id: str
    to_address: str
    subject: str
    body: str
    tone: str
    status: str = DraftStatus.PENDING
    warnings: list = field(default_factory=list)
    provider: str = "mock"
    model: str = "mock-rules-v1"
    is_mock: bool = True
    edited: bool = False
    approved_by: str = ""
    approved_hash: str = ""
    decided_at: datetime | None = None
    decision_note: str = ""


@dataclass(kw_only=True)
class SendRecord(Record):
    draft_id: str
    email_id: str
    fingerprint: str
    status: str = "sending"  # sending | sent | failed | uncertain
    transport: str = "dry-run"
    external_id: str = ""
    error: str = ""
    sent_at: datetime | None = None


@dataclass(kw_only=True)
class FollowUp(Record):
    email_id: str
    dedupe_key: str
    kind: str  # reply_needed | task | deadline | meeting
    title: str
    due_at: datetime
    status: str = FollowUpStatus.PENDING
    reminded_at: datetime | None = None
    completed_at: datetime | None = None


@dataclass(kw_only=True)
class Notification(Record):
    dedupe_key: str
    channel: str
    subject: str
    email_id: str = ""
    status: str = "pending"  # pending | delivered | failed


@dataclass(kw_only=True)
class AuditEvent(Record):
    actor: str
    action: str
    entity_type: str
    entity_id: str
    details: dict = field(default_factory=dict)


@dataclass(kw_only=True)
class AIUsage(Record):
    operation: str  # analyze | draft
    provider: str
    model: str
    is_mock: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    success: bool = True


# Uniqueness rules, mirrored by the SQL migration (checked by tests).
UNIQUE = {
    Email: ("dedupe_key",),
    Analysis: ("email_id",),
    SendRecord: ("draft_id", "email_id", "fingerprint"),
    FollowUp: ("dedupe_key",),
    Notification: ("dedupe_key",),
}

TABLES = {
    Email: "emails",
    Analysis: "analyses",
    Draft: "drafts",
    SendRecord: "send_records",
    FollowUp: "follow_ups",
    Notification: "notifications",
    AuditEvent: "audit_events",
    AIUsage: "ai_usage",
}
