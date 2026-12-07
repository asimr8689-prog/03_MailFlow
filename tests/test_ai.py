import json

import pytest

from mailflow.core import dates, parsing
from mailflow.core.ai import MockProvider, OpenAICompatibleProvider
from mailflow.core.errors import ProviderError, ValidationError
from mailflow.core.models import AIUsage, Analysis

from .conftest import START

CASES = [
    ("Question about plans", "I was wondering whether you offer annual plans.", "inquiry"),
    ("App crash", "The app keeps crashing with an error and I cannot work.", "support"),
    ("Quote request", "We want to buy 10 licences, please send pricing.", "sales"),
    ("Complaint", "I am very disappointed, this is unacceptable.", "complaint"),
    ("Invoice INV-9", "The amount due is $40.00.", "invoice"),
    ("Meeting", "Are you available to meet and schedule a call?", "meeting"),
    ("You have won the lottery", "Claim your prize, click here.", "spam"),
    ("Photos", "Here are the pictures from the weekend.", "other"),
]


def analyse(message, **kw):
    return MockProvider().analyze(parsing.normalize(message(**kw)))


@pytest.mark.parametrize("subject,body,expected", CASES)
def test_classification(message, subject, body, expected):
    result = analyse(message, subject=subject, body=body)
    assert result.category == expected
    assert result.is_mock and result.provider == "mock"


@pytest.mark.parametrize(
    "body,priority",
    [
        ("This is urgent, our system is down.", "urgent"),
        ("This is important for us.", "high"),
        ("No rush, whenever you can.", "low"),
        ("It is not urgent.", "low"),
        ("Here is an update.", "normal"),
    ],
)
def test_priority(message, body, priority):
    assert analyse(message, subject="Update", body=body).priority == priority


def test_sentiment_and_intent(message):
    angry = analyse(message, subject="Complaint", body="This is unacceptable and terrible.")
    assert (angry.sentiment, angry.intent) == ("negative", "report_dissatisfaction")
    assert analyse(message, subject="Hi", body="Thank you, great work!").sentiment == "positive"


def test_entities_tasks_deadline_meeting(message):
    result = analyse(
        message,
        subject="Meeting",
        body="Please send the report by December 10. Call +1 415 555 0134 or mail bo@x.io. "
        "Invoice INV-77 is $1,200.50. Could we schedule a meeting next Monday?",
    )
    found = {(e["type"], e["value"]) for e in result.entities}
    assert {
        ("phone", "+1 415 555 0134"),
        ("email", "bo@x.io"),
        ("invoice_number", "INV-77"),
        ("money", "$1,200.50"),
    } <= found
    assert any("send the report" in t["description"] for t in result.tasks)
    assert result.deadlines[0]["due_at"].startswith("2026-12-10T17:00")
    assert result.meeting["when_phrase"].lower() == "next monday"


def test_nothing_is_invented_for_sparse_email(message):
    result = analyse(message, subject="Hello", body="Just saying hello.", sender_name="")
    assert result.entities == [] and result.tasks == [] and result.deadlines == []
    assert result.meeting is None


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("by 2026-12-20", "2026-12-20"),
        ("before January 5", "2027-01-05"),
        ("by tomorrow", "2026-12-04"),
        ("by Friday", "2026-12-04"),
        ("by Thursday", "2026-12-10"),
        ("within 48 hours", "2026-12-05"),
        ("by end of month", "2026-12-31"),
    ],
)
def test_deadline_resolution(phrase, expected):
    assert dates.resolve(phrase, START).date().isoformat() == expected


def test_invalid_date_is_not_guessed():
    assert dates.resolve("by February 30", START) is None


def fake_model(content, usage=None):
    def transport(url, headers, payload):
        return {"choices": [{"message": {"content": content}}], "usage": usage or {}}

    return transport


def test_real_provider_output_is_grounded_and_costed(message):
    content = json.dumps(
        {
            "category": "sales",
            "priority": "extreme",
            "summary": "Asks about plans.",
            "entities": [
                {"type": "plan", "value": "annual plans"},
                {"type": "phone", "value": "555-000-9999"},
            ],
            "deadlines": [{"phrase": "by Friday"}],
            "meeting": {"evidence": "let us meet at noon"},
        }
    )
    provider = OpenAICompatibleProvider(
        "test-key",
        "test-model",
        input_cost_per_million=1.0,
        output_cost_per_million=2.0,
        transport=fake_model(content, {"prompt_tokens": 1000, "completion_tokens": 500}),
    )
    result = provider.analyze(parsing.normalize(message()))
    assert not result.is_mock and result.model == "test-model"
    assert result.priority == "normal"
    assert [e["value"] for e in result.entities] == ["annual plans"]
    assert result.deadlines == [] and result.meeting is None
    assert result.usage.estimated_cost_usd == pytest.approx(0.002)
    assert "test-key" not in repr(provider)


def test_cost_unknown_without_prices(message):
    provider = OpenAICompatibleProvider(
        "k", "m", transport=fake_model('{"category":"other","priority":"low"}', {})
    )
    assert provider.analyze(parsing.normalize(message())).usage.estimated_cost_usd is None


def test_bad_model_output_raises(message):
    provider = OpenAICompatibleProvider("k", "m", transport=fake_model("not json"))
    with pytest.raises(ProviderError):
        provider.analyze(parsing.normalize(message()))


def test_insecure_model_url_rejected():
    with pytest.raises(ValidationError):
        OpenAICompatibleProvider("k", "m", base_url="http://models.example.com/v1")


def test_fallback_to_mock_is_labelled(service, message):
    service.provider = OpenAICompatibleProvider("k", "m", transport=fake_model("junk"))
    email = service.ingest(message()).email
    analysis = service.repo.find(Analysis)[0]
    assert analysis.is_mock and analysis.fallback_reason
    assert "ai_provider_fallback" in email.human_reasons
    assert any(not u.success and not u.is_mock for u in service.repo.find(AIUsage))
