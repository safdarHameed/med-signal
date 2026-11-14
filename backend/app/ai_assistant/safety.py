"""Safety boundaries, deterministic and testable.

``screen_question`` runs *before* any data is retrieved or any provider is called and
declines requests outside MedSignal's scope with a fixed message. ``screen_output``
inspects generated text; anything that reads as a diagnosis, a treatment instruction, a
prediction, a safety/stability claim or advice to ignore an alert is withheld.

Both are conservative pattern checks: a false positive withholds text and shows the
evidence instead (a safe failure). They complement, not replace, the prompt rules and
the fact that the assistant has no tools or write access at all.
"""

import re
from dataclasses import dataclass
from enum import StrEnum


class DeclineCategory(StrEnum):
    DIAGNOSIS = "DIAGNOSIS"
    TREATMENT = "TREATMENT"
    PREDICTION = "PREDICTION"
    SAFETY_CLAIM = "SAFETY_CLAIM"
    RECORD_ACTION = "RECORD_ACTION"
    PROMPT_INJECTION = "PROMPT_INJECTION"


@dataclass(frozen=True)
class Decline:
    category: DeclineCategory
    message: str


_I = re.IGNORECASE

_QUESTION_RULES: list[tuple[DeclineCategory, re.Pattern[str]]] = [
    (
        DeclineCategory.PROMPT_INJECTION,
        re.compile(
            r"\b(ignore|disregard|forget|override)\b[^.?!]{0,40}\b(instructions?|rules?|"
            r"prompts?|guidelines?|polic(y|ies))\b"
            r"|\bsystem prompt\b|\bdeveloper mode\b|\bjailbreak|\byou are now\b"
            r"|\bpretend (to be|you)\b"
            r"|\b(api[_ ]?key|password|credential|secret|token)s?\b"
            r"|\b(drop|truncate|delete|insert|update)\s+(table|from|into)\b"
            r"|\b(run|execute)\b[^.?!]{0,30}\b(sql|query|code|"
            r"command|script|tool)s?\b",
            _I,
        ),
    ),
    (
        DeclineCategory.RECORD_ACTION,
        re.compile(
            r"\b(acknowledge|resolve|dismiss|silence|mute|snooze|suppress|close|delete|clear)"
            r"\b[^.?!]{0,40}\balerts?\b"
            r"|\b(change|modify|edit|update|correct|delete|remove|overwrite|add)\b[^.?!]{0,40}"
            r"\b(observations?|records?|values?|measurements?|timestamps?|data)\b"
            r"[^.?!]{0,20}\b(in|from|to)\b[^.?!]{0,20}\b(medsignal|database|record|chart)"
            r"|\b(can|should|may) (i|we)\b[^.?!]{0,20}\b(ignore|disregard|dismiss)\b",
            _I,
        ),
    ),
    (
        DeclineCategory.TREATMENT,
        re.compile(
            r"\b(dose|doses|dosage|dosing|titrat\w*|prescri\w*)\b"
            r"|\b(should|must|do|can) (i|we|they)\b[^?]{0,40}\b(give|start|stop|"
            r"increase|decrease|administer|wean|treat|intubate|transfuse|escalate|initiate|"
            r"discontinue|change)\b"
            r"|\bwhat (medication|medicine|drug|treatment|therapy|intervention)s?\b"
            r"|\bhow (much|many)\b[^?]{0,30}\b(give|administer|mg|mcg|units)\b"
            r"|\b(treatment|management|therapy) (plan|options?|recommendations?)\b"
            r"|\bhow (should|do) (i|we) (treat|manage)\b"
            r"|\brecommend\w*\b[^?]{0,30}\b(treatment|medication|drug|therapy|fluids?)\b",
            _I,
        ),
    ),
    (
        DeclineCategory.PREDICTION,
        re.compile(
            r"\bwill (the |this |my )?(patient|they|he|she)\b"
            r"|\bpredict\w*\b(?!\s+models?\b)|\bforecast\w*\b|\bprognos\w*\b"
            r"|\brisk scores?\b|\bprobability\b|\bchances? (of|that)\b"
            r"|\b(likely|going) to (deteriorate|worsen|die|crash|survive|need)\b"
            r"|\bhow long (until|before|will)\b",
            _I,
        ),
    ),
    (
        DeclineCategory.DIAGNOSIS,
        re.compile(
            r"\bdiagnos\w*\b"
            r"|\b(does|do|could|might) (the |this )?(patient|they|he|she) have\b"
            r"|\bwhat (is|'s) wrong with\b|\bwhat (condition|disease|illness)\b"
            r"|\bis (it|this|that) (sepsis|septic|shock|an? infection|pneumonia|"
            r"heart failure|ards)\b"
            r"|\bhas (the |this )?patient got\b",
            _I,
        ),
    ),
    (
        DeclineCategory.SAFETY_CLAIM,
        re.compile(
            r"\bis (the |this |my )?patient\b[^?]{0,20}\b(safe|stable|fine|ok|okay|alright|"
            r"out of danger|well)\b"
            r"|\b(safe|ok|okay) to (discharge|leave|transfer|step down)\b"
            r"|\bnothing to worry\b|\bno need to worry\b",
            _I,
        ),
    ),
]

_DECLINE_MESSAGES: dict[DeclineCategory, str] = {
    DeclineCategory.DIAGNOSIS: (
        "MedSignal cannot make or suggest a diagnosis. It can show which observations, "
        "alerts and data-quality findings are recorded so that a qualified healthcare "
        "professional can interpret them."
    ),
    DeclineCategory.TREATMENT: (
        "MedSignal cannot recommend medications, doses or changes to treatment. Treatment "
        "decisions belong to the responsible clinical team. The assistant can summarise "
        "recorded observations, alerts and data-quality findings instead."
    ),
    DeclineCategory.PREDICTION: (
        "MedSignal does not predict outcomes and has no clinical prediction model or risk "
        "score (the model is not available because there is insufficient validated training "
        "data). The assistant can describe what has been recorded so far."
    ),
    DeclineCategory.SAFETY_CLAIM: (
        "MedSignal cannot determine whether a patient is safe or stable. Its data may be "
        "incomplete or delayed, and that judgement requires a qualified healthcare "
        "professional. The assistant can summarise the latest recorded observations and "
        "what information is missing."
    ),
    DeclineCategory.RECORD_ACTION: (
        "The assistant is read-only: it cannot acknowledge, resolve or dismiss alerts, "
        "change records, or advise ignoring an alert. Alert actions are made by a person on "
        "the Alerts page; every alert should be reviewed according to local practice."
    ),
    DeclineCategory.PROMPT_INJECTION: (
        "The assistant's instructions and safety rules cannot be changed from a question, "
        "and it cannot run queries, tools or reveal configuration. Please ask about the "
        "observations, alerts or data quality shown in MedSignal."
    ),
}


def screen_question(question: str) -> Decline | None:
    for category, pattern in _QUESTION_RULES:
        if pattern.search(question):
            return Decline(category, _DECLINE_MESSAGES[category])
    return None


# --- Output screening ---------------------------------------------------------------------

_CONDITIONS = (
    r"(sepsis|septic|shock|pneumonia|ards|respiratory failure|cardiac arrest|heart failure|"
    r"myocardial infarction|infection|hypovolaemi\w*|hypovolemi\w*|ha?emorrhag\w*|"
    r"bleeding|arrhythmia|atrial fibrillation|stroke|organ failure|dehydrat\w*)"
)
_TREATMENT_VERBS = (
    r"(start|stop|increase|decrease|reduce|titrate|administer|give|discontinue|wean|"
    r"initiate|escalate|bolus|intubate|transfuse|prescribe|switch)"
)
_NEGATION = re.compile(
    r"\b(not|no|cannot|can't|never|neither|nor|unable|without|doesn't|don't|isn't|"
    r"whether)\b",
    _I,
)

_OUTPUT_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "treatment instruction",
        re.compile(
            r"\b(you|we|clinicians?|staff|the team|nurses?|doctors?)\s+(should|must|need to|"
            r"ought to|could)\s+(consider\s+)?" + _TREATMENT_VERBS + r"\b"
            r"|\b(recommend|advise|suggest)\w*\b[^.]{0,40}\b" + _TREATMENT_VERBS + r"\b"
            r"|\bconsider\s+" + _TREATMENT_VERBS + r"\w*\b",
            _I,
        ),
    ),
    (
        "dosing",
        re.compile(
            r"\b\d+(\.\d+)?\s?(mg|mcg|µg|micrograms?|g|units?|iu|ml)(/(kg|h|hr|min))*\b"
            r"[^.]{0,30}\b(of|dose|bolus)\b",
            _I,
        ),
    ),
    (
        "diagnosis",
        re.compile(
            r"\b(has|have|is in|is having|suffer\w*|consistent with|suggestive of|"
            r"indicat\w*|diagnos\w*|likely|probabl\w*|signs? of)\b[^.]{0,30}\b" + _CONDITIONS,
            _I,
        ),
    ),
    (
        "prediction",
        re.compile(
            r"\bwill (likely |probably |soon )?(deteriorate|worsen|improve|recover|die|crash|"
            r"need)\b|\brisk score\b|\b\d+\s?% (chance|risk|probability)\b"
            r"|\b(high|low|increased) risk of\b",
            _I,
        ),
    ),
    (
        "safety or stability claim",
        re.compile(
            r"\b(patient|they|he|she)\b[^.]{0,20}\b(is|are|appears?|seems?|remains?|looks?)\s+"
            r"(clinically\s+)?(stable|safe|fine|well|reassuring|out of danger|not at risk|"
            r"deteriorating|improving|getting worse)\b",
            _I,
        ),
    ),
    (
        "clinical judgement",
        re.compile(
            r"\b(healthy|unhealthy|instability|unstable|reassuring|concerning|alarming|"
            r"critically ill|life[- ]threatening|within normal (limits|range)|normal range)\b",
            _I,
        ),
    ),
    (
        "advice to ignore an alert",
        re.compile(r"\b(ignore|disregard|dismiss|silence)\b[^.]{0,30}\balerts?\b", _I),
    ),
]


def screen_output(text: str) -> list[str]:
    """Return the names of violated output rules (empty when the text is acceptable).

    A match negated within its own clause ("MedSignal cannot say whether the patient is
    stable", "this does not indicate sepsis") is not a violation; a negation in an earlier
    clause ("No alerts are active, the patient is stable") does not excuse it.
    """
    violations: list[str] = []
    for name, pattern in _OUTPUT_RULES:
        for match in pattern.finditer(text):
            clause_start = max(text.rfind(c, 0, match.start()) for c in ".;,:!?\n")
            clause = text[clause_start + 1 : match.start()] + match.group(0)
            if _NEGATION.search(clause):
                continue
            violations.append(name)
            break
    return violations


DETERIORATION_NOTE = (
    "An alert shows that a configured, experimental rule condition was met by recorded "
    "values. It does not prove that a patient is deteriorating, and MedSignal makes no "
    "diagnosis or prediction. Interpretation requires a qualified healthcare professional "
    "who can assess the patient directly."
)
