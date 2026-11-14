"""Assistant orchestration: screen -> retrieve -> privacy gate -> generate -> validate.

Read-only by construction: it calls read services only, the provider has no tools, and
model output is parsed and validated, never executed. Logs carry metadata only (intents,
status, source dataset, latency), never questions, prompts, context or replies.
"""

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.ai_assistant.attribution import attach
from app.ai_assistant.config import ProviderConfig
from app.ai_assistant.context import BuiltContext, build_context
from app.ai_assistant.conversation import MAX_TURNS, SESSION_TTL, SessionStore, Turn
from app.ai_assistant.conversation import Session as Conversation
from app.ai_assistant.facts import key_facts
from app.ai_assistant.intents import Intent, classify
from app.ai_assistant.privacy import (
    POLICY_SUMMARY,
    assert_transmissible,
    permitted_datasets,
    transmission_decision,
)
from app.ai_assistant.prompts import build_messages
from app.ai_assistant.providers.base import ProviderError, ProviderTimeoutError
from app.ai_assistant.safety import DETERIORATION_NOTE, screen_question
from app.ai_assistant.schemas import (
    AnswerPoint,
    AskRequest,
    AssistantAnswer,
    AssistantMode,
    AssistantStatus,
    PrivacyInfo,
    TimeContext,
    UnavailableReason,
    ValidationReport,
)
from app.ai_assistant.validation import InvalidProviderResponse, validate_reply
from app.models.enums import SourceDataset

logger = logging.getLogger(__name__)

_UNAVAILABLE_TEXT: dict[UnavailableReason, str] = {
    "PROVIDER_TIMEOUT": "The AI provider did not respond in time. No answer was generated; "
    "the evidence MedSignal retrieved for this question is shown instead.",
    "PROVIDER_ERROR": "The AI provider could not produce an answer. No answer was generated; "
    "the evidence MedSignal retrieved for this question is shown instead.",
    "INVALID_PROVIDER_RESPONSE": "The AI provider's reply could not be validated against "
    "MedSignal's response format, so it is not shown. The retrieved evidence is shown instead.",
}


def status(config: ProviderConfig) -> AssistantStatus:
    return AssistantStatus(
        available=config.available,
        provider=config.kind,
        model=config.model if config.available else None,
        locality=config.locality,
        unavailable_reason=config.unavailable_reason,
        external_data_policy=POLICY_SUMMARY,
        datasets_permitted=sorted(permitted_datasets(config)) if config.available else [],
        max_turns_per_session=MAX_TURNS,
        session_ttl_seconds=int(SESSION_TTL.total_seconds()),
    )


@dataclass
class _Outcome:
    status: str
    source: str
    reason: UnavailableReason | None = None
    message: str | None = None
    answer: str | None = None
    points: list[AnswerPoint] | None = None
    missing: list[str] | None = None
    cited: set[str] | None = None
    report: ValidationReport | None = None
    sent: bool = False


def ask(
    db: Session,
    request: AskRequest,
    *,
    config: ProviderConfig,
    store: SessionStore,
    now: datetime | None = None,
) -> AssistantAnswer:
    now = now or datetime.now(UTC)
    ctx_req = request.context
    conversation = store.open(request.session_id, ctx_req.mode, ctx_req.stay_id, now)
    turn = len(conversation.turns) + 1
    started = time.monotonic()

    decline = screen_question(request.question)
    if decline is not None:
        answer = AssistantAnswer(
            session_id=conversation.session_id,
            turn=turn,
            question=request.question,
            created_at=now,
            status="DECLINED",
            answer_source="MEDSIGNAL",
            message=decline.message,
            intents=[f"DECLINED_{decline.category}"],
            time_context=TimeContext(
                mode=ctx_req.mode,
                evaluated_elapsed_seconds=ctx_req.elapsed_seconds,
                description="No patient data was retrieved for this question.",
            ),
            privacy=PrivacyInfo(
                source_dataset=None,
                simulated=False,
                sent_to_provider=False,
                provider_locality=config.locality if config.available else None,
                policy=POLICY_SUMMARY,
            ),
        )
        _finish(store, conversation, answer, None, started)
        return answer

    intents = classify(request.question, patient_scoped=ctx_req.mode != AssistantMode.GENERAL)
    ctx = build_context(db, ctx_req, intents, now=now)
    facts = key_facts(ctx, intents, request.question)
    outcome = _generate(
        ctx,
        request.question,
        intents,
        config,
        conversation.history(ctx.time_context.evaluated_elapsed_seconds),
    )
    answer = AssistantAnswer(
        session_id=conversation.session_id,
        turn=turn,
        question=request.question,
        created_at=now,
        status=outcome.status,
        answer_source=outcome.source,
        unavailable_reason=outcome.reason,
        message=outcome.message,
        intents=[i.value for i in intents],
        key_facts=facts,
        answer=outcome.answer,
        points=outcome.points or [],
        missing_information=ctx.missing,
        evidence=attach(ctx, (outcome.cited or set()) | {r for f in facts for r in f.refs}),
        safety_notes=[DETERIORATION_NOTE] if Intent.DETERIORATION_QUESTION in intents else [],
        time_context=ctx.time_context,
        privacy=PrivacyInfo(
            source_dataset=ctx.source_dataset,
            simulated=ctx.source_dataset == SourceDataset.VIRTUAL_HOSPITAL,
            sent_to_provider=outcome.sent,
            provider_locality=config.locality if config.available else None,
            policy=POLICY_SUMMARY,
        ),
        validation=outcome.report or ValidationReport(),
    )
    if ctx.notes:
        answer.validation.notes.extend(ctx.notes)
    _finish(store, conversation, answer, ctx.time_context.evaluated_elapsed_seconds, started)
    return answer


def _generate(
    ctx: BuiltContext,
    question: str,
    intents: list[Intent],
    config: ProviderConfig,
    history: list[tuple[str, str]],
) -> _Outcome:
    def evidence_only(reason: UnavailableReason, message: str, **kw: object) -> _Outcome:
        return _Outcome("EVIDENCE_ONLY", "MEDSIGNAL", reason, message, **kw)  # type: ignore[arg-type]

    if config.provider is None:
        return evidence_only(
            "PROVIDER_NOT_CONFIGURED",
            f"AI-generated answers are unavailable: {config.unavailable_reason} The evidence "
            "MedSignal retrieved for this question is shown instead; no text was generated.",
        )
    decision = transmission_decision(ctx.datasets, config)
    if not decision.allowed:
        return evidence_only("PRIVACY_POLICY", decision.reason or "Blocked by privacy policy.")

    assert_transmissible(ctx.datasets, config)  # defence in depth, immediately before sending
    messages = build_messages(ctx, question, intents, history)
    try:
        reply = config.provider.complete(messages, max_tokens=config.max_output_tokens)
    except ProviderTimeoutError:
        return evidence_only("PROVIDER_TIMEOUT", _UNAVAILABLE_TEXT["PROVIDER_TIMEOUT"], sent=True)
    except ProviderError as exc:
        logger.warning("assistant provider error: %s", exc)
        return evidence_only("PROVIDER_ERROR", _UNAVAILABLE_TEXT["PROVIDER_ERROR"], sent=True)
    try:
        validated = validate_reply(reply.text, ctx)
    except InvalidProviderResponse:
        return evidence_only(
            "INVALID_PROVIDER_RESPONSE", _UNAVAILABLE_TEXT["INVALID_PROVIDER_RESPONSE"], sent=True
        )
    if validated.violations:
        return evidence_only(
            "OUTPUT_WITHHELD",
            "The generated answer was withheld because it went beyond what MedSignal may say "
            "(no diagnosis, treatment advice, prediction or safety claims). The retrieved "
            "evidence is shown instead.",
            report=validated.report,
            sent=True,
        )
    return _Outcome(
        "ANSWERED",
        "LANGUAGE_MODEL",
        answer=validated.answer,
        points=validated.points,
        missing=validated.missing,
        cited=validated.cited,
        report=validated.report,
        sent=True,
    )


def _finish(
    store: SessionStore,
    conversation: Conversation,
    answer: AssistantAnswer,
    elapsed: int | None,
    started: float,
) -> None:
    text = answer.answer or (
        " ".join(p.text for p in answer.points if p.kind != "UNSUPPORTED") or None
    )
    store.record(
        conversation,
        Turn(
            turn=answer.turn,
            question=answer.question,
            status=answer.status,
            answer=text if answer.status == "ANSWERED" else None,
            elapsed_seconds=elapsed,
            created_at=answer.created_at,
        ),
    )
    logger.info(
        "assistant answer status=%s reason=%s intents=%s source=%s sent=%s latency_ms=%d",
        answer.status,
        answer.unavailable_reason,
        ",".join(answer.intents),
        answer.privacy.source_dataset,
        answer.privacy.sent_to_provider,
        int((time.monotonic() - started) * 1000),
    )
