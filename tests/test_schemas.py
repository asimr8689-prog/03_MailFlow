"""Request/response contracts. Needs only Pydantic."""

import pytest

pytest.importorskip("pydantic")

from pydantic import TypeAdapter, ValidationError  # noqa: E402

from mailflow.api import schemas  # noqa: E402
from mailflow.core.models import AuditEvent, Draft, Email, FollowUp, SendRecord  # noqa: E402


def test_email_request_feeds_engine(service, message):
    payload = schemas.EmailIn(**message()).model_dump()
    assert service.ingest(payload).email.status == "processed"


def test_unknown_fields_and_naive_dates_rejected(message):
    with pytest.raises(ValidationError):
        schemas.EmailIn(**message(auto_send=True))
    with pytest.raises(ValidationError):
        schemas.FollowUpCreate(email_id="x", title="t", due_at="2026-12-10T10:00:00")


@pytest.mark.parametrize("model", [Email, Draft, SendRecord, FollowUp, AuditEvent])
def test_response_models_serialise(service, message, reviewer, model):
    service.ingest(message())
    draft = service.repo.find(Draft)[0]
    service.approve_draft(draft.id, draft.version, reviewer)
    service.send_draft(draft.id, reviewer)
    adapter = TypeAdapter(list[model])
    assert adapter.dump_json(service.repo.find(model))
    assert adapter.json_schema()
