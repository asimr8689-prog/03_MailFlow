"""SQLAlchemy repository tests. Need SQLAlchemy, psycopg and MAILFLOW_TEST_DATABASE_URL
(an EMPTY, disposable PostgreSQL database)."""

import os

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")
URL = os.environ.get("MAILFLOW_TEST_DATABASE_URL")
if not URL:
    pytest.skip("MAILFLOW_TEST_DATABASE_URL not set", allow_module_level=True)

from mailflow.core.errors import ConflictError, DuplicateError  # noqa: E402
from mailflow.core.models import Draft  # noqa: E402
from mailflow.db.models import Base  # noqa: E402
from mailflow.db.repository import SqlAlchemyRepository, make_session_factory  # noqa: E402


@pytest.fixture
def repo():
    factory = make_session_factory(URL)
    engine = factory.kw["bind"]
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with factory() as session:
        yield SqlAlchemyRepository(session)


def test_full_flow_on_postgres(service, repo, message, reviewer):
    service.repo = repo
    service.ingest(message())
    assert service.ingest(message()).duplicate
    draft = repo.find(Draft)[0]
    stale = repo.get(Draft, draft.id)
    approved = service.approve_draft(draft.id, draft.version, reviewer)
    with pytest.raises(ConflictError):
        repo.update(stale)
    repo.rollback()
    service.send_draft(approved.id, reviewer)
    other = service.generate_draft(approved.email_id, "formal", reviewer)
    service.approve_draft(other.id, other.version, reviewer)
    with pytest.raises(DuplicateError):
        service.send_draft(other.id, reviewer)
