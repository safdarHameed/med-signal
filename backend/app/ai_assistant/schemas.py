"""Assistant API schemas. No raw source identifiers, prompts or provider details."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.models.enums import SourceDataset
from app.schemas.common import ApiModel

MAX_QUESTION_CHARS = 1000

DISCLAIMER = (
    "MedSignal's assistant explains data already in MedSignal. It is not a clinician, does "
    "not diagnose, does not recommend treatment and does not predict outcomes. Alert rules "
    "are experimental and not clinically validated. Decisions belong to qualified "
    "healthcare professionals."
)


class AssistantMode(StrEnum):
    LIVE = "LIVE"  # Virtual Hospital stay, as of now (simulated data)
    REPLAY = "REPLAY"  # completed stay at a replay time (elapsed seconds)
    GENERAL = "GENERAL"  # platform questions; no patient data retrieved


class AssistantContextRequest(ApiModel):
    mode: AssistantMode = AssistantMode.GENERAL
    stay_id: uuid.UUID | None = None
    elapsed_seconds: int | None = Field(
        default=None, ge=0, description="Replay time (REPLAY only), seconds since admission."
    )
    alert_id: uuid.UUID | None = Field(
        default=None, description="Persisted Virtual Hospital alert to explain (LIVE only)."
    )
    episode_id: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{16}$",
        description="Replay alert episode to explain (REPLAY only).",
    )
    lookback_minutes: int = Field(default=60, ge=15, le=720)

    @model_validator(mode="after")
    def _consistent(self) -> "AssistantContextRequest":
        if self.mode == AssistantMode.GENERAL:
            if self.stay_id or self.alert_id or self.episode_id or self.elapsed_seconds:
                raise ValueError("GENERAL mode takes no stay, alert or replay time.")
            return self
        if self.stay_id is None:
            raise ValueError(f"{self.mode} mode requires stay_id.")
        if self.mode == AssistantMode.REPLAY:
            if self.elapsed_seconds is None:
                raise ValueError("REPLAY mode requires elapsed_seconds.")
            if self.alert_id is not None:
                raise ValueError("Persisted alerts (alert_id) are LIVE only; use episode_id.")
        if self.mode == AssistantMode.LIVE:
            if self.elapsed_seconds is not None:
                raise ValueError("LIVE mode is always evaluated now; omit elapsed_seconds.")
            if self.episode_id is not None:
                raise ValueError("episode_id is REPLAY only; use alert_id.")
        return self


class AskRequest(ApiModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{16,64}$")
    context: AssistantContextRequest = Field(default_factory=AssistantContextRequest)

    @field_validator("question")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = "".join(c for c in value if c.isprintable() or c in "\n\t").strip()
        if not cleaned:
            raise ValueError("The question is empty.")
        return cleaned


EvidenceKind = Literal[
    "stay",
    "observation",
    "change",
    "alert",
    "quality",
    "treatment",
    "rule",
    "model_status",
    "platform",
]


class EvidenceLink(ApiModel):
    """Safe internal reference the UI can open (MedSignal ids only)."""

    target: Literal["alert", "replay", "live", "rules", "risk_model"]
    alert_id: uuid.UUID | None = None
    stay_id: uuid.UUID | None = None
    elapsed_seconds: int | None = None
    observation_id: uuid.UUID | None = None
    rule_id: str | None = None


class EvidenceItem(ApiModel):
    ref: str = Field(description="Short reference used in answers, e.g. O3 or A1.")
    kind: EvidenceKind
    title: str
    detail: str
    time_label: str | None = None
    elapsed_seconds: int | None = None
    source_dataset: SourceDataset | None = None
    link: EvidenceLink | None = None
    cited: bool = False


PointKind = Literal["FACT", "INTERPRETATION", "UNAVAILABLE", "UNSUPPORTED"]


class AnswerPoint(ApiModel):
    kind: PointKind = Field(
        description="FACT: present in MedSignal; INTERPRETATION: reading of cited facts; "
        "UNAVAILABLE: information MedSignal does not have; UNSUPPORTED: could not be "
        "linked to retrieved evidence (shown for transparency, not to be relied on)."
    )
    text: str
    refs: list[str] = Field(default_factory=list)
    note: str | None = None


class TimeContext(ApiModel):
    mode: AssistantMode
    evaluated_elapsed_seconds: int | None = None
    as_of: datetime | None = Field(default=None, description="Wall-clock time (LIVE only).")
    lookback_seconds: int | None = None
    description: str


class PrivacyInfo(ApiModel):
    source_dataset: SourceDataset | None
    simulated: bool
    sent_to_provider: bool = Field(description="Whether any context left MedSignal.")
    provider_locality: str | None
    policy: str


UnavailableReason = Literal[
    "PROVIDER_NOT_CONFIGURED",
    "PRIVACY_POLICY",
    "PROVIDER_TIMEOUT",
    "PROVIDER_ERROR",
    "INVALID_PROVIDER_RESPONSE",
    "OUTPUT_WITHHELD",
]


class ValidationReport(ApiModel):
    unsupported_points: int = 0
    removed_references: int = 0
    withheld: bool = False
    notes: list[str] = Field(default_factory=list)


class AssistantAnswer(ApiModel):
    session_id: str
    turn: int
    question: str
    created_at: datetime
    status: Literal["ANSWERED", "EVIDENCE_ONLY", "DECLINED"]
    answer_source: Literal["LANGUAGE_MODEL", "MEDSIGNAL"] = Field(
        description="LANGUAGE_MODEL: generated and validated text; MEDSIGNAL: fixed "
        "MedSignal text (declines) or retrieved evidence only."
    )
    unavailable_reason: UnavailableReason | None = None
    message: str | None = Field(
        default=None, description="Why no generated answer is shown, or a decline message."
    )
    intents: list[str]
    key_facts: list[AnswerPoint] = Field(
        default_factory=list,
        description="Stated by MedSignal from its own records for this question "
        "(deterministic, not AI-generated), each with source references.",
    )
    answer: str | None = Field(
        default=None, description="AI explanation (validated); null when none is shown."
    )
    points: list[AnswerPoint] = Field(
        default_factory=list, description="AI explanation details (validated and labelled)."
    )
    missing_information: list[str] = Field(
        default_factory=list,
        description="Missing or overdue information computed by MedSignal (not AI-generated).",
    )
    evidence: list[EvidenceItem] = Field(default_factory=list)
    safety_notes: list[str] = Field(default_factory=list)
    time_context: TimeContext
    privacy: PrivacyInfo
    validation: ValidationReport = Field(default_factory=ValidationReport)
    disclaimer: str = DISCLAIMER


class AssistantStatus(ApiModel):
    available: bool
    provider: str
    model: str | None
    locality: str
    unavailable_reason: str | None
    external_data_policy: str
    datasets_permitted: list[SourceDataset]
    max_question_chars: int = MAX_QUESTION_CHARS
    max_turns_per_session: int
    session_ttl_seconds: int
    disclaimer: str = DISCLAIMER


class SessionTurn(ApiModel):
    turn: int
    question: str
    status: str
    answer: str | None
    elapsed_seconds: int | None
    created_at: datetime


class SessionRead(ApiModel):
    session_id: str
    mode: AssistantMode
    stay_id: uuid.UUID | None
    turns: list[SessionTurn]
    expires_at: datetime
