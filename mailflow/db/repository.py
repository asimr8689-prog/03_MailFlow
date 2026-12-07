"""Repository implementation over a SQLAlchemy session."""

from __future__ import annotations

import dataclasses
from enum import StrEnum

from sqlalchemy import create_engine, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from ..core.errors import ConflictError, DuplicateError, NotFoundError
from .models import ROWS

UNIQUE_VIOLATION = "23505"


def make_session_factory(database_url: str) -> sessionmaker:
    return sessionmaker(create_engine(database_url, pool_pre_ping=True), expire_on_commit=False)


def _values(obj) -> dict:
    values = {f.name: getattr(obj, f.name) for f in dataclasses.fields(obj)}
    return {k: str(v) if isinstance(v, StrEnum) else v for k, v in values.items()}


def _to_domain(cls, row):
    return cls(**{f.name: getattr(row, f.name) for f in dataclasses.fields(cls)})


class SqlAlchemyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, obj):
        table = ROWS[type(obj)].__table__
        try:
            with self.session.begin_nested():  # savepoint keeps the outer transaction usable
                self.session.execute(insert(table).values(**_values(obj)))
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != UNIQUE_VIOLATION:
                raise
            raise DuplicateError(f"duplicate {type(obj).__name__}") from None
        return obj

    def get(self, cls, obj_id):
        table = ROWS[cls].__table__
        row = self.session.execute(select(table).where(table.c.id == obj_id)).first()
        if row is None:
            raise NotFoundError(f"{cls.__name__} not found")
        return _to_domain(cls, row)

    def find(self, cls, **equals):
        table = ROWS[cls].__table__
        query = select(table).where(*(table.c[k] == v for k, v in equals.items()))
        query = query.order_by(table.c.created_at, table.c.id)
        return [_to_domain(cls, row) for row in self.session.execute(query)]

    def update(self, obj):
        table = ROWS[type(obj)].__table__
        values = _values(obj) | {"version": obj.version + 1}
        statement = update(table).where(table.c.id == obj.id, table.c.version == obj.version)
        try:
            with self.session.begin_nested():
                result = self.session.execute(statement.values(**values))
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != UNIQUE_VIOLATION:
                raise
            raise DuplicateError(f"duplicate {type(obj).__name__}") from None
        if result.rowcount != 1:
            raise ConflictError(f"{type(obj).__name__} was changed by someone else")
        obj.version += 1
        return obj

    def commit(self):
        self.session.commit()

    def rollback(self):
        self.session.rollback()
