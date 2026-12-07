"""Configurable routing rules, loaded from JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ValidationError
from .models import Analysis, Category, Email, Priority, Tone

CONDITIONS = {
    "category",
    "priority",
    "sentiment",
    "has_meeting",
    "has_deadline",
    "sender_domain",
    "flag",
    "max_confidence",
}
ACTIONS = {"queue", "require_human", "escalate", "notify", "draft_tone", "follow_up_hours"}


@dataclass
class Decision:
    queue: str
    require_human: bool = False
    reasons: list = field(default_factory=list)
    escalate: bool = False
    notify: list = field(default_factory=list)
    draft_tone: str | None = None
    follow_up_hours: float | None = None
    matched: list = field(default_factory=list)


class RuleEngine:
    """Rules are evaluated in order. The first match to set queue/tone/hours wins;
    require_human, escalate and notify accumulate. `stop` ends evaluation."""

    def __init__(self, config: dict) -> None:
        self.default_queue = config.get("default_queue", "general")
        self.rules = config.get("rules", [])
        for rule in self.rules:
            name = rule.get("name")
            if not name:
                raise ValidationError("every rule needs a name")
            unknown = set(rule.get("when", {})) - CONDITIONS
            unknown |= set(rule.get("then", {})) - ACTIONS
            if unknown:
                raise ValidationError(f"rule '{name}': unknown keys {sorted(unknown)}")
            for key, allowed in (("category", set(Category)), ("priority", set(Priority))):
                values = rule.get("when", {}).get(key, [])
                if not isinstance(values, list) or set(values) - allowed:
                    raise ValidationError(f"rule '{name}': {key} must be a list of valid values")
            tone = rule.get("then", {}).get("draft_tone")
            if tone and tone not in set(Tone):
                raise ValidationError(f"rule '{name}': unknown tone")

    @classmethod
    def from_file(cls, path: str | Path) -> RuleEngine:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    @staticmethod
    def _matches(when: dict, email: Email, analysis: Analysis) -> bool:
        checks = {
            "category": lambda v: analysis.category in v,
            "priority": lambda v: analysis.priority in v,
            "sentiment": lambda v: analysis.sentiment == v,
            "has_meeting": lambda v: bool(analysis.meeting) == v,
            "has_deadline": lambda v: bool(analysis.deadlines) == v,
            "sender_domain": lambda v: email.sender.rsplit("@", 1)[1].lower() == v.lower(),
            "flag": lambda v: v in email.flags,
            "max_confidence": lambda v: analysis.confidence <= v,
        }
        return all(checks[key](value) for key, value in when.items())

    def evaluate(self, email: Email, analysis: Analysis) -> Decision:
        decision = Decision(queue="")
        for rule in self.rules:
            if not self._matches(rule.get("when", {}), email, analysis):
                continue
            then = rule.get("then", {})
            decision.matched.append(rule["name"])
            decision.queue = decision.queue or then.get("queue", "")
            decision.draft_tone = decision.draft_tone or then.get("draft_tone")
            if decision.follow_up_hours is None:
                decision.follow_up_hours = then.get("follow_up_hours")
            if then.get("require_human"):
                decision.require_human = True
                decision.reasons.append(rule["name"])
            decision.escalate = decision.escalate or bool(then.get("escalate"))
            for channel in then.get("notify", []):
                if channel not in decision.notify:
                    decision.notify.append(channel)
            if rule.get("stop"):
                break
        decision.queue = decision.queue or self.default_queue
        return decision
