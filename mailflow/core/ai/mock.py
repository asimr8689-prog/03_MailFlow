"""Offline, deterministic rule-based provider. Its results are always labelled as mock."""

from __future__ import annotations

import re

from .. import dates
from ..models import Category, Email, Priority, Tone
from .base import AnalysisResult, DraftRequest, DraftResult, ground

# (pattern, weight); subject matches count double.
CATEGORY_RULES = {
    Category.SPAM: [
        (r"\b(lottery|jackpot|you(?:'ve| have) won|claim your (?:prize|reward))\b", 5),
        (r"\b(crypto giveaway|wire transfer fee|100% free|act now|click here)\b", 3),
        (r"\b(unsubscribe|limited time offer)\b", 1),
    ],
    Category.COMPLAINT: [
        (r"\b(complain(?:t|ing)?|unacceptable|disappointed|furious|angry|terrible|worst)\b", 4),
        (r"\b(refund|cancel (?:my|our) (?:account|contract|subscription)|escalate)\b", 2),
        (r"\b(still not|again|third time)\b", 1),
    ],
    Category.INVOICE: [
        (r"\b(invoice|inv-\d+)\b", 4),
        (r"\b(amount due|payment due|billing|remittance|purchase order|receipt)\b", 2),
    ],
    Category.MEETING: [
        (r"\b(meeting|meet|schedule a (?:call|demo)|calendar invite|reschedule)\b", 3),
        (r"\b(availability|are you (?:free|available)|zoom|google meet|teams call)\b", 2),
    ],
    Category.SUPPORT: [
        (r"\b(error|bug|crash(?:es|ed|ing)?|not working|broken|cannot|can't|unable to)\b", 3),
        (r"\b(help|issue|problem|password reset|log ?in|support)\b", 2),
    ],
    Category.SALES: [
        (r"\b(quote|quotation|pricing|purchase|buy|upgrade|licen[cs]es?|proposal)\b", 3),
        (r"\b(demo|discount|enterprise plan|trial)\b", 2),
    ],
    Category.INQUIRY: [
        (r"\b(question|wondering|inquir(?:y|e|ing)|enquir(?:y|e|ing)|information about)\b", 3),
        (r"\b(do you|could you tell|can you tell|how (?:do|does|much)|is it possible)\b", 2),
    ],
}
URGENT = r"\b(urgent(?:ly)?|asap|immediately|emergency|critical|system (?:is )?down|outage)\b"
HIGH = r"\b(important|high priority|as soon as possible|overdue|by (?:today|tomorrow|end of day))\b"
LOW = r"\b(no rush|whenever you (?:can|get)|fyi|for your information|newsletter)\b"
NEGATIVE = (
    r"\b(unacceptable|disappointed|furious|angry|terrible|worst|frustrat\w+|broken|fail\w*)\b"
)
POSITIVE = r"\b(thank(?:s| you)|great|appreciate\w*|excellent|happy|love|pleased)\b"
INTENTS = {
    Category.INQUIRY: "request_information",
    Category.SUPPORT: "request_help",
    Category.SALES: "explore_purchase",
    Category.COMPLAINT: "report_dissatisfaction",
    Category.INVOICE: "billing",
    Category.MEETING: "schedule_meeting",
    Category.SPAM: "unsolicited",
    Category.OTHER: "unknown",
}
ENTITY_PATTERNS = {
    "email": r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b",
    "phone": r"(?<![\w-])\+?\d[\d ()-]{7,}\d(?![\w-])",
    "money": r"(?:[$€£]\s?\d[\d,]*(?:\.\d{2})?|\b(?:USD|EUR|GBP|PKR)\s?\d[\d,]*(?:\.\d{2})?)",
    "invoice_number": r"\bINV-\d[\w-]*\b",
    "order_number": r"\bORD-\d[\w-]*\b",
    "url": r"\bhttps?://[^\s<>\")]+",
}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


class MockProvider:
    name = "mock"

    def analyze(self, email: Email) -> AnalysisResult:
        subject, body = email.subject, email.body
        text = f"{subject}\n{body}"
        scores = {}
        for category, rules in CATEGORY_RULES.items():
            scores[category] = sum(
                weight * (2 * bool(re.search(p, subject, re.I)) + bool(re.search(p, body, re.I)))
                for p, weight in rules
            )
        best = max(scores, key=scores.get)
        total = sum(scores.values())
        category = best if scores[best] >= 3 else Category.OTHER
        confidence = round(min(0.95, scores[best] / total), 2) if total else 0.2

        if category == Category.SPAM:
            priority = Priority.LOW
        elif re.search(URGENT, text, re.I) and not re.search(r"\bnot urgent\b", text, re.I):
            priority = Priority.URGENT
        elif category == Category.COMPLAINT or re.search(HIGH, text, re.I):
            priority = Priority.HIGH
        elif re.search(LOW, text, re.I) or re.search(r"\bnot urgent\b", text, re.I):
            priority = Priority.LOW
        else:
            priority = Priority.NORMAL

        negative = len(re.findall(NEGATIVE, text, re.I))
        positive = len(re.findall(POSITIVE, text, re.I))
        if category == Category.COMPLAINT or negative > positive:
            sentiment = "negative"
        elif positive > negative:
            sentiment = "positive"
        else:
            sentiment = "neutral"

        entities, seen = [], set()
        for kind, pattern in ENTITY_PATTERNS.items():
            for match in re.finditer(pattern, text, 0 if kind.endswith("number") else re.I):
                value = match.group().rstrip(".,")
                if kind == "phone" and (
                    re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) or sum(c.isdigit() for c in value) < 9
                ):
                    continue
                if (kind, value) not in seen:
                    seen.add((kind, value))
                    entities.append({"type": kind, "value": value})
        if email.sender_name:
            entities.append({"type": "contact_name", "value": email.sender_name})

        tasks, meeting = [], None
        for sentence in _sentences(body):
            if category != Category.SPAM and re.search(
                r"\b(please|could you|can you|kindly|we need you to|need to)\b", sentence, re.I
            ):
                tasks.append({"description": sentence})
            if (
                meeting is None
                and category != Category.SPAM
                and re.search(r"\b(meet|meeting|call|demo)\b", sentence, re.I)
                and re.search(
                    r"\b(schedule|arrange|set up|can we|could we|shall we|let's|available|"
                    r"availability|join|invite|reschedule)\b",
                    sentence,
                    re.I,
                )
            ):
                when = dates.DATE_MENTION.search(sentence)
                meeting = {"evidence": sentence, "when_phrase": when.group() if when else None}

        deadlines = (
            []
            if category == Category.SPAM
            else [{"phrase": m.group()} for m in dates.DEADLINE.finditer(text)]
        )
        content = [
            s
            for s in _sentences(body)
            if not re.match(r"(?i)^(hi|hello|dear|regards|best|thanks|sincerely)\b.{0,30}$", s)
        ]
        summary = " ".join(content[:2]) or subject
        if len(summary) > 280:
            summary = summary[:277].rsplit(" ", 1)[0] + "..."

        result = AnalysisResult(
            category=category,
            priority=priority,
            sentiment=sentiment,
            intent=INTENTS[category],
            confidence=confidence,
            summary=summary,
            entities=entities,
            tasks=tasks,
            deadlines=deadlines,
            meeting=meeting,
        )
        return ground(result, email)

    def draft_reply(self, request: DraftRequest) -> DraftResult:
        email = request.email
        full = email.sender_name.strip()
        first = full.split()[0] if full else ""
        topic = re.sub(r"(?i)^(?:(?:re|fwd?):\s*)+", "", email.subject).strip() or "your message"
        greeting = {
            Tone.PROFESSIONAL: f"Hello {first}".strip(),
            Tone.FRIENDLY: f"Hi {first or 'there'}",
            Tone.CONCISE: f"Hi {first}".strip(),
            Tone.FORMAL: f"Dear {full or 'Sir or Madam'}",
        }[request.tone]
        opening = {
            Tone.PROFESSIONAL: f'Thank you for your email regarding "{topic}".',
            Tone.FRIENDLY: f'Thanks so much for getting in touch about "{topic}"!',
            Tone.CONCISE: f'Received your email about "{topic}".',
            Tone.FORMAL: f'We acknowledge receipt of your correspondence concerning "{topic}".',
        }[request.tone]
        middle = {
            Category.COMPLAINT: "We are sorry to hear about your experience. "
            "Your concern is awaiting review by our team.",
            Category.SUPPORT: "We are sorry you are running into difficulty. Any further detail, "
            "such as the steps you took and any error text, would help the review.",
            Category.INVOICE: "Your billing message is awaiting review by our finance team.",
            Category.MEETING: "Your meeting request is awaiting confirmation; "
            "no time has been agreed yet.",
        }.get(request.category, "Your message is awaiting review by our team.")
        lines = [f"{greeting},", "", opening]
        if request.history and request.tone != Tone.CONCISE:
            lines.append("We can see this follows your earlier message in the same conversation.")
        if request.tone != Tone.CONCISE or request.category in (
            Category.COMPLAINT,
            Category.MEETING,
        ):
            lines.append(middle)
        closing = {
            Tone.FORMAL: "Yours faithfully",
            Tone.FRIENDLY: "Cheers",
            Tone.CONCISE: "Regards",
            Tone.PROFESSIONAL: "Kind regards",
        }[request.tone]
        lines += ["", f"{closing},", request.signature]
        return DraftResult(body="\n".join(lines))
