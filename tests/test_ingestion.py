import pytest

from mailflow.core import parsing, security
from mailflow.core.errors import ValidationError
from mailflow.core.models import Email


def test_parse_sample_with_attachment(samples):
    data = parsing.parse_mime((samples / "04_invoice.eml").read_bytes())
    email = parsing.normalize(data)
    assert email.sender == "billing@northwind.example"
    assert email.sender_name == "Northwind Billing"
    assert email.recipients == ["accounts@mailflow.example"]
    assert email.message_id == "invoice-004@northwind.example"
    assert email.attachments[0]["allowed"] and email.attachments[0]["size"] > 0
    assert "USD 1,250.00" in email.body


def test_html_is_converted_and_scripts_removed(message):
    email = parsing.normalize(
        message(body="", html_body="<p>Hello</p><script>steal()</script><div>World</div>")
    )
    assert "Hello" in email.body and "World" in email.body and "steal" not in email.body


def test_control_and_bidi_characters_removed(message):
    email = parsing.normalize(message(body="pay‮load\x00 here"))
    assert email.body == "payload here"


@pytest.mark.parametrize(
    "field,value",
    [
        ("subject", "Hi\r\nBcc: victim@example.com"),
        ("sender", "a@example.com\nBcc: b@example.com"),
        ("sender_name", "x\rTo: y"),
        ("sender", "not-an-address"),
        ("recipients", []),
        ("sent_at", "yesterday-ish"),
    ],
)
def test_invalid_or_injected_headers_rejected(message, field, value):
    with pytest.raises(ValidationError):
        parsing.normalize(message(**{field: value}))


def test_thread_id_from_references():
    raw = (
        b"From: a@example.com\nTo: b@example.com\nSubject: Re: x\nMessage-ID: <2@x>\n"
        b"References: <1@x>\nIn-Reply-To: <1@x>\n\nbody"
    )
    assert parsing.parse_mime(raw)["thread_id"] == "1@x"


@pytest.mark.parametrize(
    "name,ctype,size,allowed",
    [
        ("report.pdf", "application/pdf", 100, True),
        ("run.exe", "application/octet-stream", 100, False),
        ("invoice.exe.pdf", "application/pdf", 100, False),
        ("report.pdf", "text/html", 100, False),
        ("big.pdf", "application/pdf", security.MAX_ATTACHMENT_BYTES + 1, False),
        ("noextension", "text/plain", 1, False),
    ],
)
def test_attachment_restrictions(name, ctype, size, allowed):
    assert security.check_attachment(name, ctype, size)["allowed"] is allowed


def test_attachment_path_is_stripped():
    meta = security.check_attachment("..\\..\\etc/notes.txt", "text/plain", 1)
    assert meta["filename"] == "notes.txt"


def test_duplicate_message_processed_once(service, message):
    first = service.ingest(message())
    second = service.ingest(message(body="changed body, same identifier"))
    assert second.duplicate and second.email.id == first.email.id
    assert len(service.repo.find(Email)) == 1


def test_same_message_id_from_other_sender_is_not_suppressed(service, message):
    service.ingest(message())
    assert not service.ingest(message(sender="other@example.org")).duplicate


def test_missing_message_id_gets_stable_one(service, message):
    first = service.ingest(message(message_id=""))
    assert first.email.message_id.startswith("generated-")
    assert service.ingest(message(message_id="")).duplicate


def test_failed_processing_can_be_retried(service, message):
    good = service.rules.evaluate
    service.rules.evaluate = lambda *a: (_ for _ in ()).throw(RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        service.ingest(message())
    assert service.repo.find(Email)[0].status == "failed"
    service.rules.evaluate = good
    result = service.ingest(message())
    assert not result.duplicate and result.email.status == "processed"
