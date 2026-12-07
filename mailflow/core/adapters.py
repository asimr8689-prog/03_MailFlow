"""Provider-independent ingestion adapters. Each yields standard message dicts.

IMAP and Gmail adapters take injectable clients/transports; they have only been
exercised against fakes, never a live mailbox. Both are read-only.
"""

from __future__ import annotations

import base64
import imaplib
import json
import ssl
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Protocol

from .errors import ProviderError, ValidationError
from .parsing import MAX_RAW_BYTES, parse_mime


class IngestionAdapter(Protocol):
    name: str

    def fetch(self, limit: int = 50) -> Iterator[dict]: ...


def _safe_parse(raw: bytes, ref: str) -> dict:
    try:
        return parse_mime(raw)
    except ValidationError as exc:
        return {"_error": str(exc), "_ref": ref}


class FixtureAdapter:
    """Reads .eml and .json files from a local directory."""

    name = "fixture"

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)

    def fetch(self, limit: int = 50) -> Iterator[dict]:
        files = sorted(
            p for p in self.directory.iterdir() if p.suffix in (".eml", ".json") and p.is_file()
        )
        for path in files[:limit]:
            if path.stat().st_size > MAX_RAW_BYTES:
                yield {"_error": "file too large", "_ref": path.name}
            elif path.suffix == ".eml":
                yield _safe_parse(path.read_bytes(), path.name)
            else:
                try:
                    yield json.loads(path.read_text(encoding="utf-8"))
                except (ValueError, UnicodeError):
                    yield {"_error": "invalid JSON", "_ref": path.name}


class IMAPAdapter:
    """Read-only IMAP over TLS. Uses BODY.PEEK so messages are not marked as read."""

    name = "imap"

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        folder: str = "INBOX",
        port: int = 993,
        client_factory: Callable | None = None,
    ) -> None:
        self.host, self.port, self.folder, self.username = host, port, folder, username
        self._password = password
        self._factory = client_factory or (
            lambda h, p: imaplib.IMAP4_SSL(
                h, p, ssl_context=ssl.create_default_context(), timeout=30
            )
        )

    def __repr__(self) -> str:
        return f"IMAPAdapter(host={self.host!r}, folder={self.folder!r})"

    def fetch(self, limit: int = 50) -> Iterator[dict]:
        try:
            client = self._factory(self.host, self.port)
            client.login(self.username, self._password)
            status, _ = client.select(self.folder, readonly=True)
            if status != "OK":
                raise ProviderError("IMAP folder could not be opened")
            status, data = client.uid("search", None, "UNSEEN")
            if status != "OK":
                raise ProviderError("IMAP search failed")
            uids = data[0].split()[-limit:]  # newest first in priority over backlog
            messages = []
            for uid in uids:
                status, parts = client.uid("fetch", uid, "(BODY.PEEK[])")
                if status == "OK" and parts and isinstance(parts[0], tuple):
                    messages.append(_safe_parse(parts[0][1], uid.decode()))
            client.logout()
        except (imaplib.IMAP4.error, OSError) as exc:
            # Server error text can echo credentials: report only the type.
            raise ProviderError(f"IMAP error ({type(exc).__name__})") from None
        yield from messages


def _http_get_json(url: str, headers: dict) -> dict:
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - fixed https URL
        return json.load(response)


class GmailAdapter:
    """Gmail REST API (scope gmail.readonly). The caller supplies a valid OAuth access token."""

    name = "gmail"
    BASE = "https://gmail.googleapis.com/gmail/v1/users/me/messages"

    def __init__(
        self,
        token_provider: Callable[[], str],
        query: str = "is:unread",
        transport: Callable[[str, dict], dict] = _http_get_json,
    ) -> None:
        self._token_provider, self.query, self._transport = token_provider, query, transport

    def fetch(self, limit: int = 50) -> Iterator[dict]:
        headers = {"Authorization": f"Bearer {self._token_provider()}"}
        try:
            params = urllib.parse.urlencode({"q": self.query, "maxResults": limit})
            listing = self._transport(f"{self.BASE}?{params}", headers)
            messages = []
            for item in listing.get("messages", [])[:limit]:
                ident = urllib.parse.quote(item["id"], safe="")
                full = self._transport(f"{self.BASE}/{ident}?format=raw", headers)
                encoded = full["raw"] + "=" * (-len(full["raw"]) % 4)
                message = _safe_parse(base64.urlsafe_b64decode(encoded), ident)
                if full.get("threadId") and "_error" not in message:
                    message["thread_id"] = f"gmail-{full['threadId']}"
                messages.append(message)
        except (OSError, KeyError, ValueError) as exc:
            raise ProviderError(f"Gmail error ({type(exc).__name__})") from None
        yield from messages
