"""API tests. Skipped unless FastAPI, httpx and SQLAlchemy are installed."""

import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from fastapi.testclient import TestClient  # noqa: E402

from mailflow.api import deps  # noqa: E402
from mailflow.api.app import create_app  # noqa: E402
from mailflow.core.config import Settings  # noqa: E402
from mailflow.core.security import hash_key  # noqa: E402


@pytest.fixture
def client(service):
    roles = {"rk": "reviewer", "vk": "viewer"}
    keys = json.dumps({hash_key(k): {"name": role, "role": role} for k, role in roles.items()})
    app = create_app()
    app.dependency_overrides[deps.get_settings] = lambda: Settings(env={"MAILFLOW_API_KEYS": keys})
    app.dependency_overrides[deps.get_service] = lambda: service
    return TestClient(app)


def test_auth_required(client):
    assert client.get("/api/v1/emails").status_code == 401


def test_ingest_approve_send_flow(client, message):
    headers = {"X-API-Key": "rk"}
    assert client.post("/api/v1/emails/ingest", json=message(), headers=headers).status_code == 201
    draft = client.get("/api/v1/drafts", headers=headers).json()[0]
    url = f"/api/v1/drafts/{draft['id']}"
    assert client.post(f"{url}/send", headers=headers).status_code == 409
    body = {"version": draft["version"]}
    assert client.post(f"{url}/approve", json=body, headers=headers).status_code == 200
    assert client.post(f"{url}/send", headers=headers).json()["status"] == "sent"


def test_viewer_cannot_ingest(client, message):
    response = client.post("/api/v1/emails/ingest", json=message(), headers={"X-API-Key": "vk"})
    assert response.status_code == 403


def test_raw_eml_import_and_openapi(client, samples):
    response = client.post(
        "/api/v1/emails/import-eml",
        content=(samples / "01_inquiry.eml").read_bytes(),
        headers={"X-API-Key": "rk", "Content-Type": "message/rfc822"},
    )
    assert response.status_code == 201
    assert "/api/v1/analytics" in client.get("/openapi.json").json()["paths"]
