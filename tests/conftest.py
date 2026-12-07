from datetime import UTC, datetime, timedelta

import pytest

from mailflow.core.config import ROOT, Settings, build_service
from mailflow.core.repository import InMemoryRepository
from mailflow.core.security import Principal
from mailflow.core.sending import MemoryNotifier

START = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)  # a Thursday


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def service(clock):
    svc = build_service(InMemoryRepository(), Settings(env={}))
    svc.clock = clock
    notifier = MemoryNotifier()
    svc.notifiers = {name: notifier for name in svc.notifiers}
    svc.notifier = notifier
    return svc


@pytest.fixture
def reviewer():
    return Principal("rita", "reviewer")


@pytest.fixture
def admin():
    return Principal("ada", "admin")


@pytest.fixture
def agent():
    return Principal("arun", "agent")


@pytest.fixture
def viewer():
    return Principal("vik", "viewer")


@pytest.fixture
def message():
    def make(**overrides):
        data = {
            "message_id": "m-1@example.org",
            "sender": "sam@example.org",
            "sender_name": "Sam Lee",
            "recipients": ["help@mailflow.example"],
            "subject": "Question about plans",
            "body": "I was wondering whether you offer annual plans. Could you tell me?",
            "sent_at": START.isoformat(),
        }
        return data | overrides

    return make


@pytest.fixture
def samples():
    return ROOT / "samples"
