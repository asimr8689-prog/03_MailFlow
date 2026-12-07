from datetime import timedelta

import pytest

from mailflow.core import analytics
from mailflow.core.errors import ConflictError, DuplicateError, ValidationError
from mailflow.core.models import AIUsage, Draft, FollowUp

from .conftest import START


def test_due_time_follows_priority_policy(service, message):
    service.rules.rules = []
    service.ingest(message(subject="Urgent question", body="Urgent: I have a question."))
    item = service.repo.find(FollowUp, kind="reply_needed")[0]
    assert item.due_at == START + timedelta(hours=2)


def test_deadline_reminder_leads_deadline(service, message):
    service.ingest(message(body="I have a question. Please answer by December 10."))
    item = service.repo.find(FollowUp, kind="deadline")[0]
    assert item.due_at.isoformat().startswith("2026-12-09T17:00")


def test_pending_overdue_completed(service, message, clock, agent):
    service.ingest(message())
    assert {r["state"] for r in service.list_follow_ups()} == {"pending"}
    clock.advance(days=5)
    assert {r["state"] for r in service.list_follow_ups()} == {"overdue"}
    item = service.repo.find(FollowUp)[0]
    service.set_follow_up_status(item.id, "completed", agent)
    assert len(service.list_follow_ups("completed")) == 1
    with pytest.raises(ConflictError):
        service.set_follow_up_status(item.id, "cancelled", agent)


def test_sweep_never_repeats_reminders(service, message, clock):
    service.ingest(message())
    assert service.sweep() == {"reminded": 0, "escalated": 0}
    clock.advance(hours=50)
    first = service.sweep()
    count = len(service.notifier.messages)
    assert first["reminded"] >= 1 and first["escalated"] == 1
    assert service.sweep() == {"reminded": 0, "escalated": 0}
    assert len(service.notifier.messages) == count


def test_answered_email_is_not_escalated(service, message, clock, reviewer):
    service.ingest(message())
    draft = service.repo.find(Draft)[0]
    service.approve_draft(draft.id, draft.version, reviewer)
    service.send_draft(draft.id, reviewer)
    clock.advance(hours=100)
    assert service.sweep()["escalated"] == 0


def test_manual_follow_up_deduplicated(service, message, agent, clock):
    email = service.ingest(message()).email
    service.create_follow_up(email.id, "Call Sam", clock(), agent)
    with pytest.raises(DuplicateError):
        service.create_follow_up(email.id, "call sam", clock(), agent)
    with pytest.raises(ValidationError):
        service.create_follow_up(email.id, "x", clock().replace(tzinfo=None), agent)


def test_analytics_numbers(service, message, clock, reviewer):
    service.ingest(message())
    service.ingest(message(message_id="2", subject="Invoice INV-1", body="Amount due $5."))
    service.ingest(message(message_id="3", subject="Question two", body="I have a question."))
    one, two = service.repo.find(Draft)
    service.approve_draft(one.id, one.version, reviewer)
    service.send_draft(one.id, reviewer)
    service.reject_draft(two.id, two.version, reviewer)
    clock.advance(days=10)
    report = service.analytics(reviewer)
    assert report["email_volume"]["total"] == 3
    assert report["email_volume"]["by_day"] == {"2026-12-03": 3}
    assert report["categories"]["inquiry"] == 2 and report["categories"]["invoice"] == 1
    assert report["priorities"]["normal"] == 3
    assert report["drafts"]["approval_rate"] == 0.5 and report["drafts"]["sent"] == 1
    assert report["follow_ups"]["completed"] == 1 and report["follow_ups"]["pending"] == 0
    assert report["follow_ups"]["overdue"] >= 2
    assert report["average_processing_ms"] > 0
    assert report["ai_usage"]["mock_calls"] == 5
    assert report["ai_usage"]["estimated_cost_usd"] is None


def test_empty_and_costed_analytics():
    empty = analytics.compute([], [], [], [], [], [], [], START)
    assert empty["average_processing_ms"] is None and empty["drafts"]["approval_rate"] is None
    usage = [
        AIUsage(
            operation="analyze",
            provider="p",
            model="m",
            is_mock=False,
            input_tokens=10,
            output_tokens=5,
            estimated_cost_usd=0.25,
        ),
        AIUsage(operation="draft", provider="p", model="m", is_mock=False),
    ]
    report = analytics.compute([], [], [], [], [], usage, [], START)["ai_usage"]
    assert report["estimated_cost_usd"] == 0.25 and report["calls_without_cost_data"] == 1
