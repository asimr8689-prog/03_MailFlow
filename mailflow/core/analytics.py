"""Pure analytics calculations over domain records."""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from .models import (
    AIUsage,
    Analysis,
    Category,
    Draft,
    DraftStatus,
    Email,
    FollowUp,
    FollowUpStatus,
    Priority,
    SendRecord,
)


def compute(
    emails: list[Email],
    analyses: list[Analysis],
    drafts: list[Draft],
    sends: list[SendRecord],
    follow_ups: list[FollowUp],
    usage: list[AIUsage],
    decisions: list[str],
    now: datetime,
) -> dict:
    """`decisions` is the audit history of "draft.approved"/"draft.rejected" actions."""
    categories = Counter(a.category for a in analyses)
    priorities = Counter(a.priority for a in analyses)
    statuses = Counter(d.status for d in drafts)
    approved = decisions.count("draft.approved")
    rejected = decisions.count("draft.rejected")
    times = [e.processing_ms for e in emails if e.processing_ms is not None]
    pending = [f for f in follow_ups if f.status == FollowUpStatus.PENDING]
    overdue = sum(f.due_at < now for f in pending)
    real = [u for u in usage if not u.is_mock]
    costs = [u.estimated_cost_usd for u in real if u.estimated_cost_usd is not None]
    return {
        "email_volume": {
            "total": len(emails),
            "by_day": dict(
                sorted(Counter(e.received_at.date().isoformat() for e in emails).items())
            ),
            "needs_human": sum(e.needs_human for e in emails),
            "escalated": sum(e.escalated for e in emails),
        },
        "categories": {c.value: categories.get(c, 0) for c in Category},
        "priorities": {p.value: priorities.get(p, 0) for p in Priority},
        "average_processing_ms": round(sum(times) / len(times), 3) if times else None,
        "drafts": {
            "total": len(drafts),
            "by_status": {s.value: statuses.get(s, 0) for s in DraftStatus},
            "approval_decisions": approved,
            "rejection_decisions": rejected,
            "approval_rate": round(approved / (approved + rejected), 4)
            if approved + rejected
            else None,
            "sent": sum(s.status == "sent" for s in sends),
        },
        "follow_ups": {
            "pending": len(pending) - overdue,
            "overdue": overdue,
            "completed": sum(f.status == FollowUpStatus.COMPLETED for f in follow_ups),
        },
        "ai_usage": {
            "mock_calls": sum(u.is_mock for u in usage),
            "real_calls": len(real),
            "failed_calls": sum(not u.success for u in usage),
            "input_tokens": sum(u.input_tokens or 0 for u in real),
            "output_tokens": sum(u.output_tokens or 0 for u in real),
            "estimated_cost_usd": round(sum(costs), 6) if costs else None,
            "calls_without_cost_data": sum(u.estimated_cost_usd is None for u in real),
        },
    }
