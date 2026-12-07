"""Application service: the only entry point used by the API, worker and demo."""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import analytics, drafting, parsing
from .ai import AIProvider, DraftRequest, MockProvider
from .errors import (
    ConflictError,
    DuplicateError,
    MailFlowError,
    PermissionDenied,
    ProviderError,
    SendNotAttempted,
    SendUncertain,
    ValidationError,
)
from .models import (
    AIUsage,
    Analysis,
    AuditEvent,
    Category,
    Draft,
    DraftStatus,
    Email,
    EmailStatus,
    FollowUp,
    FollowUpStatus,
    Notification,
    Priority,
    SendRecord,
    Tone,
    utcnow,
)
from .repository import Repository
from .rules import RuleEngine
from .security import SYSTEM, Principal, assert_header_safe, redact, redact_data, strip_unsafe
from .sending import DryRunSender, Notifier, OutboundMessage, Sender

log = logging.getLogger("mailflow")


@dataclass
class FollowUpPolicy:
    reply_hours: dict = field(
        default_factory=lambda: {"urgent": 2, "high": 8, "normal": 24, "low": 72}
    )
    escalate_unanswered_after_hours: float = 48
    deadline_lead_hours: float = 24


@dataclass
class IngestResult:
    email: Email
    duplicate: bool = False


class MailFlowService:
    def __init__(
        self,
        repo: Repository,
        rules: RuleEngine,
        provider: AIProvider | None = None,
        sender: Sender | None = None,
        notifiers: dict[str, Notifier] | None = None,
        policy: FollowUpPolicy | None = None,
        clock: Callable[[], datetime] = utcnow,
        sending_enabled: bool = False,
        signature: str = "The Support Team",
        fallback_to_mock: bool = True,
    ) -> None:
        self.repo, self.rules = repo, rules
        self.provider = provider or MockProvider()
        self.sender = sender or DryRunSender()
        self.notifiers = notifiers or {}
        self.policy = policy or FollowUpPolicy()
        self.clock = clock
        self.sending_enabled = sending_enabled
        self.signature = signature
        self.fallback_to_mock = fallback_to_mock

    # ---------- helpers ----------
    def _audit(self, who: Principal, action: str, obj, **details) -> None:
        self.repo.add(
            AuditEvent(
                actor=who.name,
                action=action,
                entity_type=type(obj).__name__,
                entity_id=obj.id,
                details=redact_data(details),
                created_at=self.clock(),
            )
        )

    def _add_once(self, record) -> bool:
        try:
            self.repo.add(record)
            return True
        except DuplicateError:
            return False

    def _call_ai(self, operation: str, method: str, argument):
        try:
            result = getattr(self.provider, method)(argument)
        except ProviderError as exc:
            self.repo.add(
                AIUsage(
                    operation=operation,
                    provider=self.provider.name,
                    model=getattr(self.provider, "model", ""),
                    is_mock=False,
                    success=False,
                    created_at=self.clock(),
                )
            )
            if not self.fallback_to_mock:
                raise
            result = getattr(MockProvider(), method)(argument)
            result.fallback_reason = redact(str(exc))
        self.repo.add(
            AIUsage(
                operation=operation,
                provider=result.provider,
                model=result.model,
                is_mock=result.is_mock,
                input_tokens=result.usage.input_tokens,
                output_tokens=result.usage.output_tokens,
                estimated_cost_usd=result.usage.estimated_cost_usd,
                created_at=self.clock(),
            )
        )
        return result

    def _notify(self, channel: str, key: str, subject: str, email_id: str) -> None:
        note = Notification(
            dedupe_key=f"{channel}:{key}",
            channel=channel,
            subject=subject,
            email_id=email_id,
            created_at=self.clock(),
        )
        if not self._add_once(note):
            return
        self.repo.commit()  # claim first so a failed commit cannot cause a repeat
        adapter = self.notifiers.get(channel)
        try:
            if adapter is None:
                raise LookupError("no adapter configured")
            adapter.notify(subject, email_id)
            note.status = "delivered"
        except Exception as exc:  # a broken notifier must never break mail processing
            note.status = "failed"
            log.warning("notification failed channel=%s error=%s", channel, type(exc).__name__)
        self.repo.update(note)

    # ---------- ingestion and processing ----------
    def ingest(self, data: dict, who: Principal = SYSTEM, source: str = "api") -> IngestResult:
        who.require("ingest")
        email = parsing.normalize(data, source=source, now=self.clock())
        existing = self.repo.find(Email, dedupe_key=email.dedupe_key)
        if not existing:
            try:
                self.repo.add(email)
            except DuplicateError:
                existing = self.repo.find(Email, dedupe_key=email.dedupe_key)
        if existing:
            found = existing[0]
            if found.status != EmailStatus.FAILED:
                self._audit(who, "email.duplicate_ignored", found)
                self.repo.commit()
                return IngestResult(found, duplicate=True)
            email = found
        else:
            self._audit(who, "email.ingested", email, source=source, flags=email.flags)
            self.repo.commit()
        return IngestResult(self._process(email.id, who))

    def ingest_from(self, adapter, who: Principal = SYSTEM, limit: int = 50) -> dict:
        """One bad message never stops the batch."""
        summary = {"ingested": 0, "duplicates": 0, "errors": []}
        for index, message in enumerate(adapter.fetch(limit)):
            if "_error" in message:
                summary["errors"].append({"item": message.get("_ref"), "error": message["_error"]})
                continue
            try:
                result = self.ingest(message, who, source=adapter.name)
                summary["duplicates" if result.duplicate else "ingested"] += 1
            except PermissionDenied:
                raise
            except (MailFlowError, TypeError, ValueError, AttributeError) as exc:
                self.repo.rollback()
                summary["errors"].append({"item": index, "error": redact(str(exc))})
        return summary

    def _process(self, email_id: str, who: Principal) -> Email:
        started = time.perf_counter()
        try:
            email = self.repo.get(Email, email_id)
            found = self.repo.find(Analysis, email_id=email.id)
            if found:
                analysis = found[0]
            else:
                result = self._call_ai("analyze", "analyze", email)
                values = {k: v for k, v in vars(result).items() if k != "usage"}
                analysis = self.repo.add(
                    Analysis(email_id=email.id, created_at=self.clock(), **values)
                )
            decision = self.rules.evaluate(email, analysis)
            reasons = list(decision.reasons)
            if "blocked_attachment" in email.flags:
                reasons.append("blocked_attachment")
            if analysis.priority == Priority.URGENT:
                reasons.append("urgent_priority")
            if analysis.fallback_reason:
                reasons.append("ai_provider_fallback")
            email.queue = decision.queue
            email.human_reasons = list(dict.fromkeys(reasons))
            email.needs_human = bool(email.human_reasons) or decision.require_human
            email.escalated = decision.escalate

            if analysis.category != Category.SPAM:
                self._schedule(email, analysis, decision.follow_up_hours)
                if decision.draft_tone and not self.repo.find(Draft, email_id=email.id):
                    self._create_draft(email, analysis.category, decision.draft_tone, SYSTEM)
            email.status = EmailStatus.PROCESSED
            email.processing_ms = round((time.perf_counter() - started) * 1000, 3)
            self.repo.update(email)
            self._audit(
                who,
                "email.processed",
                email,
                category=analysis.category,
                priority=analysis.priority,
                queue=email.queue,
                rules=decision.matched,
                escalated=email.escalated,
                mock=analysis.is_mock,
            )
            self.repo.commit()
        except Exception:
            self.repo.rollback()
            failed = self.repo.get(Email, email_id)
            failed.status = EmailStatus.FAILED
            self.repo.update(failed)
            self._audit(who, "email.processing_failed", failed)
            self.repo.commit()
            raise
        channels = list(decision.notify)
        if email.escalated and not channels:
            channels = ["escalations"]
        for channel in channels:
            self._notify(
                channel, email.id, f"[{analysis.priority}] {email.queue}: {email.subject}", email.id
            )
        self.repo.commit()
        return email

    def reprocess(self, email_id: str, who: Principal) -> Email:
        """Recover an email whose processing failed or was interrupted."""
        who.require("ingest")
        email = self.repo.get(Email, email_id)
        if email.status not in (EmailStatus.FAILED, EmailStatus.RECEIVED):
            raise ConflictError(f"email is already {email.status}")
        return self._process(email_id, who)

    # ---------- drafts and approval ----------
    def _history(self, email: Email) -> list[Email]:
        """Same thread AND same sender, so one customer's mail never leaks into another's draft."""
        return [
            e
            for e in self.repo.find(Email, thread_id=email.thread_id)
            if e.id != email.id
            and e.sender.lower() == email.sender.lower()
            and e.sent_at <= email.sent_at
        ]

    def _create_draft(self, email: Email, category: str, tone: str, who: Principal) -> Draft:
        history = self._history(email)
        request = DraftRequest(email, Tone(tone), category, history, self.signature)
        result = self._call_ai("draft", "draft_reply", request)
        subject = (
            email.subject if email.subject.lower().startswith("re:") else f"Re: {email.subject}"
        )
        draft = Draft(
            email_id=email.id,
            to_address=email.sender,
            subject=subject.strip(),
            body=result.body,
            tone=tone,
            provider=result.provider,
            model=result.model,
            is_mock=result.is_mock,
            warnings=self._warnings(result.body, email, history),
            created_at=self.clock(),
        )
        self.repo.add(draft)
        self._audit(who, "draft.created", draft, tone=tone, mock=draft.is_mock)
        return draft

    def _warnings(self, body: str, email: Email, history: list[Email]) -> list[str]:
        sources = [f"{e.sender_name} {e.subject} {e.body}" for e in [email, *history]]
        return drafting.review_draft(body, [*sources, self.signature])

    def generate_draft(self, email_id: str, tone: str, who: Principal) -> Draft:
        who.require("draft")
        if tone not in set(Tone):
            raise ValidationError(f"tone must be one of {[t.value for t in Tone]}")
        email = self.repo.get(Email, email_id)
        found = self.repo.find(Analysis, email_id=email_id)
        if not found:
            raise ConflictError("email has not been analysed")
        if found[0].category == Category.SPAM:
            raise ConflictError("replies are not drafted for spam")
        draft = self._create_draft(email, found[0].category, tone, who)
        self.repo.commit()
        return draft

    def _open_draft(self, draft_id: str, version: int, allowed: set) -> Draft:
        draft = self.repo.get(Draft, draft_id)
        if draft.version != version:
            raise ConflictError("draft changed since you reviewed it; reload and retry")
        if draft.status not in allowed:
            raise ConflictError(f"not allowed while draft is '{draft.status}'")
        return draft

    def edit_draft(
        self,
        draft_id: str,
        version: int,
        who: Principal,
        body: str | None = None,
        subject: str | None = None,
    ) -> Draft:
        who.require("draft")
        draft = self._open_draft(
            draft_id, version, {DraftStatus.PENDING, DraftStatus.APPROVED, DraftStatus.REJECTED}
        )
        if body is not None:
            body = strip_unsafe(body.replace("\r\n", "\n")).strip()
            if not body or len(body) > 50_000:
                raise ValidationError("body must be between 1 and 50000 characters")
            draft.body = body
        if subject is not None:
            subject = assert_header_safe(subject, "subject")
            draft.subject = strip_unsafe(subject).strip()[:500]
        email = self.repo.get(Email, draft.email_id)
        draft.warnings = self._warnings(draft.body, email, self._history(email))
        draft.edited = True
        draft.status = DraftStatus.PENDING  # any edit voids an earlier approval
        draft.approved_by = draft.approved_hash = draft.decision_note = ""
        draft.decided_at = None
        self.repo.update(draft)
        self._audit(who, "draft.edited", draft, warnings=draft.warnings)
        self.repo.commit()
        return draft

    def approve_draft(
        self, draft_id: str, version: int, who: Principal, acknowledge_warnings: bool = False
    ) -> Draft:
        who.require("approve")
        draft = self._open_draft(draft_id, version, {DraftStatus.PENDING})
        if "unfilled_placeholder" in draft.warnings:
            raise ConflictError("fill in all placeholders before approval")
        if draft.warnings and not acknowledge_warnings:
            raise ConflictError(f"draft has warnings that must be acknowledged: {draft.warnings}")
        draft.status = DraftStatus.APPROVED
        draft.approved_by = who.name
        draft.approved_hash = drafting.content_hash(draft.to_address, draft.subject, draft.body)
        draft.decided_at = self.clock()
        self.repo.update(draft)
        self._audit(who, "draft.approved", draft, acknowledged=draft.warnings)
        self.repo.commit()
        return draft

    def reject_draft(self, draft_id: str, version: int, who: Principal, reason: str = "") -> Draft:
        who.require("approve")
        draft = self._open_draft(draft_id, version, {DraftStatus.PENDING, DraftStatus.APPROVED})
        return self._close(draft, DraftStatus.REJECTED, "draft.rejected", who, reason)

    def cancel_draft(self, draft_id: str, version: int, who: Principal, reason: str = "") -> Draft:
        who.require("draft")
        draft = self._open_draft(
            draft_id, version, {DraftStatus.PENDING, DraftStatus.APPROVED, DraftStatus.REJECTED}
        )
        return self._close(draft, DraftStatus.CANCELLED, "draft.cancelled", who, reason)

    def _close(self, draft, status, action, who, reason) -> Draft:
        draft.status = status
        draft.approved_by = draft.approved_hash = ""
        draft.decision_note = strip_unsafe(reason)[:1000]
        draft.decided_at = self.clock()
        self.repo.update(draft)
        self._audit(who, action, draft, reason=draft.decision_note)
        self.repo.commit()
        return draft

    # ---------- sending ----------
    def send_draft(self, draft_id: str, who: Principal) -> SendRecord:
        who.require("send")
        draft = self.repo.get(Draft, draft_id)
        if draft.status != DraftStatus.APPROVED:
            raise ConflictError(f"only approved drafts can be sent (status '{draft.status}')")
        expected = drafting.content_hash(draft.to_address, draft.subject, draft.body)
        if not draft.approved_by or draft.approved_hash != expected:
            raise ConflictError("draft content does not match what was approved")
        if self.sender.is_live and not self.sending_enabled:
            raise PermissionDenied("live sending is disabled (MAILFLOW_SENDING_ENABLED)")
        email = self.repo.get(Email, draft.email_id)
        if draft.to_address.lower() != email.sender.lower():
            raise ConflictError("recipient does not match the original sender")

        # Claim BEFORE sending and commit, so a crash or race cannot send twice.
        normalized = " ".join(draft.body.split())
        fingerprint = hashlib.sha256(
            "\x1f".join([draft.to_address.lower(), draft.subject, normalized]).encode()
        ).hexdigest()
        previous = self.repo.find(SendRecord, email_id=email.id)
        try:
            if previous:
                record = previous[0]
                if record.status != "failed":
                    raise DuplicateError("a reply to this email was already sent or is in flight")
                record.draft_id, record.fingerprint = draft.id, fingerprint
                record.status, record.error, record.transport = "sending", "", self.sender.name
                self.repo.update(record)
            else:
                record = self.repo.add(
                    SendRecord(
                        draft_id=draft.id,
                        email_id=email.id,
                        fingerprint=fingerprint,
                        transport=self.sender.name,
                        created_at=self.clock(),
                    )
                )
            draft.status = DraftStatus.SENDING
            self.repo.update(draft)
            self._audit(who, "send.started", draft, transport=self.sender.name)
            self.repo.commit()
        except DuplicateError:
            self.repo.rollback()
            self._audit(who, "send.blocked_duplicate", draft)
            self.repo.commit()
            raise DuplicateError("duplicate send blocked") from None

        message = OutboundMessage(draft.to_address, draft.subject, draft.body, email.message_id)
        try:
            record.external_id = self.sender.send(message)
        except (SendNotAttempted, ValidationError) as exc:
            record.status, record.error = "failed", redact(str(exc))
            draft.status = DraftStatus.APPROVED
            self._finish_send(who, "send.failed", record, draft)
            raise
        except Exception as exc:
            record.status, record.error = "uncertain", type(exc).__name__
            draft.status = DraftStatus.SEND_UNCERTAIN
            self._finish_send(who, "send.uncertain", record, draft)
            raise SendUncertain("delivery state unknown; verify manually, no retry") from None
        record.status, record.sent_at = "sent", self.clock()
        draft.status = DraftStatus.SENT
        email.status = EmailStatus.REPLIED
        self.repo.update(email)
        for item in self.repo.find(
            FollowUp, email_id=email.id, kind="reply_needed", status=FollowUpStatus.PENDING
        ):
            item.status, item.completed_at = FollowUpStatus.COMPLETED, self.clock()
            self.repo.update(item)
            self._audit(who, "followup.completed", item, reason="reply sent")
        self._finish_send(who, "send.succeeded", record, draft)
        return record

    def _finish_send(self, who, action, record, draft) -> None:
        self.repo.update(record)
        self.repo.update(draft)
        self._audit(who, action, draft, send_id=record.id)
        self.repo.commit()

    def resolve_send(self, draft_id: str, delivered: bool, who: Principal) -> Draft:
        """Admin decision, after manual verification, for an uncertain or interrupted send."""
        who.require("admin")
        draft = self.repo.get(Draft, draft_id)
        if draft.status not in (DraftStatus.SEND_UNCERTAIN, DraftStatus.SENDING):
            raise ConflictError("only uncertain or interrupted sends can be resolved")
        record = self.repo.find(SendRecord, draft_id=draft.id)[0]
        if draft.status == DraftStatus.SENDING and self.clock() - record.created_at < timedelta(
            minutes=10
        ):
            raise ConflictError("send may still be in flight; wait 10 minutes")
        if delivered:
            record.status, record.sent_at = "sent", self.clock()
            draft.status = DraftStatus.SENT
            email = self.repo.get(Email, draft.email_id)
            email.status = EmailStatus.REPLIED
            self.repo.update(email)
            for item in self.repo.find(
                FollowUp, email_id=email.id, kind="reply_needed", status=FollowUpStatus.PENDING
            ):
                item.status, item.completed_at = FollowUpStatus.COMPLETED, self.clock()
                self.repo.update(item)
        else:  # back to review: a fresh approval is required before any retry
            record.status = "failed"
            draft.status = DraftStatus.PENDING
            draft.approved_by = draft.approved_hash = ""
        self._finish_send(
            who, "send.resolved_sent" if delivered else "send.resolved_not_sent", record, draft
        )
        return draft

    # ---------- follow-ups ----------
    def _schedule(self, email: Email, analysis: Analysis, override_hours: float | None) -> None:
        now = self.clock()
        hours = override_hours
        if hours is None:
            hours = self.policy.reply_hours.get(analysis.priority, 24)
        items = []
        if analysis.category != Category.OTHER or analysis.tasks:
            items.append(
                ("reply_needed", "", f"Reply to: {email.subject}", now + timedelta(hours=hours))
            )
        for deadline in analysis.deadlines:
            if deadline["due_at"]:
                due = datetime.fromisoformat(deadline["due_at"])
                remind = max(now, due - timedelta(hours=self.policy.deadline_lead_hours))
                items.append(
                    ("deadline", deadline["due_at"], f"Deadline '{deadline['phrase']}'", remind)
                )
        for task in analysis.tasks[:10]:
            items.append(
                ("task", task["description"], task["description"], now + timedelta(hours=hours))
            )
        if analysis.meeting:
            items.append(
                (
                    "meeting",
                    "",
                    f"Respond to meeting request: {email.subject}",
                    now + timedelta(hours=min(hours, 24)),
                )
            )
        for kind, discriminator, title, due in items:
            suffix = hashlib.sha256(" ".join(discriminator.lower().split()).encode()).hexdigest()[
                :16
            ]
            follow_up = FollowUp(
                email_id=email.id,
                dedupe_key=f"{email.id}:{kind}:{suffix}",
                kind=kind,
                title=title[:300],
                due_at=due,
                created_at=now,
            )
            if self._add_once(follow_up):
                self._audit(SYSTEM, "followup.scheduled", follow_up, kind=kind)

    def create_follow_up(
        self, email_id: str, title: str, due_at: datetime, who: Principal
    ) -> FollowUp:
        who.require("followup")
        self.repo.get(Email, email_id)
        title = " ".join(strip_unsafe(title).split())[:300]
        if not title or due_at.tzinfo is None:
            raise ValidationError("a title and a timezone-aware due_at are required")
        digest = hashlib.sha256(f"{title.lower()}|{due_at.isoformat()}".encode()).hexdigest()[:16]
        item = self.repo.add(
            FollowUp(
                email_id=email_id,
                dedupe_key=f"{email_id}:manual:{digest}",
                kind="task",
                title=title,
                due_at=due_at,
                created_at=self.clock(),
            )
        )
        self._audit(who, "followup.created", item)
        self.repo.commit()
        return item

    def set_follow_up_status(self, follow_up_id: str, status: str, who: Principal) -> FollowUp:
        who.require("followup")
        item = self.repo.get(FollowUp, follow_up_id)
        if status not in (FollowUpStatus.COMPLETED, FollowUpStatus.CANCELLED):
            raise ValidationError("status must be completed or cancelled")
        if item.status != FollowUpStatus.PENDING:
            raise ConflictError(f"follow-up is already {item.status}")
        item.status = status
        item.completed_at = self.clock() if status == FollowUpStatus.COMPLETED else None
        self.repo.update(item)
        self._audit(who, f"followup.{status}", item)
        self.repo.commit()
        return item

    def list_follow_ups(self, state: str | None = None) -> list[dict]:
        now = self.clock()
        rows = []
        for item in self.repo.find(FollowUp):
            effective = item.status
            if item.status == FollowUpStatus.PENDING and item.due_at < now:
                effective = "overdue"
            if state in (None, effective):
                rows.append({**vars(item), "state": effective})
        return sorted(rows, key=lambda r: r["due_at"])

    def sweep(self, who: Principal = SYSTEM) -> dict:
        """Remind once per overdue follow-up and escalate each unanswered email once."""
        who.require("followup")
        now = self.clock()
        reminded = escalated = 0
        for item in self.repo.find(FollowUp, status=FollowUpStatus.PENDING):
            if item.due_at < now and item.reminded_at is None:
                item.reminded_at = now
                self.repo.update(item)
                self._notify("reminders", item.id, f"Overdue: {item.title}", item.email_id)
                self._audit(who, "followup.reminded", item)
                reminded += 1
        limit = timedelta(hours=self.policy.escalate_unanswered_after_hours)
        for item in self.repo.find(FollowUp, kind="reply_needed", status=FollowUpStatus.PENDING):
            email = self.repo.get(Email, item.email_id)
            if now - email.received_at < limit:
                continue
            if self.repo.find(Notification, dedupe_key=f"escalations:unanswered:{email.id}"):
                continue
            email.escalated = email.needs_human = True
            email.human_reasons = list(dict.fromkeys([*email.human_reasons, "unanswered"]))
            self.repo.update(email)
            self._notify(
                "escalations", f"unanswered:{email.id}", f"Unanswered: {email.subject}", email.id
            )
            self._audit(who, "email.escalated_unanswered", email)
            escalated += 1
        self.repo.commit()
        return {"reminded": reminded, "escalated": escalated}

    # ---------- queries ----------
    def get(self, cls, obj_id: str, who: Principal):
        who.require("read")
        return self.repo.get(cls, obj_id)

    def list_emails(self, who: Principal, **filters) -> list[dict]:
        who.require("read")
        analyses = {a.email_id: a for a in self.repo.find(Analysis)}
        category, priority = filters.pop("category", None), filters.pop("priority", None)
        equals = {k: v for k, v in filters.items() if v is not None}
        rows = []
        for email in reversed(self.repo.find(Email, **equals)):
            analysis = analyses.get(email.id)
            if category and (not analysis or analysis.category != category):
                continue
            if priority and (not analysis or analysis.priority != priority):
                continue
            rows.append({"email": email, "analysis": analysis})
        return rows

    def email_detail(self, email_id: str, who: Principal) -> dict:
        who.require("read")
        email = self.repo.get(Email, email_id)
        found = self.repo.find(Analysis, email_id=email_id)
        return {
            "email": email,
            "analysis": found[0] if found else None,
            "drafts": self.repo.find(Draft, email_id=email_id),
            "follow_ups": self.repo.find(FollowUp, email_id=email_id),
            "history": self._history(email),
        }

    def list_drafts(self, who: Principal, status: str | None = None) -> list[Draft]:
        who.require("read")
        return self.repo.find(Draft, **({"status": status} if status else {}))

    def queues(self, who: Principal) -> dict:
        who.require("read")
        counts: dict[str, dict] = {}
        for email in self.repo.find(Email):
            if email.status == EmailStatus.REPLIED or not email.queue:
                continue
            row = counts.setdefault(email.queue, {"open": 0, "needs_human": 0, "escalated": 0})
            row["open"] += 1
            row["needs_human"] += email.needs_human
            row["escalated"] += email.escalated
        return counts

    def audit_log(self, who: Principal, entity_id: str | None = None) -> list[AuditEvent]:
        who.require("audit")
        return self.repo.find(AuditEvent, **({"entity_id": entity_id} if entity_id else {}))

    def analytics(self, who: Principal) -> dict:
        who.require("read")
        decisions = [
            e.action
            for e in self.repo.find(AuditEvent)
            if e.action in ("draft.approved", "draft.rejected")
        ]
        return analytics.compute(
            *(self.repo.find(c) for c in (Email, Analysis, Draft, SendRecord, FollowUp, AIUsage)),
            decisions,
            self.clock(),
        )
