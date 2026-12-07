"""Writes src/demo/snapshot.json from the real engine run on samples/ (mock AI, dry run)."""

import json
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pydantic_core import to_jsonable_python  # noqa: E402

from mailflow.core.adapters import FixtureAdapter  # noqa: E402
from mailflow.core.config import Settings, build_service  # noqa: E402
from mailflow.core.repository import InMemoryRepository  # noqa: E402
from mailflow.core.security import Principal  # noqa: E402
from mailflow.core.sending import MemoryNotifier  # noqa: E402
from mailflow.demo import DEMO_START  # noqa: E402

now = [DEMO_START]
svc = build_service(InMemoryRepository(), Settings(env={}))
svc.clock = lambda: now[0]
svc.notifiers = {name: MemoryNotifier() for name in svc.notifiers}
admin = Principal("demo-user", "admin")
svc.ingest_from(FixtureAdapter(ROOT / "samples"), admin)
now[0] += timedelta(hours=10)  # so that some follow-ups read as overdue
details = [svc.email_detail(r["email"].id, admin) for r in svc.list_emails(admin)]
data = {
    "now": now[0],
    "details": details,
    "drafts": svc.list_drafts(admin),
    "follow_ups": svc.list_follow_ups(),
    "audit": svc.audit_log(admin),
    "analytics": svc.analytics(admin),
    "queues": svc.queues(admin),
    "rules": {"default_queue": svc.rules.default_queue, "rules": svc.rules.rules},
}
out = ROOT / "frontend" / "src" / "demo" / "snapshot.json"
out.write_text(json.dumps(to_jsonable_python(data), indent=1) + "\n", encoding="utf-8")
print(
    out,
    len(details),
    "emails,",
    len(data["drafts"]),
    "drafts,",
    len(data["follow_ups"]),
    "follow-ups",
)
