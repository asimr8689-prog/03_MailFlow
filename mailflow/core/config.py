"""Environment-based settings and the service factory. Secrets are never given reprs."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .ai import MockProvider, OpenAICompatibleProvider
from .errors import ValidationError
from .repository import Repository
from .rules import RuleEngine
from .security import ROLE_PERMISSIONS
from .sending import DryRunSender, LogNotifier, SMTPSender, WebhookNotifier
from .service import MailFlowService

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Settings:
    env: dict = field(default_factory=lambda: dict(os.environ), repr=False)

    def get(self, name: str, default: str = "") -> str:
        return self.env.get(name) or default

    @property
    def database_url(self) -> str:
        return self.get("DATABASE_URL", "postgresql+psycopg://mailflow@localhost:5432/mailflow")

    @property
    def cors_origins(self) -> list[str]:
        return [
            o.strip() for o in self.get("MAILFLOW_CORS_ORIGINS", "http://localhost:5173").split(",")
        ]

    def api_keys(self) -> dict:
        """MAILFLOW_API_KEYS = {"<sha256 of key>": {"name": "...", "role": "..."}}"""
        try:
            table = json.loads(self.get("MAILFLOW_API_KEYS", "{}"))
            for info in table.values():
                if info["role"] not in ROLE_PERMISSIONS or not info["name"]:
                    raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ValidationError("MAILFLOW_API_KEYS is malformed") from None
        return table


def build_service(repo: Repository, settings: Settings | None = None) -> MailFlowService:
    s = settings or Settings()
    if s.get("MAILFLOW_AI_PROVIDER", "mock") == "mock":
        provider = MockProvider()
    elif s.get("MAILFLOW_AI_PROVIDER") == "openai-compatible":
        cost_in, cost_out = (
            s.get("LLM_INPUT_COST_PER_MILLION"),
            s.get("LLM_OUTPUT_COST_PER_MILLION"),
        )
        provider = OpenAICompatibleProvider(
            s.get("LLM_API_KEY"),
            s.get("LLM_MODEL"),
            s.get("LLM_BASE_URL", "https://api.openai.com/v1"),
            float(cost_in) if cost_in else None,
            float(cost_out) if cost_out else None,
        )
    else:
        raise ValidationError("MAILFLOW_AI_PROVIDER must be 'mock' or 'openai-compatible'")
    from_address = s.get("MAILFLOW_FROM_ADDRESS", "support@example.com")
    if s.get("MAILFLOW_SENDER", "dry-run") == "smtp":
        sender = SMTPSender(
            s.get("SMTP_HOST"),
            int(s.get("SMTP_PORT", "587")),
            s.get("SMTP_USERNAME"),
            s.get("SMTP_PASSWORD"),
            from_address,
        )
    else:
        sender = DryRunSender(from_address)
    webhook = s.get("MAILFLOW_WEBHOOK_URL")
    notifier = WebhookNotifier(webhook) if webhook else LogNotifier()
    channels = ("escalations", "reminders", "finance", "support", "sales")
    return MailFlowService(
        repo,
        RuleEngine.from_file(s.get("MAILFLOW_RULES_PATH", str(ROOT / "config" / "rules.json"))),
        provider=provider,
        sender=sender,
        notifiers={name: notifier for name in channels},
        sending_enabled=s.get("MAILFLOW_SENDING_ENABLED", "false").lower() == "true",
        signature=s.get("MAILFLOW_SIGNATURE", "The Support Team"),
    )
