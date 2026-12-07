"""The six demonstration scenarios, plus routing rules."""

import pytest

from mailflow.core.adapters import FixtureAdapter
from mailflow.core.errors import ValidationError
from mailflow.core.models import Analysis, Draft, Email, FollowUp
from mailflow.core.rules import RuleEngine


@pytest.fixture
def loaded(service, samples):
    summary = service.ingest_from(FixtureAdapter(samples))
    assert summary == {"ingested": 7, "duplicates": 0, "errors": []}
    return service


def by_id(service, prefix):
    email = next(e for e in service.repo.find(Email) if e.message_id.startswith(prefix))
    return email, service.repo.find(Analysis, email_id=email.id)[0]


def test_1_inquiry_classified_and_routed(loaded):
    email, analysis = by_id(loaded, "inquiry-")
    assert (analysis.category, email.queue) == ("inquiry", "customer-service")


def test_2_urgent_complaint_escalated(loaded):
    email, analysis = by_id(loaded, "complaint-")
    assert (analysis.category, analysis.priority) == ("complaint", "urgent")
    assert email.escalated and email.needs_human and email.queue == "priority-review"
    assert any(i == email.id for _, i in loaded.notifier.messages)


def test_3_meeting_and_deadline(loaded):
    email, analysis = by_id(loaded, "meeting-")
    assert analysis.category == "meeting" and analysis.meeting and email.queue == "scheduling"
    assert analysis.deadlines[0]["due_at"].startswith("2026-12-07")
    kinds = {f.kind for f in loaded.repo.find(FollowUp, email_id=email.id)}
    assert {"meeting", "deadline", "reply_needed"} <= kinds


def test_4_invoice_to_finance(loaded):
    email, analysis = by_id(loaded, "invoice-")
    assert (analysis.category, email.queue) == ("invoice", "finance")


def test_5_draft_held_for_approval(loaded):
    email, _ = by_id(loaded, "support-")
    draft = loaded.repo.find(Draft, email_id=email.id)[0]
    assert draft.status == "pending_approval" and draft.is_mock
    assert loaded.sender.outbox == []


def test_6_unanswered_gets_follow_up_and_escalates(loaded, clock):
    email, _ = by_id(loaded, "sales-")
    assert loaded.repo.find(FollowUp, email_id=email.id, kind="reply_needed")
    clock.advance(hours=49)
    loaded.sweep()
    assert "unanswered" in loaded.repo.get(Email, email.id).human_reasons


def test_spam_is_quarantined_without_draft_or_follow_up(loaded):
    email, analysis = by_id(loaded, "spam-")
    assert analysis.category == "spam" and email.queue == "spam"
    assert "blocked_attachment" in email.flags
    assert not loaded.repo.find(Draft, email_id=email.id)
    assert not loaded.repo.find(FollowUp, email_id=email.id)


def test_reimport_creates_no_duplicates(loaded, samples):
    before = len(loaded.repo.find(FollowUp)), len(loaded.repo.find(Draft))
    assert loaded.ingest_from(FixtureAdapter(samples))["duplicates"] == 7
    assert before == (len(loaded.repo.find(FollowUp)), len(loaded.repo.find(Draft)))


def test_one_bad_file_does_not_stop_batch(service, tmp_path):
    (tmp_path / "a.json").write_text("{broken")
    (tmp_path / "b.json").write_text('{"sender": "bad"}')
    (tmp_path / "c.eml").write_bytes(b"From: a@x.io\nTo: b@x.io\nSubject: hi\n\nhello")
    summary = service.ingest_from(FixtureAdapter(tmp_path))
    assert summary["ingested"] == 1 and len(summary["errors"]) == 2


@pytest.mark.parametrize(
    "rule",
    [
        {"then": {}},
        {"name": "x", "when": {"colour": "red"}},
        {"name": "x", "then": {"auto_send": True}},
        {"name": "x", "when": {"category": "spam"}},
        {"name": "x", "then": {"draft_tone": "rude"}},
    ],
)
def test_invalid_rules_rejected(rule):
    with pytest.raises(ValidationError):
        RuleEngine({"rules": [rule]})


def test_custom_domain_rule(service, message):
    service.rules = RuleEngine(
        {
            "rules": [
                {
                    "name": "vip",
                    "when": {"sender_domain": "example.org"},
                    "then": {"queue": "vip", "require_human": True},
                }
            ]
        }
    )
    email = service.ingest(message()).email
    assert email.queue == "vip" and email.human_reasons == ["vip"]


def test_broken_notifier_does_not_break_processing(service, message):
    class Broken:
        def notify(self, *args):
            raise OSError("down")

    service.notifiers = {"escalations": Broken()}
    email = service.ingest(message(subject="Urgent outage", body="Our system is down.")).email
    assert email.status == "processed" and email.escalated
