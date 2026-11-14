"""Validate a provider reply against the retrieved context.

* The reply must be one JSON object of the documented shape (else it is rejected).
* References must exist in the context; unknown references are removed and counted.
* "fact"/"interpretation" points need at least one valid reference, and every number in
  a point must occur in the evidence it cites (or the scope header). Points that fail are
  kept but labelled UNSUPPORTED, with a note, so nothing unsupported looks like evidence.
* Main answer, sentence by sentence: every sentence must cite evidence, and every value it
  states must occur in that evidence; failing sentences move out of the answer into
  UNSUPPORTED points.
* "unavailable" points claiming a measurement is missing while MedSignal holds a current
  value are labelled UNSUPPORTED.
* Missing information is computed by MedSignal from the context, never taken from the model.
* Output safety (``safety.screen_output``): any violation withholds all generated text.
"""

import json
import re
from dataclasses import dataclass, field

from app.ai_assistant.context import BuiltContext
from app.ai_assistant.safety import screen_output
from app.ai_assistant.schemas import AnswerPoint, PointKind, ValidationReport

MAX_ANSWER_CHARS = 1500
MAX_POINT_CHARS = 400
MAX_POINTS = 8

_REF_GROUP = re.compile(r"\[([A-Z]\d*(?:\s*,\s*[A-Z]\d*)*)\]")
_CLAIM_NUMBER = re.compile(r"(?<![A-Za-z0-9.])-?\d+(?:\.\d+)?")
_ANY_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_KIND = {"fact": "FACT", "interpretation": "INTERPRETATION", "unavailable": "UNAVAILABLE"}


class InvalidProviderResponse(ValueError):
    """The reply is not a JSON object of the expected shape (content is not echoed)."""


@dataclass
class Validated:
    answer: str | None
    points: list[AnswerPoint]
    missing: list[str]
    cited: set[str] = field(default_factory=set)
    report: ValidationReport = field(default_factory=ValidationReport)
    violations: list[str] = field(default_factory=list)


def parse_reply(text: str) -> dict[str, object]:
    body = text.strip()
    if body.startswith("```"):
        body = body.strip("`")
        body = body[body.find("{") :] if "{" in body else body
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        raise InvalidProviderResponse("No JSON object in the provider reply.")
    try:
        data = json.loads(body[start : end + 1])
    except ValueError as exc:
        raise InvalidProviderResponse("The provider reply is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise InvalidProviderResponse("The provider reply is not a JSON object.")
    return data


def _norm(token: str) -> str:
    value = float(token)
    return f"{abs(value):.4f}".rstrip("0").rstrip(".")


def _allowed_numbers(texts: list[str]) -> set[str]:
    return {_norm(m) for t in texts for m in _ANY_NUMBER.findall(t)}


def _claimed_numbers(text: str) -> set[str]:
    return {_norm(m) for m in _CLAIM_NUMBER.findall(_REF_GROUP.sub(" ", text))}


def _item_texts(ctx: BuiltContext, refs: list[str]) -> list[str]:
    by_ref = ctx.by_ref
    out = []
    for r in refs:
        item = by_ref[r]
        out += [item.title, item.detail, item.time_label or ""]
    return out


def _clean_refs(text: str, valid: set[str]) -> tuple[str, list[str], int]:
    found: list[str] = []
    removed = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal removed
        refs = [r.strip() for r in match.group(1).split(",")]
        keep = [r for r in refs if r in valid]
        removed += len(refs) - len(keep)
        found.extend(keep)
        return f"[{', '.join(keep)}]" if keep else ""

    cleaned = _REF_GROUP.sub(repl, text)
    return " ".join(cleaned.split()), found, removed


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[])")
_TYPE_MENTIONS = {
    "HEART_RATE": r"heart rate|pulse|\bhr\b",
    "RESPIRATORY_RATE": r"respiratory rate|respiration|breathing rate|\brr\b",
    "OXYGEN_SATURATION": r"spo2|oxygen saturation|saturation|\bsats\b",
    "SYSTOLIC_BLOOD_PRESSURE": r"systolic",
    "DIASTOLIC_BLOOD_PRESSURE": r"diastolic",
    "MEAN_ARTERIAL_PRESSURE": r"mean arterial|\bmap\b",
    "TEMPERATURE": r"temperature|\btemp\b",
}


def _contradicts_current_value(text: str, ctx: BuiltContext) -> str | None:
    """An 'unavailable' claim about a measurement that has a current (fresh) value."""
    for otype in ctx.current_types:
        if re.search(_TYPE_MENTIONS.get(otype, r"$^"), text, re.IGNORECASE):
            return otype
    return None


def validate_reply(raw: str, ctx: BuiltContext) -> Validated:
    data = parse_reply(raw)
    valid = set(ctx.by_ref)
    report = ValidationReport()
    header = [*ctx.header, *ctx.notes, ctx.time_context.description]

    def unsupported_values(text: str, refs: list[str]) -> set[str]:
        return _claimed_numbers(text) - _allowed_numbers(header + _item_texts(ctx, refs))

    def note_values(extra: set[str]) -> str:
        return "Contains values not found in the cited evidence: " + ", ".join(sorted(extra)[:5])

    points: list[AnswerPoint] = []
    cited: set[str] = set()

    # Main answer: every sentence that states a value must cite evidence containing it.
    # Small models sometimes rename the key; the content is validated the same way.
    raw_answer = next(
        (data[k] for k in ("answer", "text", "response") if isinstance(data.get(k), str)), None
    )
    answer_text = _text(raw_answer, MAX_ANSWER_CHARS)
    kept: list[str] = []
    for sentence in _SENTENCE.split(answer_text) if answer_text else []:
        clean, refs, removed = _clean_refs(sentence, valid)
        report.removed_references += removed
        if not clean:
            continue
        if not refs:
            points.append(
                AnswerPoint(
                    kind="UNSUPPORTED",
                    text=clean,
                    note="Not linked to any retrieved MedSignal evidence; removed from the "
                    "summary.",
                )
            )
        elif refs and (extra := unsupported_values(clean, refs)):
            points.append(
                AnswerPoint(kind="UNSUPPORTED", text=clean, refs=refs, note=note_values(extra))
            )
        else:
            kept.append(clean)
            cited.update(refs)
    answer = " ".join(kept) or None
    if len(kept) < len(_SENTENCE.split(answer_text)) and answer_text:
        report.notes.append(
            "Parts of the generated summary could not be linked to the retrieved evidence and "
            "are shown below as unsupported."
        )

    raw_points = data.get("points")
    for entry in raw_points[:MAX_POINTS] if isinstance(raw_points, list) else []:
        if not isinstance(entry, dict):
            continue
        text, refs_in_text, removed = _clean_refs(_text(entry.get("text"), MAX_POINT_CHARS), valid)
        if not text:
            continue
        declared = entry.get("refs")
        declared_refs = (
            [r for r in declared if isinstance(r, str)] if isinstance(declared, list) else []
        )
        report.removed_references += removed + sum(r not in valid for r in declared_refs)
        refs = list(dict.fromkeys([r for r in declared_refs if r in valid] + refs_in_text))
        kind: PointKind = _KIND.get(str(entry.get("type", "")).lower(), "INTERPRETATION")  # type: ignore[assignment]
        note = None
        if kind in ("FACT", "INTERPRETATION") and not refs:
            kind, note = "UNSUPPORTED", "Not linked to any retrieved MedSignal evidence."
        elif extra := unsupported_values(text, refs):
            kind, note = "UNSUPPORTED", note_values(extra)
        elif kind == "UNAVAILABLE" and (otype := _contradicts_current_value(text, ctx)):
            kind = "UNSUPPORTED"
            note = f"MedSignal holds a current {otype.replace('_', ' ').lower()} value."
        cited.update(refs)
        points.append(AnswerPoint(kind=kind, text=text, refs=refs, note=note))

    report.unsupported_points = sum(p.kind == "UNSUPPORTED" for p in points)
    if answer is None and not points:
        raise InvalidProviderResponse("The provider reply contained no usable content.")

    violations = screen_output(" \n".join([answer_text, *(p.text for p in points)]))
    if violations:
        report.withheld = True
        report.notes.append(
            "Generated text was withheld because it contained content outside MedSignal's "
            "safety boundaries (" + ", ".join(violations) + ")."
        )
    return Validated(
        answer=answer,
        points=points,
        missing=list(ctx.missing),
        cited=cited,
        report=report,
        violations=violations,
    )
