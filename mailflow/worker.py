"""Celery worker and beat schedule (requires Celery and Redis).

Without Celery, call POST /api/v1/follow-ups/sweep from any scheduler instead.
"""

from __future__ import annotations

from celery import Celery

from .core.adapters import GmailAdapter, IMAPAdapter
from .core.config import Settings, build_service
from .core.errors import ProviderError, ValidationError
from .db.repository import SqlAlchemyRepository, make_session_factory

settings = Settings()
celery_app = Celery("mailflow", broker=settings.get("REDIS_URL", "redis://localhost:6379/0"))
celery_app.conf.beat_schedule = {
    "sweep-follow-ups": {"task": "mailflow.sweep", "schedule": 300.0},
}
if settings.get("MAILFLOW_INGEST_ADAPTER"):
    celery_app.conf.beat_schedule["sync-mailbox"] = {"task": "mailflow.sync", "schedule": 300.0}
_sessions = make_session_factory(settings.database_url)


def _adapter():
    kind = settings.get("MAILFLOW_INGEST_ADAPTER")
    if kind == "imap":
        return IMAPAdapter(
            settings.get("IMAP_HOST"),
            settings.get("IMAP_USERNAME"),
            settings.get("IMAP_PASSWORD"),
            settings.get("IMAP_FOLDER", "INBOX"),
        )
    if kind == "gmail":
        # Supply a refreshed token; the OAuth consent/refresh flow is not part of Phase 1.
        return GmailAdapter(lambda: settings.get("GMAIL_ACCESS_TOKEN"))
    raise ValidationError("MAILFLOW_INGEST_ADAPTER must be 'imap' or 'gmail'")


@celery_app.task(name="mailflow.sweep")
def sweep() -> dict:
    with _sessions() as session:
        return build_service(SqlAlchemyRepository(session), settings).sweep()


@celery_app.task(
    name="mailflow.sync", autoretry_for=(ProviderError,), max_retries=3, retry_backoff=True
)
def sync() -> dict:
    with _sessions() as session:
        return build_service(SqlAlchemyRepository(session), settings).ingest_from(_adapter())
