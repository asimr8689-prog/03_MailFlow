import pytest

from mailflow.core import drafting
from mailflow.core.errors import (
    ConflictError,
    DuplicateError,
    PermissionDenied,
    SendNotAttempted,
    SendUncertain,
    ValidationError,
)
from mailflow.core.models import AuditEvent, Draft, Email, FollowUp, SendRecord, Tone
from mailflow.core.sending import DryRunSender, OutboundMessage, SMTPSender, build_mime


@pytest.fixture
def draft(service, message):
    service.ingest(message())
    return service.repo.find(Draft)[0]


def approve(service, draft, who):
    return service.approve_draft(draft.id, draft.version, who)


@pytest.mark.parametrize("tone", list(Tone))
def test_mock_draft_tones_are_clean(service, draft, reviewer, tone):
    made = service.generate_draft(draft.email_id, tone, reviewer)
    assert made.is_mock and made.status == "pending_approval"
    assert made.warnings == [] and "Question about plans" in made.body


def test_draft_history_is_limited_to_same_sender(service, message, reviewer, clock):
    service.ingest(message(thread_id="t"))
    clock.advance(hours=1)
    other = service.ingest(message(message_id="2", thread_id="t", sender="eve@example.net")).email
    mine = service.ingest(message(message_id="3", thread_id="t")).email
    assert service.email_detail(other.id, reviewer)["history"] == []
    assert len(service.email_detail(mine.id, reviewer)["history"]) == 1
    assert "earlier message" in service.repo.find(Draft, email_id=mine.id)[0].body


def test_unsupported_claims_are_flagged():
    warnings = drafting.review_draft(
        "We will refund $500 by Friday. [add name]", ["I was charged twice."]
    )
    assert "commitment:refund_or_compensation" in warnings
    assert "commitment:promised_action" in warnings
    assert "unsupported_detail:Friday" in warnings
    assert "unfilled_placeholder" in warnings


def test_cannot_send_without_approval(service, draft, reviewer):
    with pytest.raises(ConflictError):
        service.send_draft(draft.id, reviewer)
    assert service.sender.outbox == []


def test_roles_are_enforced(service, draft, agent, viewer, reviewer):
    with pytest.raises(PermissionDenied):
        approve(service, draft, agent)
    with pytest.raises(PermissionDenied):
        service.generate_draft(draft.email_id, "formal", viewer)
    approved = approve(service, draft, reviewer)
    with pytest.raises(PermissionDenied):
        service.send_draft(approved.id, agent)
    with pytest.raises(PermissionDenied):
        service.audit_log(reviewer)


def test_approve_then_send_once(service, draft, reviewer, admin):
    approved = approve(service, draft, reviewer)
    record = service.send_draft(approved.id, reviewer)
    assert record.status == "sent" and len(service.sender.outbox) == 1
    assert service.repo.get(Email, draft.email_id).status == "replied"
    assert service.repo.find(FollowUp, kind="reply_needed")[0].status == "completed"
    with pytest.raises(ConflictError):
        service.send_draft(approved.id, reviewer)
    actions = [e.action for e in service.audit_log(admin, draft.id)]
    assert actions == ["draft.created", "draft.approved", "send.started", "send.succeeded"]


def test_second_draft_for_same_email_is_blocked(service, draft, reviewer):
    service.send_draft(approve(service, draft, reviewer).id, reviewer)
    other = service.generate_draft(draft.email_id, "formal", reviewer)
    approve(service, other, reviewer)
    with pytest.raises(DuplicateError):
        service.send_draft(other.id, reviewer)
    assert len(service.sender.outbox) == 1


def test_identical_content_to_same_recipient_is_blocked(service, message, reviewer):
    service.ingest(message())
    service.ingest(message(message_id="again"))
    first, second = service.repo.find(Draft)
    assert first.body == second.body
    service.send_draft(approve(service, first, reviewer).id, reviewer)
    approve(service, second, reviewer)
    with pytest.raises(DuplicateError):
        service.send_draft(second.id, reviewer)
    assert len(service.sender.outbox) == 1


def test_edit_voids_approval(service, draft, reviewer):
    approved = approve(service, draft, reviewer)
    edited = service.edit_draft(approved.id, approved.version, reviewer, body="New text.")
    assert edited.status == "pending_approval" and not edited.approved_by
    with pytest.raises(ConflictError):
        service.send_draft(edited.id, reviewer)


def test_stale_version_cannot_be_approved(service, draft, reviewer):
    service.edit_draft(draft.id, draft.version, reviewer, body="Changed after review.")
    with pytest.raises(ConflictError):
        approve(service, draft, reviewer)


def test_tampered_content_is_not_sent(service, draft, reviewer):
    approved = approve(service, draft, reviewer)
    approved.body = "swapped in behind the service"
    service.repo.update(approved)
    with pytest.raises(ConflictError):
        service.send_draft(approved.id, reviewer)


def test_warnings_need_acknowledgement(service, draft, reviewer):
    edited = service.edit_draft(draft.id, draft.version, reviewer, body="We will refund you.")
    with pytest.raises(ConflictError):
        approve(service, edited, reviewer)
    done = service.approve_draft(edited.id, edited.version, reviewer, acknowledge_warnings=True)
    assert done.status == "approved"


def test_placeholder_blocks_approval_even_if_acknowledged(service, draft, reviewer):
    edited = service.edit_draft(draft.id, draft.version, reviewer, body="Hi [NAME]")
    with pytest.raises(ConflictError):
        service.approve_draft(edited.id, edited.version, reviewer, acknowledge_warnings=True)


def test_reject_and_cancel(service, draft, reviewer):
    rejected = service.reject_draft(draft.id, draft.version, reviewer, "wrong tone")
    assert (rejected.status, rejected.decision_note) == ("rejected", "wrong tone")
    with pytest.raises(ConflictError):
        service.send_draft(draft.id, reviewer)
    cancelled = service.cancel_draft(rejected.id, rejected.version, reviewer)
    with pytest.raises(ConflictError):
        service.edit_draft(cancelled.id, cancelled.version, reviewer, body="revive")


def test_subject_header_injection_blocked_on_edit(service, draft, reviewer):
    with pytest.raises(ValidationError):
        service.edit_draft(draft.id, draft.version, reviewer, subject="x\r\nBcc: a@b.co")
    with pytest.raises(ValidationError):
        build_mime(OutboundMessage("a@x.io\nBcc: b@x.io", "s", "b"), "me@x.io")


def test_live_sender_disabled_by_default(service, draft, reviewer):
    class Live(DryRunSender):
        is_live = True

    service.sender = Live()
    approve(service, draft, reviewer)
    with pytest.raises(PermissionDenied):
        service.send_draft(draft.id, reviewer)
    assert service.sender.outbox == []


class Flaky(DryRunSender):
    def __init__(self, error):
        super().__init__()
        self.error = error

    def send(self, message):
        if self.error:
            error, self.error = self.error, None
            raise error
        return super().send(message)


def test_not_attempted_failure_can_be_retried(service, draft, reviewer):
    service.sender = Flaky(SendNotAttempted("no connection"))
    approve(service, draft, reviewer)
    with pytest.raises(SendNotAttempted):
        service.send_draft(draft.id, reviewer)
    assert service.send_draft(draft.id, reviewer).status == "sent"
    assert len(service.sender.outbox) == 1


def test_uncertain_failure_is_never_retried_without_admin(service, draft, reviewer, admin):
    service.sender = Flaky(TimeoutError())
    approve(service, draft, reviewer)
    with pytest.raises(SendUncertain):
        service.send_draft(draft.id, reviewer)
    with pytest.raises(ConflictError):
        service.send_draft(draft.id, reviewer)
    with pytest.raises(PermissionDenied):
        service.resolve_send(draft.id, False, reviewer)
    back = service.resolve_send(draft.id, False, admin)
    assert back.status == "pending_approval"
    service.send_draft(approve(service, back, reviewer).id, reviewer)
    assert service.repo.find(SendRecord)[0].status == "sent"
    assert any(e.action == "send.uncertain" for e in service.repo.find(AuditEvent))


class FakeSMTP:
    def __init__(self, fail_at=None):
        self.fail_at, self.sent = fail_at, []

    def __call__(self, *args, **kwargs):
        return self

    def _step(self, name):
        if self.fail_at == name:
            raise OSError(name)

    def starttls(self, context):
        self._step("tls")

    def login(self, user, password):
        self._step("login")

    def send_message(self, mime):
        self._step("send")
        self.sent.append(mime)

    def quit(self):
        self._step("quit")


@pytest.mark.parametrize(
    "stage,error", [("login", SendNotAttempted), ("send", SendUncertain), ("quit", None)]
)
def test_smtp_failure_classification(stage, error):
    fake = FakeSMTP(stage)
    sender = SMTPSender("h", 587, "u", "p", "me@x.io", factory=fake)
    message = OutboundMessage("you@x.io", "s", "body", "abc@x.io")
    if error:
        with pytest.raises(error):
            sender.send(message)
    else:
        assert sender.send(message) and fake.sent[0]["In-Reply-To"] == "<abc@x.io>"


def test_retry_cannot_reuse_content_already_sent_elsewhere(service, message, reviewer):
    service.ingest(message())
    service.ingest(message(message_id="again"))
    first, second = service.repo.find(Draft)
    service.sender = Flaky(SendNotAttempted("down"))
    approve(service, first, reviewer)
    with pytest.raises(SendNotAttempted):
        service.send_draft(first.id, reviewer)
    edited = service.edit_draft(
        second.id, second.version, reviewer, body="Different answer for the second message."
    )
    service.send_draft(approve(service, edited, reviewer).id, reviewer)
    retry = service.repo.get(Draft, first.id)
    retry = service.edit_draft(retry.id, retry.version, reviewer, body=edited.body)
    approve(service, retry, reviewer)
    with pytest.raises(DuplicateError):
        service.send_draft(retry.id, reviewer)
    assert len(service.sender.outbox) == 1
