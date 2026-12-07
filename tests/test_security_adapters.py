import base64
import logging

import pytest

from mailflow.core.adapters import GmailAdapter, IMAPAdapter
from mailflow.core.config import Settings
from mailflow.core.errors import AuthenticationError, ProviderError, ValidationError
from mailflow.core.security import RedactingFilter, authenticate, hash_key, redact, redact_data
from mailflow.core.sending import WebhookNotifier

RAW = b"From: a@example.com\nTo: b@example.com\nSubject: hi\nMessage-ID: <9@x>\n\nhello"


@pytest.mark.parametrize(
    "text",
    [
        "password=hunter2secret",
        'api_key: "abcd1234efgh"',
        "Authorization: Bearer abc.def.ghijklmnop",
        "token ya29.hunter2secretvalue",
        "key sk-hunter2secret123456",
        "postgresql://user:hunter2secret@db/x",
    ],
)
def test_secrets_redacted(text):
    out = redact(text)
    assert "[REDACTED]" in out
    for secret in ("hunter2", "abcd1234", "abc.def"):
        assert secret not in out


def test_nested_redaction_and_log_filter():
    assert redact_data({"a": {"client_secret": "zzz"}})["a"]["client_secret"] == "[REDACTED]"
    record = logging.LogRecord("x", 20, "", 0, "password=%s", ("topsecret",), None)
    RedactingFilter().filter(record)
    assert "topsecret" not in record.getMessage()


def test_api_key_authentication():
    table = {hash_key("good-key"): {"name": "a", "role": "viewer"}}
    assert authenticate("good-key", table).role == "viewer"
    for bad in ("", "wrong"):
        with pytest.raises(AuthenticationError):
            authenticate(bad, table)
    with pytest.raises(AuthenticationError):
        authenticate("good-key", {})


def test_malformed_key_config_rejected():
    with pytest.raises(ValidationError):
        Settings(env={"MAILFLOW_API_KEYS": '{"x": {"role": "god", "name": "a"}}'}).api_keys()
    assert "s3cret" not in repr(Settings(env={"SMTP_PASSWORD": "s3cret"}))


class FakeIMAP:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    def __call__(self, host, port):
        return self

    def login(self, user, password):
        if self.fail:
            raise OSError(f"bad password {password}")

    def select(self, folder, readonly):
        self.calls.append(("select", readonly))
        return "OK", [b"1"]

    def uid(self, command, *args):
        self.calls.append((command, *args))
        return ("OK", [b"7"]) if command == "search" else ("OK", [(b"7", RAW)])

    def logout(self):
        pass


def test_imap_adapter_is_read_only():
    fake = FakeIMAP()
    adapter = IMAPAdapter("h", "u", "pw", client_factory=fake)
    assert [m["message_id"] for m in adapter.fetch()] == ["<9@x>"]
    assert ("select", True) in fake.calls
    assert ("fetch", b"7", "(BODY.PEEK[])") in fake.calls


def test_imap_errors_do_not_leak_password():
    adapter = IMAPAdapter("h", "u", "s3cretpw", client_factory=FakeIMAP(fail=True))
    with pytest.raises(ProviderError) as info:
        list(adapter.fetch())
    assert "s3cretpw" not in str(info.value) + repr(adapter)


def test_gmail_adapter_decodes_raw_messages():
    def transport(url, headers):
        assert headers["Authorization"] == "Bearer t"
        if "format=raw" in url:
            return {"raw": base64.urlsafe_b64encode(RAW).decode().rstrip("="), "threadId": "T1"}
        return {"messages": [{"id": "abc"}]}

    message = next(GmailAdapter(lambda: "t", transport=transport).fetch())
    assert message["subject"] == "hi" and message["thread_id"] == "gmail-T1"


def test_webhook_requires_https():
    with pytest.raises(ValueError):
        WebhookNotifier("http://example.com/hook")


def test_engine_logger_redacts_without_api_setup(caplog):
    logging.getLogger("mailflow").warning("password=%s", "topsecret")
    assert "topsecret" not in caplog.text
