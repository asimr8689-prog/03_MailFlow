"""Outbound transports and notification adapters."""

from __future__ import annotations

import json
import logging
import smtplib
import ssl
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Protocol

from .errors import SendNotAttempted, SendUncertain
from .security import assert_header_safe, validate_address

log = logging.getLogger("mailflow")


@dataclass(frozen=True)
class OutboundMessage:
    to_address: str
    subject: str
    body: str
    in_reply_to: str = ""


def build_mime(message: OutboundMessage, from_address: str) -> EmailMessage:
    mime = EmailMessage()
    mime["From"] = validate_address(from_address, "from")
    mime["To"] = validate_address(message.to_address, "to")
    mime["Subject"] = assert_header_safe(message.subject, "subject")
    mime["Message-ID"] = make_msgid()
    if message.in_reply_to and not message.in_reply_to.startswith(("generated-", "gmail-")):
        reference = f"<{assert_header_safe(message.in_reply_to, 'in_reply_to')}>"
        mime["In-Reply-To"] = reference
        mime["References"] = reference
    mime.set_content(message.body)
    return mime


class Sender(Protocol):
    name: str
    is_live: bool

    def send(self, message: OutboundMessage) -> str: ...


class DryRunSender:
    """Default. Records messages in memory; nothing leaves the process."""

    name = "dry-run"
    is_live = False

    def __init__(self, from_address: str = "support@example.com") -> None:
        self.from_address = from_address
        self.outbox: list[EmailMessage] = []

    def send(self, message: OutboundMessage) -> str:
        mime = build_mime(message, self.from_address)
        self.outbox.append(mime)
        return f"dry-run:{mime['Message-ID']}"


class SMTPSender:
    """Optional STARTTLS SMTP transport. Only tested against fakes."""

    name = "smtp"
    is_live = True

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        from_address: str,
        factory: Callable = smtplib.SMTP,
    ) -> None:
        self.host, self.port, self.username = host, port, username
        self._password, self.from_address, self._factory = password, from_address, factory

    def send(self, message: OutboundMessage) -> str:
        mime = build_mime(message, self.from_address)
        try:
            client = self._factory(self.host, self.port, timeout=30)
            client.starttls(context=ssl.create_default_context())
            client.login(self.username, self._password)
        except (smtplib.SMTPException, OSError) as exc:
            raise SendNotAttempted(f"SMTP connection failed ({type(exc).__name__})") from None
        try:
            client.send_message(mime)
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as exc:
            raise SendNotAttempted(f"SMTP refused ({type(exc).__name__})") from None
        except (smtplib.SMTPException, OSError) as exc:
            raise SendUncertain(f"SMTP failed during delivery ({type(exc).__name__})") from None
        try:
            client.quit()
        except (smtplib.SMTPException, OSError):
            log.warning("SMTP quit failed after successful delivery")
        return str(mime["Message-ID"])


class Notifier(Protocol):
    def notify(self, subject: str, email_id: str) -> None: ...


class MemoryNotifier:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def notify(self, subject: str, email_id: str) -> None:
        self.messages.append((subject, email_id))


class LogNotifier:
    def notify(self, subject: str, email_id: str) -> None:
        log.warning("notification email_id=%s subject=%s", email_id, subject)


class WebhookNotifier:
    """Posts {"text", "email_id"} to a configured https webhook. No email body is sent."""

    def __init__(self, url: str, opener: Callable = urllib.request.urlopen) -> None:
        if not url.startswith("https://"):
            raise ValueError("webhook URL must use https")
        self._url, self._opener = url, opener

    def notify(self, subject: str, email_id: str) -> None:
        request = urllib.request.Request(
            self._url,
            data=json.dumps({"text": subject, "email_id": email_id}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self._opener(request, timeout=10):
            pass
