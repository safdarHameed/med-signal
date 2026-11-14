"""Question intents: decide which (bounded) context to retrieve. Deterministic.

Several intents can apply to one question; the context is the union of what each needs.
Patient-scoped questions without a recognised intent get a timeline summary.
"""

import re
from enum import StrEnum


class Intent(StrEnum):
    TIMELINE_SUMMARY = "TIMELINE_SUMMARY"
    RECENT_CHANGES = "RECENT_CHANGES"
    ALERT_EXPLANATION = "ALERT_EXPLANATION"
    DATA_QUALITY = "DATA_QUALITY"
    MISSING_INFORMATION = "MISSING_INFORMATION"
    DETERIORATION_QUESTION = "DETERIORATION_QUESTION"
    GENERAL = "GENERAL"


_I = re.IGNORECASE
_RULES: list[tuple[Intent, re.Pattern[str]]] = [
    (
        Intent.ALERT_EXPLANATION,
        re.compile(r"\balert|\btrigger|\brule\b|\bwhy was\b|\braised\b", _I),
    ),
    (
        Intent.DATA_QUALITY,
        re.compile(
            r"verif|unreliab|reliab|quality|plausib|implausib|artefact|artifact|consisten|"
            r"provenance|trust|stale|overdue|out of date|fresh|questionable|wrong value",
            _I,
        ),
    ),
    (
        Intent.MISSING_INFORMATION,
        re.compile(r"missing|not recorded|absent|unavailable|gaps?\b|what information|lack", _I),
    ),
    (
        Intent.RECENT_CHANGES,
        re.compile(
            r"chang|last (hour|\d+ ?(min|minutes|hours?))|recent(ly)?|trend|since|"
            r"before (this|the) alert|happened before|new (values|observations)",
            _I,
        ),
    ),
    (
        Intent.TIMELINE_SUMMARY,
        re.compile(r"summar|overview|timeline|latest|current (values|observations)|vital", _I),
    ),
    (
        Intent.DETERIORATION_QUESTION,
        re.compile(r"deteriorat|worsen|getting worse|declin|prove|mean the patient", _I),
    ),
    (
        Intent.GENERAL,
        re.compile(
            r"medsignal|platform|difference between|what (is|are) (a|an|the)? ?"
            r"(clinical|data[- ]verification|evidence|priority)|how does|data sources?|"
            r"model|limitation|feature|mimic|virtual hospital|what can you",
            _I,
        ),
    ),
]


# Order of the answer's sections when several intents apply (summary before changes).
_ORDER = [
    Intent.ALERT_EXPLANATION,
    Intent.DETERIORATION_QUESTION,
    Intent.DATA_QUALITY,
    Intent.MISSING_INFORMATION,
    Intent.TIMELINE_SUMMARY,
    Intent.RECENT_CHANGES,
    Intent.GENERAL,
]


def classify(question: str, *, patient_scoped: bool) -> list[Intent]:
    matched = {intent for intent, pattern in _RULES if pattern.search(question)}
    found = [i for i in _ORDER if i in matched]
    if Intent.DETERIORATION_QUESTION in found and Intent.ALERT_EXPLANATION not in found:
        found.insert(0, Intent.ALERT_EXPLANATION)
    if not patient_scoped:
        return [Intent.GENERAL]
    if not found or (found == [Intent.GENERAL] and patient_scoped and _mentions_patient(question)):
        found.append(Intent.TIMELINE_SUMMARY)
    return found


def _mentions_patient(question: str) -> bool:
    return bool(re.search(r"\b(patient|this bed|this stay|observations?)\b", question, _I))
