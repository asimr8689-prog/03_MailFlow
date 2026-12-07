from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from fastapi import Depends, Security
from fastapi.security import APIKeyHeader

from ..core.config import Settings, build_service
from ..core.security import Principal, authenticate
from ..core.service import MailFlowService
from ..db.repository import SqlAlchemyRepository, make_session_factory

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_session_factory():
    return make_session_factory(get_settings().database_url)


def get_principal(
    api_key: str | None = Security(api_key_header), settings: Settings = Depends(get_settings)
) -> Principal:
    return authenticate(api_key or "", settings.api_keys())


def get_service(settings: Settings = Depends(get_settings)) -> Iterator[MailFlowService]:
    """One session per request. The service commits explicitly; anything else is rolled back."""
    session = get_session_factory()()
    try:
        yield build_service(SqlAlchemyRepository(session), settings)
    finally:
        session.rollback()
        session.close()
