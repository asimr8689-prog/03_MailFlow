"""Turn raw RFC 5322 messages or plain dicts into the standard Email record."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime

from . import security as sec
from .errors import ValidationError
from .models import Email, utcnow

MAX_RAW_BYTES = 25 * 1024 * 1024
_MSG_ID = re.compile(r"<([^<>\s]{1,500})>")


def _clean_line(value: str, limit: int) -> str:
    return " ".join(sec.strip_unsafe(value or "").split())[:limit]


def normalize(data: dict, source: str = "api", now: datetime | None = None) -> Email:
    """Validate and normalise a standard message dict."""
    now = now or utcnow()
    flags: list[str] = []
    sender = sec.validate_address(data.get("sender", ""), "sender")
    raw_recipients = data.get("recipients") or []
    if isinstance(raw_recipients, str):
        raw_recipients = [raw_recipients]
    if not raw_recipients or len(raw_recipients) > sec.MAX_RECIPIENTS:
        raise ValidationError(f"between 1 and {sec.MAX_RECIPIENTS} recipients required")
    recipients = [sec.validate_address(r, "recipient") for r in raw_recipients]

    subject_raw = sec.assert_header_safe(data.get("subject") or "", "subject")
    subject = _clean_line(subject_raw, sec.MAX_SUBJECT)
    sender_name = _clean_line(
        sec.assert_header_safe(data.get("sender_name") or "", "sender_name"), 200
    )

    body = data.get("body") or ""
    if not body.strip() and data.get("html_body"):
        body = sec.html_to_text(data["html_body"][: sec.MAX_BODY * 4])
        flags.append("converted_from_html")
    body = sec.strip_unsafe(body.replace("\r\n", "\n").replace("\r", "\n"))
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if len(body) > sec.MAX_BODY:
        body, _ = body[: sec.MAX_BODY], flags.append("body_truncated")
    if not subject and not body:
        raise ValidationError("message has neither subject nor body")

    attachments = data.get("attachments") or []
    if len(attachments) > sec.MAX_ATTACHMENTS:
        raise ValidationError("too many attachments")
    checked = [
        sec.check_attachment(
            a.get("filename", ""), a.get("content_type", ""), int(a.get("size", 0))
        )
        for a in attachments
    ]
    if any(not a["allowed"] for a in checked):
        flags.append("blocked_attachment")

    sent_at = data.get("sent_at") or now
    if isinstance(sent_at, str):
        try:
            sent_at = datetime.fromisoformat(sent_at)
        except ValueError as exc:
            raise ValidationError("sent_at must be ISO 8601") from exc
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=UTC)

    message_id = _clean_line(str(data.get("message_id") or "").strip(" <>"), 500)
    if not message_id:
        stamp = str(data.get("sent_at") or "")
        seed = "\x1f".join([sender, ",".join(recipients), subject, stamp, body])
        message_id = f"generated-{hashlib.sha256(seed.encode()).hexdigest()[:32]}"
        flags.append("generated_message_id")
    thread_id = _clean_line(str(data.get("thread_id") or "").strip(" <>"), 500) or message_id
    # Scoped by sender so a third party reusing a Message-ID cannot suppress someone's mail.
    dedupe_key = hashlib.sha256(f"{sender.lower()}\x1f{message_id}".encode()).hexdigest()

    return Email(
        dedupe_key=dedupe_key,
        message_id=message_id,
        thread_id=thread_id,
        sender=sender,
        sender_name=sender_name,
        recipients=recipients,
        subject=subject,
        body=body,
        attachments=checked,
        flags=flags,
        sent_at=sent_at,
        received_at=now,
        created_at=now,
        source=source,
    )


def parse_mime(raw: bytes) -> dict:
    """Parse raw .eml bytes into a standard message dict. Attachment bytes are discarded."""
    if len(raw) > MAX_RAW_BYTES:
        raise ValidationError("raw message too large")
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        from_pairs = getaddresses([str(msg.get("From", ""))])
        name, sender = from_pairs[0] if from_pairs else ("", "")
        recipients = [
            a
            for _, a in getaddresses([str(v) for h in ("To", "Cc") for v in msg.get_all(h, [])])
            if a
        ]
        plain, html, attachments = [], [], []
        for part in msg.walk():
            if part.is_multipart():
                continue
            filename = part.get_filename()
            ctype = part.get_content_type()
            if filename or part.get_content_disposition() == "attachment":
                payload = part.get_payload(decode=True) or b""
                attachments.append(
                    {"filename": filename or "unnamed", "content_type": ctype, "size": len(payload)}
                )
            elif ctype in ("text/plain", "text/html"):
                payload = part.get_payload(decode=True) or b""
                try:
                    text = payload.decode(part.get_content_charset() or "utf-8", "replace")
                except LookupError:
                    text = payload.decode("utf-8", "replace")
                (plain if ctype == "text/plain" else html).append(text)
        sent_at = None
        if msg.get("Date"):
            try:
                sent_at = parsedate_to_datetime(str(msg["Date"]))
            except (TypeError, ValueError):
                sent_at = None
        message_id = str(msg.get("Message-ID", "")).strip()
        refs = _MSG_ID.findall(f"{msg.get('References', '')} {msg.get('In-Reply-To', '')}")
        return {
            "message_id": message_id,
            "thread_id": refs[0] if refs else "",
            "sender": sender,
            "sender_name": " ".join(name.split()),
            "recipients": recipients,
            "subject": " ".join(str(msg.get("Subject", "")).split()),
            "body": "\n".join(plain),
            "html_body": "\n".join(html),
            "sent_at": sent_at,
            "attachments": attachments,
        }
    except ValidationError:
        raise
    except Exception as exc:  # the stdlib parser can raise many types on hostile input
        raise ValidationError(f"could not parse message ({type(exc).__name__})") from exc
