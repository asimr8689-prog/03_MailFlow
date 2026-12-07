"""Input validation, sanitising, redaction, API keys and role-based access control."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser

from .errors import AuthenticationError, PermissionDenied, ValidationError

MAX_SUBJECT = 500
MAX_BODY = 100_000
MAX_RECIPIENTS = 100
MAX_ATTACHMENTS = 20
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024

ALLOWED_ATTACHMENTS = {
    "pdf": {"application/pdf"},
    "txt": {"text/plain"},
    "csv": {"text/csv", "text/plain", "application/vnd.ms-excel"},
    "png": {"image/png"},
    "jpg": {"image/jpeg"},
    "jpeg": {"image/jpeg"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    "xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    "ics": {"text/calendar"},
}
DANGEROUS_EXTENSIONS = {
    "exe",
    "bat",
    "cmd",
    "com",
    "scr",
    "js",
    "vbs",
    "ps1",
    "sh",
    "jar",
    "msi",
    "html",
    "htm",
    "svg",
    "docm",
    "xlsm",
    "iso",
    "lnk",
    "hta",
}

_ADDRESS = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")


def strip_unsafe(text: str) -> str:
    """Drop control and invisible formatting characters (keeps newline and tab)."""
    return "".join(
        ch for ch in text if ch in "\n\t" or unicodedata.category(ch) not in {"Cc", "Cf", "Cs"}
    )


def assert_header_safe(value: str, name: str) -> str:
    if any(ch in value for ch in "\r\n\0  \x0b\x0c\x85"):
        raise ValidationError(f"{name} contains line breaks (possible header injection)")
    return value


def validate_address(value: str, name: str = "address") -> str:
    value = assert_header_safe(value or "", name).strip()
    if len(value) > 254 or not _ADDRESS.match(value):
        raise ValidationError(f"invalid email {name}")
    local, domain = value.rsplit("@", 1)
    return f"{local}@{domain.lower()}"


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "iframe", "object", "template", "head"}
    BLOCK = {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)


def check_attachment(filename: str, content_type: str, size: int) -> dict:
    """Return sanitised metadata with an allow/block verdict. Content is never stored."""
    name = strip_unsafe(filename or "unnamed").replace("\\", "/").split("/")[-1]
    name = name.replace("\n", "").replace("\t", "").strip(" .")[:200] or "unnamed"
    content_type = strip_unsafe(content_type or "application/octet-stream").lower().strip()[:200]
    parts = name.lower().split(".")
    ext = parts[-1] if len(parts) > 1 else ""
    reason = ""
    if size < 0:
        reason = "invalid size"
    elif size > MAX_ATTACHMENT_BYTES:
        reason = "too large"
    elif ext in DANGEROUS_EXTENSIONS or any(p in DANGEROUS_EXTENSIONS for p in parts[1:-1]):
        reason = "dangerous file type"
    elif ext not in ALLOWED_ATTACHMENTS:
        reason = "file type not allowed"
    elif content_type not in ALLOWED_ATTACHMENTS[ext]:
        reason = "content type does not match extension"
    return {
        "filename": name,
        "content_type": content_type,
        "size": max(size, 0),
        "allowed": not reason,
        "reason": reason,
    }


_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(
        r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?token|"
        r"refresh[_-]?token|client[_-]?secret|authorization)([\"']?\s*[:=]\s*[\"']?)"
        r"(?!Bearer\b)[^\s\"',;&]+"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"\bya29\.[A-Za-z0-9_-]+"),
    re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^/\s:@]+:)[^/\s@]+(?=@)"),
]
_SECRET_KEYS = re.compile(r"(?i)password|passwd|secret|token|api[_-]?key|authorization|credential")


def redact(text: str) -> str:
    bearer, pair, sk, google, url = _SECRET_PATTERNS
    text = bearer.sub(r"\1 [REDACTED]", text)
    text = pair.sub(r"\1\2[REDACTED]", text)
    text = sk.sub("[REDACTED]", text)
    text = google.sub("[REDACTED]", text)
    return url.sub(r"\1[REDACTED]", text)


def redact_data(value):
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if _SECRET_KEYS.search(str(k)) else redact_data(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_data(v) for v in value]
    return redact(value) if isinstance(value, str) else value


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        if record.exc_info:  # tracebacks may carry secrets; keep only the type
            record.msg += f" [{record.exc_info[0].__name__}]"
            record.exc_info = record.exc_text = None
        return True


# Applies to every entry point (API, worker, CLI): all engine code logs to this logger.
logging.getLogger("mailflow").addFilter(RedactingFilter())

ROLE_PERMISSIONS = {
    "viewer": {"read"},
    "agent": {"read", "ingest", "draft", "followup"},
    "reviewer": {"read", "ingest", "draft", "followup", "approve", "send"},
    "admin": {"read", "ingest", "draft", "followup", "approve", "send", "audit", "admin"},
}


@dataclass(frozen=True)
class Principal:
    name: str
    role: str

    def require(self, permission: str) -> None:
        if permission not in ROLE_PERMISSIONS.get(self.role, set()):
            raise PermissionDenied(f"role '{self.role}' lacks '{permission}' permission")


SYSTEM = Principal("system", "agent")


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


def authenticate(api_key: str, key_table: dict) -> Principal:
    """`key_table` maps sha256(api key) -> {"name": ..., "role": ...}. Keys are random tokens."""
    if api_key:
        digest = hash_key(api_key)
        for stored, info in key_table.items():
            if hmac.compare_digest(stored, digest) and info.get("role") in ROLE_PERMISSIONS:
                return Principal(info["name"], info["role"])
    raise AuthenticationError("invalid or missing API key")
