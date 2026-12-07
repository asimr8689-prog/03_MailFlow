"""Request bodies. Needs only Pydantic."""

from __future__ import annotations

from datetime import datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from ..core import security as sec
from ..core.models import Tone


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AttachmentIn(Strict):
    filename: str = Field(max_length=255)
    content_type: str = Field(max_length=200)
    size: int = Field(ge=0)


class EmailIn(Strict):
    sender: str = Field(max_length=254)
    sender_name: str = Field("", max_length=200)
    recipients: list[str] = Field(min_length=1, max_length=sec.MAX_RECIPIENTS)
    subject: str = Field("", max_length=2000)
    body: str = Field("", max_length=500_000)
    html_body: str = Field("", max_length=1_000_000)
    message_id: str = Field("", max_length=500)
    thread_id: str = Field("", max_length=500)
    sent_at: datetime | None = None
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=sec.MAX_ATTACHMENTS)


class DraftCreate(Strict):
    tone: Tone = Tone.PROFESSIONAL


class Versioned(Strict):
    version: int = Field(ge=1, description="Draft version the caller reviewed")


class DraftEdit(Versioned):
    subject: str | None = Field(None, max_length=500)
    body: str | None = Field(None, max_length=50_000)


class DraftApprove(Versioned):
    acknowledge_warnings: bool = False


class DraftDecision(Versioned):
    reason: str = Field("", max_length=1000)


class SendResolution(Strict):
    delivered: bool


class FollowUpCreate(Strict):
    email_id: str
    title: str = Field(min_length=1, max_length=300)
    due_at: AwareDatetime
