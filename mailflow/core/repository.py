"""Persistence contract plus the in-memory implementation."""

from __future__ import annotations

import copy
import threading
from typing import Protocol, TypeVar

from .errors import ConflictError, DuplicateError, NotFoundError
from .models import UNIQUE, Record

T = TypeVar("T", bound=Record)


class Repository(Protocol):
    def add(self, obj: T) -> T: ...
    def get(self, cls: type[T], obj_id: str) -> T: ...
    def find(self, cls: type[T], **equals) -> list[T]: ...
    def update(self, obj: T) -> T:
        """Optimistic locking: fails if `obj.version` is stale."""
        ...

    def commit(self) -> None: ...
    def rollback(self) -> None: ...


class InMemoryRepository:
    """Thread-safe, copy-on-read store. Writes are immediately durable for its lifetime."""

    def __init__(self) -> None:
        self._data: dict[type, dict[str, Record]] = {}
        self._lock = threading.RLock()

    def add(self, obj):
        with self._lock:
            table = self._data.setdefault(type(obj), {})
            if obj.id in table:
                raise DuplicateError(f"{type(obj).__name__} id already exists")
            for column in UNIQUE.get(type(obj), ()):
                value = getattr(obj, column)
                if any(getattr(row, column) == value for row in table.values()):
                    raise DuplicateError(f"duplicate {type(obj).__name__}.{column}")
            table[obj.id] = copy.deepcopy(obj)
            return obj

    def get(self, cls, obj_id):
        with self._lock:
            row = self._data.get(cls, {}).get(obj_id)
            if row is None:
                raise NotFoundError(f"{cls.__name__} not found")
            return copy.deepcopy(row)

    def find(self, cls, **equals):
        with self._lock:
            rows = [
                r
                for r in self._data.get(cls, {}).values()
                if all(getattr(r, k) == v for k, v in equals.items())
            ]
            return copy.deepcopy(sorted(rows, key=lambda r: r.created_at))

    def update(self, obj):
        with self._lock:
            current = self._data.get(type(obj), {}).get(obj.id)
            if current is None:
                raise NotFoundError(f"{type(obj).__name__} not found")
            if current.version != obj.version:
                raise ConflictError(f"{type(obj).__name__} was changed by someone else")
            for column in UNIQUE.get(type(obj), ()):
                value = getattr(obj, column)
                others = (r for r in self._data[type(obj)].values() if r.id != obj.id)
                if any(getattr(r, column) == value for r in others):
                    raise DuplicateError(f"duplicate {type(obj).__name__}.{column}")
            obj.version += 1
            self._data[type(obj)][obj.id] = copy.deepcopy(obj)
            return obj

    def commit(self):
        pass

    def rollback(self):
        pass
