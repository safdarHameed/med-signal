"""Key facts stated by MedSignal itself (deterministic; no language model involved).

Context builders record short, cited statements while they retrieve evidence (the rule
and condition of an alert, its triggering value with charted and available times, the
evidence state and priority reason, changes in the window, data-quality findings ...).
This module selects the ones relevant to the question's intents. They are always present,
also when no provider may or can be used, so every answer has a grounded core. Generated
text is shown separately, as an explanation on top of these facts.
"""

import re

from app.ai_assistant.context import BuiltContext
from app.ai_assistant.intents import Intent
from app.ai_assistant.schemas import AnswerPoint

MAX_FACTS = 16

_SECTIONS: dict[Intent, tuple[str, ...]] = {
    Intent.TIMELINE_SUMMARY: ("latest", "quality", "alerts", "clinical_alerts", "treatments"),
    Intent.RECENT_CHANGES: ("changes",),
    Intent.ALERT_EXPLANATION: ("alert_focus", "alert_before"),
    Intent.DETERIORATION_QUESTION: ("alert_focus",),
    Intent.DATA_QUALITY: (
        "quality",
        "quality_dimensions",
        "quality_findings",
        "verification_alerts",
    ),
    Intent.MISSING_INFORMATION: ("missing", "quality_dimensions"),
    Intent.GENERAL: (),
}
_ALERT_LIST = ("alerts", "clinical_alerts", "verification_alerts")


_WORD = re.compile(r"[a-z][a-z0-9-]{3,}")
_STOP = frozenset(
    {
        "what",
        "which",
        "does",
        "with",
        "this",
        "that",
        "there",
        "about",
        "explain",
        "medsignal",
        "between",
        "difference",
        "available",
        "have",
        "from",
        "into",
        "when",
        "where",
        "your",
    }
)
MAX_GENERAL = 3


def _general_facts(ctx: BuiltContext, question: str) -> list[AnswerPoint]:
    """Platform facts whose wording best matches the question (simple, deterministic)."""
    words = {w.rstrip("s") for w in _WORD.findall(question.lower())} - _STOP
    scored = []
    for item in ctx.items:
        if item.kind not in ("platform", "model_status"):
            continue
        text = f"{item.title} {item.detail}".lower()
        score = sum(1 for w in words if w in text) + 2 * sum(
            1 for w in words if w in item.title.lower()
        )
        if score:
            scored.append((-score, item.ref, item))
    return [
        AnswerPoint(kind="FACT", text=f"{item.detail} [{item.ref}]", refs=[item.ref])
        for _, _, item in sorted(scored)[:MAX_GENERAL]
    ]


def key_facts(ctx: BuiltContext, intents: list[Intent], question: str = "") -> list[AnswerPoint]:
    if intents == [Intent.GENERAL]:
        return _general_facts(ctx, question)
    present = {section for section, _, _ in ctx.facts}
    sections: list[str] = []
    for intent in intents:
        wanted = _SECTIONS.get(intent, ())
        if intent in (Intent.ALERT_EXPLANATION, Intent.DETERIORATION_QUESTION) and (
            "alert_focus" not in present
        ):
            wanted = _ALERT_LIST
        sections += [s for s in wanted if s not in sections]
    seen: set[str] = set()
    out: list[AnswerPoint] = []
    for section in sections:
        for sec, text, refs in ctx.facts:
            if sec == section and text not in seen:
                seen.add(text)
                out.append(AnswerPoint(kind="FACT", text=text, refs=refs))
    return out[:MAX_FACTS]
