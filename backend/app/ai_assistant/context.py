"""Controlled, read-only context construction over existing MedSignal services.

No SQL is constructed from user or model input. All patient data comes from the services
the UI already uses: ``replay.service.build_snapshot`` (latest values, newly available
observations, treatments, data-quality assessment and engine alerts at a time T, using the
availability rule), ``replay.queries`` (bounded, availability-filtered lookups), the alert
engine timeline and ``services.alerts.get_alert_detail``. Every lookup is bounded.

Every piece of evidence gets a short reference (S, O1, C1, A1, Q1, T1, R1, X1, P1). Only
these references, never database or source identifiers, appear in prompts; the server maps
them back to safe MedSignal links. Patient identifiers and demographics are not included.

Replay time: everything is evaluated at the requested elapsed time T with data available
at T. Future observations, alerts, alert clearances and treatment ends are never included.
"""

import hashlib
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_assistant.intents import Intent
from app.ai_assistant.schemas import (
    AssistantContextRequest,
    AssistantMode,
    EvidenceItem,
    EvidenceKind,
    EvidenceLink,
    TimeContext,
)
from app.alert_engine.config import CLINICAL_RULES, VERIFICATION_RULES
from app.alert_engine.replay import episode_id as engine_episode_id
from app.alert_engine.replay import replay_alert, stay_timeline
from app.alert_engine.schemas import ReplayAlert, rule_info
from app.core.errors import NotFoundError
from app.data_quality.config import DEFAULT_PROFILE
from app.data_quality.schemas import DataQualityAssessment, MeasurementQuality
from app.models import Alert
from app.models.enums import AlertCategory, SourceDataset
from app.replay import queries as q
from app.replay.schemas import ReplayObservation, ReplaySnapshot, StayPosition
from app.replay.service import build_snapshot
from app.replay.timeline import ReplayWindow, get_live_window, get_window
from app.risk_prediction.status import get_status as risk_model_status
from app.services.alerts import get_alert_detail

SD = SourceDataset

MAX_ALERTS = 8
MAX_CLEARED = 4
MAX_FINDINGS = 12
MAX_TREATMENTS = 6
MAX_PRECEDING = 12
MAX_DETAIL_CHARS = 700
PRECEDING_WINDOW = timedelta(hours=2)

TYPE_LABEL = {
    "HEART_RATE": "Heart rate",
    "RESPIRATORY_RATE": "Respiratory rate",
    "OXYGEN_SATURATION": "SpO2",
    "SYSTOLIC_BLOOD_PRESSURE": "Systolic BP",
    "DIASTOLIC_BLOOD_PRESSURE": "Diastolic BP",
    "MEAN_ARTERIAL_PRESSURE": "Mean arterial pressure",
    "TEMPERATURE": "Temperature",
}
SOURCE_LABEL = {
    SD.VIRTUAL_HOSPITAL: "Virtual Hospital (SIMULATED data, not a real patient)",
    SD.MIMIC_IV_DEMO: "MIMIC-IV Demo (historical, de-identified research data)",
    SD.SYNTHETIC_DEMO: "Synthetic demo seed data (invented, not a real patient)",
    SD.UNSPECIFIED: "Unspecified source",
}

PLATFORM_FACTS: list[tuple[str, str]] = [
    (
        "What MedSignal is",
        "MedSignal is a research prototype that displays ICU vital-sign observations, "
        "assesses the quality of the recorded data, replays historical stays and raises "
        "experimental rule-based alerts. It is not a medical device and not clinically "
        "validated.",
    ),
    (
        "Data sources",
        "MIMIC-IV Demo: historical, de-identified ICU stays, kept local and replayed in "
        "elapsed time. Virtual Hospital: simulated patients published through a local FHIR "
        "R4 server, labelled SIMULATED. Synthetic demo seed: invented example records. "
        "Sources are never mixed.",
    ),
    (
        "Data held",
        "MedSignal holds charted vital signs (heart rate, respiratory rate, SpO2, systolic, "
        "diastolic and mean arterial pressure, temperature) and, where available, "
        "vasopressor infusion segments. It holds no laboratory results, clinical notes, "
        "diagnoses, examination findings, fluid balance or imaging.",
    ),
    (
        "Alert categories",
        "Clinical observation alerts: a recorded value met a configured threshold or trend "
        "rule, prompting review of the observation. Data-verification alerts: the data "
        "itself needs checking (implausible, inconsistent, overdue, missing, ambiguous "
        "method or provenance). The two categories are kept separate and are never "
        "combined into one score.",
    ),
    (
        "Evidence states",
        "Each clinical alert carries an evidence state: possible clinical concern; "
        "measurement needs verification (questionable value, unknown method or overdue "
        "value); insufficient information (implausible value). Poor data quality never "
        "lowers an alert's priority; it is expressed in the evidence state instead.",
    ),
    (
        "Review priority",
        "Review priority (high, moderate, low) is a software ordering for review, not "
        "clinical triage. Clinical alerts use the priority configured on the rule. "
        "Data-verification alerts are moderate when the underlying finding fails and low "
        "for warnings; they are never high.",
    ),
    (
        "Availability and replay",
        "A value counts only from the time it became available to MedSignal (the latest of "
        "charted, recorded and received times). Replay shows a stay as it was knowable at "
        "the selected time; later data is never used.",
    ),
    (
        "Data-quality dimensions",
        "Freshness (is the latest value overdue), completeness (are expected types "
        "recorded), plausibility (is the value physiologically possible), consistency "
        "(do related values agree, e.g. diastolic <= mean <= systolic) and provenance "
        "(is the source and method documented). Data reliability is not clinical risk.",
    ),
    (
        "Limitations",
        "Alert thresholds are experimental (largely NEWS2-derived ward thresholds applied "
        "to ICU data) and need clinical review. Alert burden on the MIMIC-IV Demo replay "
        "is high. There is no authentication, notification or escalation. No clinical "
        "prediction model exists.",
    ),
    (
        "Assistant boundaries",
        "The assistant explains MedSignal data. It does not diagnose, recommend treatment, "
        "predict outcomes, change records or act on alerts. External AI providers receive "
        "synthetic Virtual Hospital context only; MIMIC-derived data stays local.",
    ),
]


# --- Formatting --------------------------------------------------------------------------


def fmt_num(value: float) -> str:
    return f"{value:g}" if abs(value) < 1e6 else f"{value:.0f}"


def fmt_elapsed(seconds: int) -> str:
    sign = "-" if seconds < 0 else "+"
    s = abs(seconds)
    return f"T{sign}{s // 3600}h{(s % 3600) // 60:02d}m"


def fmt_minutes(seconds: int) -> str:
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 120 else f"{minutes / 60:.1f} h"


def human(value: str | None) -> str:
    return "" if value is None else value.replace("_", " ").lower()


def type_label(otype: str, method: str | None = None) -> str:
    label = TYPE_LABEL.get(otype, human(otype))
    return f"{label} ({human(method)})" if method else label


_TAG = re.compile(r"<\s*/?\s*[A-Za-z!?][^<>]{0,80}>?")


def neutralize_markup(text: str) -> str:
    """Remove tag-like markup (e.g. ``</medsignal_context>``) so untrusted text cannot open
    or close prompt sections; comparators such as ``<= 91`` or ``> 130`` are kept."""
    return _TAG.sub("[markup removed]", text)


def sanitize(text: str, limit: int = MAX_DETAIL_CHARS) -> str:
    """Untrusted strings -> single-line text without tag-like markup."""
    cleaned = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    cleaned = neutralize_markup(cleaned)
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1] + "…"


# --- Context -----------------------------------------------------------------------------


@dataclass
class BuiltContext:
    mode: AssistantMode
    time_context: TimeContext
    header: list[str]
    items: list[EvidenceItem] = field(default_factory=list)
    datasets: set[SD] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    stay_id: uuid.UUID | None = None
    source_dataset: SD | None = None
    # Observation types with a current (fresh) latest value; used to reject "unavailable"
    # claims about them.
    current_types: set[str] = field(default_factory=set)
    # Missing or overdue information, computed by MedSignal (never by the model).
    missing: list[str] = field(default_factory=list)
    # Key facts stated by MedSignal itself (section, text with [refs], refs).
    facts: list[tuple[str, str, list[str]]] = field(default_factory=list)
    quality_ref: str | None = None
    _counters: dict[str, int] = field(default_factory=dict)
    _obs_refs: dict[uuid.UUID, str] = field(default_factory=dict)

    @property
    def by_ref(self) -> dict[str, EvidenceItem]:
        return {i.ref: i for i in self.items}

    def add(
        self,
        prefix: str,
        kind: EvidenceKind,
        title: str,
        detail: str,
        *,
        elapsed: int | None = None,
        time_label: str | None = None,
        dataset: SD | None = None,
        link: EvidenceLink | None = None,
    ) -> str:
        if prefix in ("S", "X"):
            ref = prefix if prefix == "S" else f"X{self._counters.get('X', 0) + 1}"
        else:
            ref = f"{prefix}{self._counters.get(prefix, 0) + 1}"
        self._counters[prefix] = self._counters.get(prefix, 0) + 1
        if dataset is not None:
            self.datasets.add(dataset)
        self.items.append(
            EvidenceItem(
                ref=ref,
                kind=kind,
                title=sanitize(title, 160),
                detail=sanitize(detail),
                time_label=time_label,
                elapsed_seconds=elapsed,
                source_dataset=dataset,
                link=link,
            )
        )
        return ref

    def fact(self, section: str, text: str, *refs: str) -> None:
        cited = " ".join(f"[{r}]" for r in refs)
        self.facts.append((section, sanitize(f"{text} {cited}".strip(), 500), list(refs)))

    def prompt_block(self) -> str:
        lines = [*self.header, ""]
        for item in self.items:
            when = f" [{item.time_label}]" if item.time_label else ""
            lines.append(f"[{item.ref}] {item.title}{when}: {item.detail}")
        return "\n".join(lines)


@dataclass
class _Scope:
    window: ReplayWindow
    t: int
    live: bool
    now: datetime | None

    def label(self, elapsed: int) -> str:
        base = fmt_elapsed(elapsed)
        if self.live:
            ts = self.window.admission + timedelta(seconds=elapsed)
            return f"{base}, {ts:%Y-%m-%d %H:%M} UTC"
        return base

    def link(self, *, observation_id: uuid.UUID | None = None) -> EvidenceLink:
        if self.live:
            return EvidenceLink(
                target="live", stay_id=self.window.stay_id, observation_id=observation_id
            )
        return EvidenceLink(
            target="replay",
            stay_id=self.window.stay_id,
            elapsed_seconds=self.t,
            observation_id=observation_id,
        )


def build_context(
    session: Session,
    request: AssistantContextRequest,
    intents: Iterable[Intent],
    *,
    now: datetime,
) -> BuiltContext:
    wanted = set(intents)
    if request.mode == AssistantMode.GENERAL or request.stay_id is None:
        ctx = BuiltContext(
            mode=AssistantMode.GENERAL,
            time_context=TimeContext(
                mode=AssistantMode.GENERAL,
                description="General MedSignal question; no patient data retrieved.",
            ),
            header=["Scope: general question about MedSignal. No patient data is included."],
        )
        _platform(ctx)
        _rules(ctx, None)
        _model_status(ctx)
        return ctx

    if request.mode == AssistantMode.LIVE:
        window = get_live_window(session, request.stay_id, now, source_dataset=SD.VIRTUAL_HOSPITAL)
        scope = _Scope(window, window.duration_seconds, live=True, now=now)
    else:
        window = get_window(session, request.stay_id)
        assert request.elapsed_seconds is not None
        scope = _Scope(window, window.validate_elapsed(request.elapsed_seconds), False, None)

    lookback = request.lookback_minutes * 60
    since = max(0, scope.t - lookback)
    snapshot = build_snapshot(session, window, scope.t, since=since)
    ctx = _base(scope, snapshot, lookback)

    focus = _focus_alert(session, ctx, scope, snapshot, request)
    if Intent.GENERAL in wanted:
        _platform(ctx)
    if wanted & {Intent.ALERT_EXPLANATION, Intent.DETERIORATION_QUESTION} or focus:
        _alerts(session, ctx, scope, snapshot, focus, detailed=True)
    elif wanted & {Intent.TIMELINE_SUMMARY, Intent.RECENT_CHANGES, Intent.DATA_QUALITY}:
        _alerts(session, ctx, scope, snapshot, None, detailed=False)
    if wanted & {Intent.TIMELINE_SUMMARY, Intent.RECENT_CHANGES, Intent.DETERIORATION_QUESTION}:
        _changes(session, ctx, scope, snapshot, lookback)
    if wanted & {Intent.TIMELINE_SUMMARY, Intent.RECENT_CHANGES}:
        _treatments(ctx, scope, snapshot)
    _quality(
        ctx,
        scope,
        snapshot.data_quality,
        detailed=bool(
            wanted
            & {Intent.DATA_QUALITY, Intent.MISSING_INFORMATION, Intent.DETERIORATION_QUESTION}
        ),
    )
    if Intent.MISSING_INFORMATION in wanted:
        _missing(ctx, snapshot)
    _model_status(ctx)
    return ctx


# --- Builders ------------------------------------------------------------------------------


def _base(scope: _Scope, snap: ReplaySnapshot, lookback: int) -> BuiltContext:
    w = scope.window
    if scope.live:
        assert scope.now is not None
        desc = (
            f"Live Virtual Hospital view (simulated data) as of {scope.now:%Y-%m-%d %H:%M} UTC, "
            f"{fmt_elapsed(scope.t)} since ICU admission."
        )
    else:
        desc = (
            f"Historical replay at {fmt_elapsed(scope.t)} (elapsed since ICU admission); only "
            "data available at that time is used."
        )
    ctx = BuiltContext(
        mode=AssistantMode.LIVE if scope.live else AssistantMode.REPLAY,
        time_context=TimeContext(
            mode=AssistantMode.LIVE if scope.live else AssistantMode.REPLAY,
            evaluated_elapsed_seconds=scope.t,
            as_of=scope.now,
            lookback_seconds=lookback,
            description=desc,
        ),
        header=[
            f"Scope: one ICU stay. Source: {SOURCE_LABEL[w.source_dataset]}.",
            f"Time: {desc} Times are written T+<hours>h<minutes>m since ICU admission.",
            f"Recent-change window: the last {fmt_minutes(lookback)} before the evaluation time.",
            "The patient is referred to as 'the patient'; no identifiers are provided.",
        ],
        stay_id=w.stay_id,
        source_dataset=w.source_dataset,
    )
    ctx.add(
        "S",
        "stay",
        "Stay context",
        f"Unit: {w.unit_name}. Source: {SOURCE_LABEL[w.source_dataset]}. Evaluated at "
        f"{fmt_elapsed(scope.t)}. Observations available so far: "
        f"{snap.available_observation_count}; treatment segments available: "
        f"{snap.available_treatment_segment_count}.",
        elapsed=scope.t,
        time_label=scope.label(scope.t),
        dataset=w.source_dataset,
        link=scope.link(),
    )
    quality = {
        (m.observation_type, m.measurement_method): m for m in snap.data_quality.measurements
    }
    for lv in sorted(snap.latest, key=lambda v: (v.observation_type, v.measurement_method)):
        _observation(
            ctx,
            scope,
            lv.observation,
            latest=True,
            quality=quality.get((lv.observation_type, lv.measurement_method)),
        )
    if not snap.latest:
        ctx.notes.append("No observations were available at the evaluation time.")
        ctx.fact("latest", "No observations were available at the evaluation time.", "S")
    for lv in sorted(snap.latest, key=lambda v: (v.observation_type, v.measurement_method)):
        o = lv.observation
        ref = ctx._obs_refs[o.id]
        ctx.fact(
            "latest",
            f"{type_label(o.observation_type, o.measurement_method)}: {fmt_num(o.value)} "
            f"{o.unit}, charted {fmt_elapsed(o.charted_elapsed_seconds)}, available "
            f"{fmt_elapsed(o.available_elapsed_seconds)}.",
            ref,
        )
    for lv in snap.latest:
        mq = quality.get((lv.observation_type, lv.measurement_method))
        if mq is None:
            continue
        if mq.freshness_status == "GOOD":
            ctx.current_types.add(lv.observation_type)
        elif mq.freshness_status in ("WARNING", "FAIL") and mq.superseded_by_method is None:
            overdue = (
                f"{type_label(lv.observation_type, lv.measurement_method)}: latest value is "
                f"overdue (charted {fmt_elapsed(lv.observation.charted_elapsed_seconds)}, "
                f"{fmt_minutes(mq.age_seconds)} before the evaluation time)."
            )
            ctx.missing.append(overdue)
            ctx.fact("missing", overdue, ctx._obs_refs[lv.observation.id])
    present = {lv.observation_type for lv in snap.latest}
    ctx.missing += [
        f"No {type_label(t)} value has been available so far."
        for t in DEFAULT_PROFILE.expected_types
        if t not in present
    ]
    return ctx


def _observation(
    ctx: BuiltContext,
    scope: _Scope,
    o: ReplayObservation,
    *,
    latest: bool = False,
    quality: MeasurementQuality | None = None,
    note: str | None = None,
) -> str:
    if o.id in ctx._obs_refs:
        return ctx._obs_refs[o.id]
    parts = [
        f"{fmt_num(o.value)} {o.unit}",
        f"method: {human(o.measurement_method)}",
        f"charted {fmt_elapsed(o.charted_elapsed_seconds)}",
        f"available to MedSignal {fmt_elapsed(o.available_elapsed_seconds)}",
    ]
    if latest:
        parts.insert(0, "latest available value")
        parts.append(f"age {fmt_minutes(scope.t - o.charted_elapsed_seconds)} at evaluation")
    if quality is not None:
        parts.append(f"data-quality status {quality.status}, freshness {quality.freshness_status}")
        if quality.superseded_by_method:
            parts.append(
                f"a more recent {human(quality.superseded_by_method)} value of this type exists"
            )
        for f in quality.findings[:3]:
            if f.severity != "INFO":
                parts.append(f"{f.severity}: {f.message}")
    if note:
        parts.append(note)
    ref = ctx.add(
        "O",
        "observation",
        type_label(o.observation_type, o.measurement_method),
        "; ".join(parts) + ".",
        elapsed=o.charted_elapsed_seconds,
        time_label=scope.label(o.charted_elapsed_seconds),
        dataset=o.source_dataset,
        link=scope.link(observation_id=o.id),
    )
    ctx._obs_refs[o.id] = ref
    return ref


def _changes(
    session: Session, ctx: BuiltContext, scope: _Scope, snap: ReplaySnapshot, lookback: int
) -> None:
    start = max(0, scope.t - lookback)
    w = scope.window
    before = {
        (o.observation_type, o.measurement_method): o
        for o in q.latest_by_type_and_method(session, w, w.at(start))
    }
    window_values: dict[tuple[str, str], list[float]] = {}
    for o in snap.new_observations:
        window_values.setdefault((o.observation_type, o.measurement_method), []).append(o.value)
    unchanged: list[tuple[str, str]] = []
    for lv in sorted(snap.latest, key=lambda v: (v.observation_type, v.measurement_method)):
        key = (lv.observation_type, lv.measurement_method)
        now_o = lv.observation
        prev = before.get(key)
        values = window_values.get(key, [])
        label = type_label(lv.observation_type, lv.measurement_method)
        if prev is None:
            text = (
                f"No value of this type was available at {fmt_elapsed(start)}; latest is "
                f"{fmt_num(now_o.value)} {now_o.unit}."
            )
        elif prev.id == now_o.id:
            text = (
                f"No new value since {fmt_elapsed(start)}; the latest value "
                f"{fmt_num(now_o.value)} {now_o.unit} was charted "
                f"{fmt_elapsed(now_o.charted_elapsed_seconds)}."
            )
        else:
            text = (
                f"From {fmt_num(prev.numeric_value)} {prev.unit} (latest available at "
                f"{fmt_elapsed(start)}, charted {fmt_elapsed(w.elapsed_floor(prev.charted_at))}) "
                f"to {fmt_num(now_o.value)} {now_o.unit} (charted "
                f"{fmt_elapsed(now_o.charted_elapsed_seconds)})."
            )
        if values:
            text += (
                f" {len(values)} value(s) became available in the window; range "
                f"{fmt_num(min(values))} to {fmt_num(max(values))} {now_o.unit}."
            )
        cref = ctx.add(
            "C",
            "change",
            f"{label}: change over the last {fmt_minutes(scope.t - start)}",
            text,
            elapsed=scope.t,
            time_label=f"{fmt_elapsed(start)} to {fmt_elapsed(scope.t)}",
            dataset=now_o.source_dataset,
            link=scope.link(observation_id=now_o.id),
        )
        if values or (prev is not None and prev.id != now_o.id):
            ctx.fact("changes", f"{label}: {text}", cref)
        else:
            unchanged.append((label, cref))
    if unchanged:
        ctx.fact(
            "changes",
            f"No new value since {fmt_elapsed(start)} for: "
            + ", ".join(label for label, _ in unchanged)
            + ".",
            *[r for _, r in unchanged],
        )
    if snap.new_observations_truncated:
        ctx.notes.append(
            f"Only the first {len(snap.new_observations)} of {snap.new_observation_count} "
            "observations in the recent-change window were examined for ranges."
        )
    raised = [
        a
        for a in snap.alerts.active + snap.alerts.recently_cleared
        if a.raised_elapsed_seconds >= start
    ]
    cleared = [
        a for a in snap.alerts.recently_cleared if (a.cleared_elapsed_seconds or -1) >= start
    ]
    activity = (
        f"Alerts raised since {fmt_elapsed(start)}: {len(raised)}"
        + (f" ({', '.join(sorted({a.title for a in raised})[:6])})" if raised else "")
        + f". Alerts whose condition cleared in the window: {len(cleared)}."
    )
    aref = ctx.add(
        "C",
        "change",
        "Alert activity in the recent-change window",
        activity,
        elapsed=scope.t,
        time_label=f"{fmt_elapsed(start)} to {fmt_elapsed(scope.t)}",
        dataset=scope.window.source_dataset,
        link=scope.link(),
    )
    ctx.fact("changes", activity, aref)


def _treatments(ctx: BuiltContext, scope: _Scope, snap: ReplaySnapshot) -> None:
    active = snap.treatments.active[:MAX_TREATMENTS]
    if not active:
        tref = ctx.add(
            "T",
            "treatment",
            "Treatment context",
            "No treatment segment recorded in MedSignal was running at the evaluation time "
            "(MedSignal records vasopressor infusion segments only, where available).",
            elapsed=scope.t,
            time_label=scope.label(scope.t),
            dataset=scope.window.source_dataset,
        )
        ctx.fact("treatments", "No recorded treatment segment was running.", tref)
        return
    for s in active:
        rate = f"{fmt_num(s.rate)} {s.rate_unit}" if s.rate is not None else "rate not recorded"
        tref = ctx.add(
            "T",
            "treatment",
            f"Running treatment segment: {s.medication_name}",
            f"Recorded rate {rate}; started {fmt_elapsed(s.start_elapsed_seconds)}; "
            f"available to MedSignal {fmt_elapsed(s.available_elapsed_seconds)}; still running "
            "at the evaluation time (end not yet known).",
            elapsed=s.start_elapsed_seconds,
            time_label=scope.label(s.start_elapsed_seconds),
            dataset=scope.window.source_dataset,
            link=scope.link(),
        )
        ctx.fact(
            "treatments",
            f"Running: {s.medication_name}, recorded rate {rate}, started "
            f"{fmt_elapsed(s.start_elapsed_seconds)}.",
            tref,
        )


def _quality(
    ctx: BuiltContext, scope: _Scope, dq: DataQualityAssessment, *, detailed: bool
) -> None:
    ri = (
        f" Experimental reliability index {dq.reliability_index:.2f} (not a probability)."
        if dq.reliability_index is not None
        else ""
    )
    qref = ctx.add(
        "Q",
        "quality",
        "Data-quality assessment (overall)",
        f"Overall status {dq.overall_status}. {dq.overall_explanation}{ri} This describes "
        "the recorded data, not the patient's condition.",
        elapsed=dq.assessed_elapsed_seconds,
        time_label=scope.label(dq.assessed_elapsed_seconds),
        dataset=scope.window.source_dataset,
        link=scope.link(),
    )
    ctx.quality_ref = qref
    ctx.fact(
        "quality",
        f"Data quality overall: {dq.overall_status} (describes the recorded data, not the "
        "patient's condition).",
        qref,
    )
    for d in dq.dimensions:
        dref = ctx.add(
            "Q",
            "quality",
            f"Data quality: {d.dimension}",
            f"Status {d.status}. {d.summary}",
            elapsed=dq.assessed_elapsed_seconds,
            time_label=scope.label(dq.assessed_elapsed_seconds),
            dataset=scope.window.source_dataset,
            link=scope.link(),
        )
        if d.status in ("WARNING", "FAIL"):
            ctx.fact("quality_dimensions", f"{d.dimension}: {d.status}. {d.summary}", dref)
    if not detailed:
        return
    findings = [f for d in dq.dimensions for f in d.findings if f.severity != "INFO"]
    findings.sort(key=lambda f: (f.severity != "FAIL", f.dimension, f.rule_id))
    for f in findings[:MAX_FINDINGS]:
        bits = [f"{f.severity} ({f.dimension}, rule {f.rule_id}): {f.message}"]
        if f.observation_type:
            bits.append(f"measurement: {type_label(f.observation_type, f.measurement_method)}")
        if f.value is not None:
            bits.append(f"value {fmt_num(f.value)} {f.unit or ''}".strip())
        if f.threshold:
            bits.append(f"limit: {f.threshold}")
        fref = ctx.add(
            "Q",
            "quality",
            f"Data-quality finding: {f.rule_id}",
            "; ".join(bits) + ".",
            elapsed=dq.assessed_elapsed_seconds,
            time_label=scope.label(dq.assessed_elapsed_seconds),
            dataset=scope.window.source_dataset,
            link=scope.link(),
        )
        what = (
            type_label(f.observation_type, f.measurement_method) + ": "
            if f.observation_type
            else ""
        )
        value = (
            f" (value {fmt_num(f.value)} {f.unit or ''})".rstrip() if f.value is not None else ""
        )
        ctx.fact("quality_findings", f"{f.severity}, {f.dimension}: {what}{f.message}{value}", fref)
    if len(findings) > MAX_FINDINGS:
        ctx.notes.append(
            f"{len(findings) - MAX_FINDINGS} further data-quality findings were not included."
        )


def _missing(ctx: BuiltContext, snap: ReplaySnapshot) -> None:
    present = {lv.observation_type for lv in snap.latest}
    never = [t for t in DEFAULT_PROFILE.expected_types if t not in present]
    mref = ctx.add(
        "P",
        "platform",
        "Observation types with no available value",
        (
            "No value has been available at the evaluation time for: "
            + ", ".join(type_label(t) for t in never)
            + ". Missing values are unknown, not normal."
        )
        if never
        else "Every expected vital-sign type has at least one available value.",
        dataset=None,
    )
    href = ctx.add(
        "P",
        "platform",
        "Information MedSignal does not hold",
        PLATFORM_FACTS[2][1],
        dataset=None,
    )
    ctx.fact(
        "missing",
        (
            "No value has been available for: "
            + ", ".join(type_label(t) for t in never)
            + " (unknown, not normal)."
        )
        if never
        else "Every expected vital-sign type has at least one available value.",
        mref,
    )
    if not ctx.missing and ctx.quality_ref:
        ctx.fact(
            "missing",
            "No latest vital-sign value is overdue at the evaluation time.",
            ctx.quality_ref,
        )
    ctx.fact(
        "missing",
        "MedSignal holds no laboratory results, clinical notes, diagnoses, examination "
        "findings, fluid balance or imaging.",
        href,
    )


def _platform(ctx: BuiltContext) -> None:
    for title, text in PLATFORM_FACTS:
        ctx.add("P", "platform", title, text)


def _rules(ctx: BuiltContext, rule_ids: Iterable[str] | None) -> dict[str, str]:
    ids = (
        list(rule_ids)
        if rule_ids is not None
        else [r.rule_id for r in CLINICAL_RULES] + [r.rule_id for r in VERIFICATION_RULES]
    )
    refs: dict[str, str] = {}
    for rid in dict.fromkeys(ids):
        info = rule_info(rid)
        if info is None:
            continue
        detail = (
            f"Rule {info.rule_id} ({info.category}, ruleset {info.version}, experimental). "
            f"Condition: {info.condition}. Configured review priority: {info.priority}. "
            f"Source: {info.source}. {info.source_note}"
        )
        if rule_ids is not None:
            detail += f" {info.explanation}"
            if info.limitations:
                detail += " Limitations: " + "; ".join(info.limitations)
        refs[rid] = ctx.add(
            "R",
            "rule",
            f"Alert rule: {info.title}",
            detail,
            link=EvidenceLink(target="rules", rule_id=info.rule_id),
        )
    return refs


def _model_status(ctx: BuiltContext) -> None:
    status = risk_model_status()
    ctx.add(
        "X",
        "model_status",
        "Clinical prediction model status",
        f"{status.message} {status.explanation} No risk score exists for any patient.",
        link=EvidenceLink(target="risk_model"),
    )


# --- Alerts ------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Focus:
    episode_id: str
    alert_id: uuid.UUID | None


def _short_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def _persisted_alert_ids(session: Session, stay_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """episode id -> persisted alert id (Virtual Hospital only; bounded)."""
    rows = session.execute(
        select(Alert.id, Alert.episode_key)
        .where(Alert.icu_stay_id == stay_id, Alert.episode_key.is_not(None))
        .order_by(Alert.triggered_at.desc())
        .limit(200)
    ).all()
    return {_short_hash(key): aid for aid, key in rows if key}


def _focus_alert(
    session: Session,
    ctx: BuiltContext,
    scope: _Scope,
    snap: ReplaySnapshot,
    request: AssistantContextRequest,
) -> _Focus | None:
    if request.alert_id is not None:
        alert = session.get(Alert, request.alert_id)
        if (
            alert is None
            or alert.icu_stay_id != scope.window.stay_id
            or alert.source_dataset != SD.VIRTUAL_HOSPITAL
        ):
            raise NotFoundError("The alert was not found for this Virtual Hospital stay.")
        if not alert.episode_key:
            raise NotFoundError("This alert was not produced by the alert engine.")
        return _Focus(_short_hash(alert.episode_key), alert.id)
    if request.episode_id is not None:
        upto = scope.window.at(scope.t)
        timeline = stay_timeline(session, scope.window)
        known = {
            engine_episode_id(ep)
            for ep in timeline.episodes
            if ep.raised_at is not None and ep.raised_at <= upto
        }
        if request.episode_id not in known:
            raise NotFoundError("This alert episode does not exist at the selected replay time.")
        return _Focus(request.episode_id, None)
    return None


PRIORITY_POLICY = {
    AlertCategory.CLINICAL_OBSERVATION: (
        "Clinical observation alerts take the review priority configured on their rule; data "
        "quality never lowers it (uncertainty is shown as the evidence state instead)."
    ),
    AlertCategory.DATA_VERIFICATION: (
        "Data-verification alerts are MEDIUM when the underlying data-quality finding is a "
        "FAIL and LOW when it is a WARNING; they are never HIGH."
    ),
}
EVIDENCE_TEXT = {
    "CLINICAL_CONCERN": "possible clinical concern (no data-quality reservation recorded)",
    "MEASUREMENT_NEEDS_VERIFICATION": "the measurement needs verification",
    "INSUFFICIENT_INFORMATION": "insufficient information (a triggering value is implausible)",
    "DATA_PROBLEM": "data problem (data-verification alert)",
}


def _alert_detail(alert: ReplayAlert, scope: _Scope, obs_refs: list[str]) -> str:
    state = (
        "ACTIVE (condition still met)"
        if alert.state == "ACTIVE"
        else f"condition cleared {fmt_elapsed(alert.cleared_elapsed_seconds or 0)}"
    )
    parts = [
        f"{alert.category} alert from rule {alert.rule_id} (ruleset {alert.rule_version})",
        f"review priority {alert.priority} (software ordering, not clinical triage)",
        f"evidence state: {EVIDENCE_TEXT.get(alert.evidence_state, alert.evidence_state)}",
        f"state: {state}",
        f"condition first met {fmt_elapsed(alert.condition_onset_elapsed_seconds)}, alert "
        f"raised {fmt_elapsed(alert.raised_elapsed_seconds)}",
        f"summary: {alert.summary}",
    ]
    if alert.condition:
        parts.append(f"configured condition: {alert.condition}")
    if obs_refs:
        parts.append("triggering observations: " + ", ".join(obs_refs))
    for f in alert.quality_findings[:4]:
        parts.append(f"related data-quality finding {f.rule_id} ({f.severity}): {f.message}")
    for n in alert.evidence_notes[:3]:
        parts.append(f"note: {n}")
    return "; ".join(parts) + "."


def _alert_observation(alert: ReplayAlert) -> list[ReplayObservation]:
    out = []
    for o in alert.observations:
        out.append(
            ReplayObservation(
                id=uuid.UUID(o.id),
                observation_type=o.observation_type,
                measurement_method=o.measurement_method,
                value=o.value,
                unit=o.unit,
                normalized_value=o.canonical_value,
                normalized_unit=None,
                charted_elapsed_seconds=o.charted_elapsed_seconds,
                recorded_elapsed_seconds=None,
                available_elapsed_seconds=o.available_elapsed_seconds,
                stay_position=StayPosition.WITHIN_STAY,
                source_dataset=SD(o.source_dataset),
                source_item_identifier=None,
            )
        )
    return out


def _alerts(
    session: Session,
    ctx: BuiltContext,
    scope: _Scope,
    snap: ReplaySnapshot,
    focus: _Focus | None,
    *,
    detailed: bool,
) -> None:
    alerts = snap.alerts
    persisted = _persisted_alert_ids(session, scope.window.stay_id) if scope.live else {}
    listed = alerts.active[:MAX_ALERTS] + alerts.recently_cleared[:MAX_CLEARED]
    focus_alert: ReplayAlert | None = None
    if focus is not None:
        focus_alert = next(
            (
                a
                for a in alerts.active + alerts.recently_cleared
                if a.episode_id == focus.episode_id
            ),
            None,
        )
        if focus_alert is None:
            focus_alert = _episode_alert(session, scope, focus.episode_id)
        if focus_alert is not None:
            listed = [focus_alert] + [a for a in listed if a.episode_id != focus.episode_id]
    counts = alerts.counts
    oref = ctx.add(
        "A",
        "alert",
        "Alert overview at the evaluation time",
        f"Active alerts: {len(alerts.active)} (clinical observation "
        f"{sum(a.category == 'CLINICAL_OBSERVATION' for a in alerts.active)}, data verification "
        f"{sum(a.category == 'DATA_VERIFICATION' for a in alerts.active)}). Recently cleared "
        f"(last 6 h): {len(alerts.recently_cleared)}. Conditions met but not yet raised "
        f"(waiting for minimum duration): {counts.get('pending', 0)}. Ruleset "
        f"{alerts.ruleset_version} (experimental).",
        elapsed=scope.t,
        time_label=scope.label(scope.t),
        dataset=scope.window.source_dataset,
        link=scope.link(),
    )
    n_clin = sum(a.category == "CLINICAL_OBSERVATION" for a in alerts.active)
    ctx.fact(
        "alerts",
        f"Active alerts: {len(alerts.active)} ({n_clin} clinical observation, "
        f"{len(alerts.active) - n_clin} data verification); experimental rules, review "
        "prompts only.",
        oref,
    )
    if focus is not None and focus_alert is None:
        ctx.notes.append("The selected alert's evidence was not available at this time.")
    rule_ids = []
    for alert in listed:
        obs_refs = (
            [_observation(ctx, scope, o) for o in _alert_observation(alert)] if detailed else []
        )
        alert_id = persisted.get(alert.episode_id) if scope.live else None
        is_focus = focus is not None and alert.episode_id == focus.episode_id
        if is_focus and focus is not None and focus.alert_id is not None:
            alert_id = focus.alert_id
        link = (
            EvidenceLink(target="alert", alert_id=alert_id, stay_id=scope.window.stay_id)
            if alert_id is not None
            else scope.link()
        )
        detail = _alert_detail(alert, scope, obs_refs)
        if detailed:
            detail += " Priority policy: " + PRIORITY_POLICY[alert.category]
        ref = ctx.add(
            "A",
            "alert",
            ("Selected alert: " if is_focus else "Alert: ") + alert.title,
            detail,
            elapsed=alert.raised_elapsed_seconds,
            time_label=scope.label(alert.raised_elapsed_seconds),
            dataset=scope.window.source_dataset,
            link=link,
        )
        rule_ids.append(alert.rule_id)
        state = (
            "condition still met"
            if alert.state == "ACTIVE"
            else f"condition cleared {fmt_elapsed(alert.cleared_elapsed_seconds or 0)}"
        )
        section = (
            "verification_alerts" if alert.category == "DATA_VERIFICATION" else "clinical_alerts"
        )
        if not is_focus:
            ctx.fact(
                section,
                f"{alert.title} ({human(alert.category)}, "
                f"review priority {alert.priority}, raised "
                f"{fmt_elapsed(alert.raised_elapsed_seconds)}, {state}).",
                ref,
            )
            continue
        _focus_facts(ctx, alert, ref, obs_refs, state)
        _preceding(session, ctx, scope, alert)
        _recurrence(session, ctx, scope, alert, alert_id)
    if detailed:
        refs = _rules(ctx, rule_ids[:6])
        if focus_alert is not None and focus_alert.rule_id in refs:
            info = rule_info(focus_alert.rule_id)
            if info is not None:
                ctx.fact(
                    "alert_focus",
                    f"Rule {info.rule_id} is experimental. Threshold source: {info.source}.",
                    refs[focus_alert.rule_id],
                )


def _focus_facts(
    ctx: BuiltContext, alert: ReplayAlert, ref: str, obs_refs: list[str], state: str
) -> None:
    ctx.fact(
        "alert_focus",
        f"{alert.title}: rule {alert.rule_id} ({human(alert.category)} alert). "
        + (f"Configured condition: {alert.condition}." if alert.condition else ""),
        ref,
    )
    for o, oref in zip(alert.observations, obs_refs, strict=False):
        ctx.fact(
            "alert_focus",
            f"Triggering value: {type_label(o.observation_type, o.measurement_method)} "
            f"{fmt_num(o.value)} {o.unit}, charted {fmt_elapsed(o.charted_elapsed_seconds)}, "
            f"available to MedSignal {fmt_elapsed(o.available_elapsed_seconds)}.",
            oref,
        )
    for f in alert.quality_findings[:3]:
        ctx.fact("alert_focus", f"Related data-quality finding ({f.severity}): {f.message}", ref)
    ctx.fact(
        "alert_focus",
        f"Evidence state: {EVIDENCE_TEXT.get(alert.evidence_state, alert.evidence_state)}.",
        ref,
    )
    ctx.fact(
        "alert_focus",
        f"Review priority {alert.priority} (software ordering, not triage). "
        + PRIORITY_POLICY[alert.category],
        ref,
    )
    ctx.fact(
        "alert_focus",
        f"Condition first met {fmt_elapsed(alert.condition_onset_elapsed_seconds)}, alert "
        f"raised {fmt_elapsed(alert.raised_elapsed_seconds)}; {state}.",
        ref,
    )


def _episode_alert(session: Session, scope: _Scope, episode: str) -> ReplayAlert | None:
    """An episode raised by T that is no longer listed (cleared > 6 h before T)."""
    upto = scope.window.at(scope.t)
    for ep in stay_timeline(session, scope.window).episodes:
        if engine_episode_id(ep) == episode and ep.raised_at is not None and ep.raised_at <= upto:
            return replay_alert(scope.window, ep, upto)
    return None


def _preceding(session: Session, ctx: BuiltContext, scope: _Scope, alert: ReplayAlert) -> None:
    """Values of the alert's observation type in the 2 h before its condition onset."""
    if alert.scope_observation_type is None:
        return
    w = scope.window
    onset = w.at(alert.condition_onset_elapsed_seconds)
    rows, _ = q.newly_available_observations(
        session, w, onset - PRECEDING_WINDOW, min(onset, w.at(scope.t)), 200
    )
    same = [o for o in rows if o.observation_type == alert.scope_observation_type][-MAX_PRECEDING:]
    if not same:
        nref = ctx.add(
            "C",
            "change",
            "Before the alert",
            f"No {type_label(alert.scope_observation_type)} value became available in the 2 h "
            "before the condition was first met.",
            elapsed=alert.condition_onset_elapsed_seconds,
            time_label=fmt_elapsed(alert.condition_onset_elapsed_seconds),
            dataset=w.source_dataset,
        )
        ctx.fact(
            "alert_before",
            f"No {type_label(alert.scope_observation_type)} value became available in the 2 h "
            "before the condition was first met.",
            nref,
        )
        return
    series = ", ".join(
        f"{fmt_num(o.numeric_value)} {o.unit} ({human(o.measurement_method)}, charted "
        f"{fmt_elapsed(w.elapsed_floor(o.charted_at))})"
        for o in same
    )
    pref = ctx.add(
        "C",
        "change",
        f"Before the alert: {type_label(alert.scope_observation_type)} values",
        f"Values that became available in the 2 h before the condition was first met "
        f"({fmt_elapsed(alert.condition_onset_elapsed_seconds)}): {series}.",
        elapsed=alert.condition_onset_elapsed_seconds,
        time_label=f"{fmt_elapsed(alert.condition_onset_elapsed_seconds - 7200)} to "
        f"{fmt_elapsed(alert.condition_onset_elapsed_seconds)}",
        dataset=w.source_dataset,
        link=scope.link(),
    )
    ctx.fact(
        "alert_before",
        f"Before the condition was first met, {len(same)} "
        f"{type_label(alert.scope_observation_type)} value(s) became available: {series}.",
        pref,
    )


def _recurrence(
    session: Session,
    ctx: BuiltContext,
    scope: _Scope,
    alert: ReplayAlert,
    alert_id: uuid.UUID | None,
) -> None:
    upto = scope.window.at(scope.t)
    earlier = [
        ep
        for ep in stay_timeline(session, scope.window).episodes
        if ep.onset.rule_id == alert.rule_id
        and ep.raised_at is not None
        and ep.raised_at <= upto
        and ep.opened_at < scope.window.at(alert.condition_onset_elapsed_seconds)
        and engine_episode_id(ep) != alert.episode_id
    ]
    text = f"Earlier raised episodes of rule {alert.rule_id} in this stay by the evaluation time: "
    text += str(len(earlier))
    if earlier:
        last = max(earlier, key=lambda e: e.opened_at)
        cleared = last.cleared_at if last.cleared_at and last.cleared_at <= upto else None
        text += (
            "; the most recent was raised "
            + fmt_elapsed(scope.window.elapsed_floor(last.raised_at or last.opened_at))
            + (
                f" and its condition cleared {fmt_elapsed(scope.window.elapsed_floor(cleared))}"
                if cleared
                else ""
            )
        )
    text += "."
    if alert_id is not None:
        detail = get_alert_detail(session, alert_id)
        events = [
            f"{e.event_type} {fmt_elapsed(scope.window.elapsed_floor(e.occurred_at))}"
            for e in detail.events
            if e.occurred_at <= upto
        ][:10]
        text += f" Persisted alert status: {detail.status}. Lifecycle events: {', '.join(events)}."
        recurrence = next(
            (e.metadata.get("recurrence_of") for e in detail.events if e.event_type == "CREATED"),
            None,
        )
        if recurrence:
            text += " This alert is recorded as a recurrence of an earlier alert of the same rule."
    rref = ctx.add(
        "A",
        "alert",
        "Related and recurring episodes",
        text,
        elapsed=scope.t,
        time_label=scope.label(scope.t),
        dataset=scope.window.source_dataset,
        link=EvidenceLink(target="alert", alert_id=alert_id) if alert_id else scope.link(),
    )
    ctx.fact("alert_focus", text, rref)
