"""Offline demonstration of the six scenarios: `python -m mailflow.demo`.

Uses synthetic samples, the mock AI provider, an in-memory store and a dry-run sender.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from .core.adapters import FixtureAdapter
from .core.config import ROOT, Settings, build_service
from .core.models import Analysis, Draft, Email
from .core.repository import InMemoryRepository
from .core.security import Principal

DEMO_START = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def run() -> dict:
    now = [DEMO_START]
    service = build_service(InMemoryRepository(), Settings(env={}))
    service.clock = lambda: now[0]
    reviewer = Principal("demo-reviewer", "reviewer")

    imported = service.ingest_from(FixtureAdapter(ROOT / "samples"))
    print(f"[mock AI] imported {imported}")
    for row in reversed(service.list_emails(reviewer)):
        email: Email = row["email"]
        a: Analysis = row["analysis"]
        print(
            f"- {email.subject[:48]:48} {a.category:9} {a.priority:6} queue={email.queue:16}"
            f" human={email.needs_human} escalated={email.escalated}"
        )
        for d in a.deadlines:
            print(f"    deadline: {d['phrase']!r} -> {d['due_at']}")
        if a.meeting:
            print(f"    meeting: {a.meeting['evidence']!r}")

    draft: Draft = service.list_drafts(reviewer, status="pending_approval")[0]
    print(
        f"\nDraft held for approval (mock={draft.is_mock}) to {draft.to_address}:\n{draft.body}\n"
    )
    approved = service.approve_draft(draft.id, draft.version, reviewer)
    record = service.send_draft(approved.id, reviewer)
    print(f"Approved then sent via {record.transport} (nothing left this machine).")

    now[0] += timedelta(hours=72)
    print(f"72h later, first sweep: {service.sweep()}")
    print(f"Second sweep (no duplicate reminders): {service.sweep()}")
    report = service.analytics(reviewer)
    print(f"Follow-ups: {report['follow_ups']}\nDrafts: {report['drafts']['by_status']}")
    return report


if __name__ == "__main__":
    run()
