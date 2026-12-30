"""Phase 11: data-quality-aware alert engine (rules, episodes, replay, lifecycle, API)."""

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alert_engine import timeline as tl
from app.alert_engine.clinical import Match, evaluate_clinical
from app.alert_engine.config import CLINICAL_RULES, MIN_DURATION, VERIFICATION_RULES
from app.alert_engine.episodes import EpisodeTracker
from app.alert_engine.lifecycle import acknowledge, resolve, sync_live_alerts
from app.alert_engine.replay import alerts_at
from app.alert_engine.rules import Comparator
from app.alert_engine.timeline import build_timeline
from app.alert_engine.verification import evaluate_verification
from app.core.config import Settings, get_settings
from app.core.errors import ConflictError
from app.data_quality.engine import assess
from app.data_quality.types import ObsView
from app.db.session import get_db
from app.devtools.seed import seed_demo_data
from app.main import create_app
from app.models import Alert, AlertEvent
from app.models.enums import (
    AlertCategory,
    AlertEventType,
    AlertPriority,
    AlertStatus,
    EvidenceState,
)
from app.models.enums import MeasurementMethod as MM
from app.models.enums import ObservationType as OT
from app.models.enums import SourceDataset as SD
from app.replay.timeline import ReplayWindow
from app.services.dashboard import build_overview
from tests.factories import make_observation, make_patient, make_stay
from tests.test_data_quality import ADM as T0
from tests.test_data_quality import at, full_set, obs

BY_ID = {r.rule_id: r for r in CLINICAL_RULES}


def matches(observations: list[ObsView], minutes: float) -> list[Match]:
    t = at(minutes)
    available = [o for o in observations if o.available_at <= t]
    quality = assess(available, t, T0)
    return evaluate_clinical(CLINICAL_RULES, available, quality, t) + evaluate_verification(
        VERIFICATION_RULES, quality, t
    )


def ids(ms: list[Match]) -> set[str]:
    return {m.rule_id for m in ms}


def with_value(
    otype: OT, value: float, *, method: MM = MM.UNKNOWN, times: tuple[float, ...] = (60,)
) -> list[ObsView]:
    base = [o for o in full_set(60) if o.observation_type != otype]
    if otype in (OT.MEAN_ARTERIAL_PRESSURE, OT.SYSTOLIC_BLOOD_PRESSURE) and method == MM.UNKNOWN:
        method = MM.NON_INVASIVE
    if otype == OT.OXYGEN_SATURATION and method == MM.UNKNOWN:
        method = MM.OTHER
    out = base + [obs(otype, value, t, method=method) for t in times]
    if otype == OT.MEAN_ARTERIAL_PRESSURE and value < 75:
        # Keep the BP set internally consistent (DBP <= MAP <= SBP).
        out = [o for o in out if o.observation_type != OT.DIASTOLIC_BLOOD_PRESSURE]
        out += [obs(OT.DIASTOLIC_BLOOD_PRESSURE, value - 15, t, method=method) for t in times]
    return out


# --- every threshold rule: boundary behaviour ----------------------------------------------

THRESHOLD_RULES = [r for r in CLINICAL_RULES if r.comparator is not None]


@pytest.mark.parametrize("rule", THRESHOLD_RULES, ids=lambda r: r.rule_id)
def test_threshold_rule_boundaries(rule: Any) -> None:
    assert rule.threshold is not None and rule.comparator is not None
    step = 0.1 if rule.observation_type == OT.TEMPERATURE else 1
    times = (40.0, 60.0) if rule.consecutive > 1 else (60.0,)
    inclusive = rule.comparator in (Comparator.LE, Comparator.GE)
    toward = -step if rule.comparator in (Comparator.LT, Comparator.LE) else step
    at_boundary = ids(matches(with_value(rule.observation_type, rule.threshold, times=times), 61))
    beyond = ids(
        matches(with_value(rule.observation_type, rule.threshold + toward, times=times), 61)
    )
    inside = ids(
        matches(with_value(rule.observation_type, rule.threshold - toward, times=times), 61)
    )
    assert (rule.rule_id in at_boundary) is inclusive
    assert rule.rule_id in beyond
    assert rule.rule_id not in inside


def test_map_persistence_requires_two_values_spanning_15_minutes() -> None:
    rule = "CLIN-MAP-LOW-SUSTAINED"
    assert rule not in ids(matches(with_value(OT.MEAN_ARTERIAL_PRESSURE, 60), 61))
    assert rule not in ids(matches(with_value(OT.MEAN_ARTERIAL_PRESSURE, 60, times=(50, 60)), 61))
    hit = [
        m
        for m in matches(with_value(OT.MEAN_ARTERIAL_PRESSURE, 60, times=(40, 60)), 61)
        if m.rule_id == rule
    ]
    assert hit and hit[0].priority == AlertPriority.HIGH
    assert hit[0].evidence_state == EvidenceState.CLINICAL_CONCERN
    assert len(hit[0].evidence["observations"]) == 2


def test_map_falling_trend_rule() -> None:
    base = [o for o in full_set(60) if o.observation_type != OT.MEAN_ARTERIAL_PRESSURE]
    falling = [
        *base,
        obs(OT.MEAN_ARTERIAL_PRESSURE, 95, 0, method=MM.NON_INVASIVE),
        obs(OT.MEAN_ARTERIAL_PRESSURE, 74, 60, method=MM.NON_INVASIVE),
    ]
    assert "CLIN-MAP-FALLING" in ids(matches(falling, 61))
    slow = [
        *base,
        obs(OT.MEAN_ARTERIAL_PRESSURE, 95, 0, method=MM.NON_INVASIVE),
        obs(OT.MEAN_ARTERIAL_PRESSURE, 76, 60, method=MM.NON_INVASIVE),
    ]
    assert "CLIN-MAP-FALLING" not in ids(matches(slow, 61))
    old_peak = [
        *base,
        obs(OT.MEAN_ARTERIAL_PRESSURE, 95, 0, method=MM.NON_INVASIVE),
        obs(OT.MEAN_ARTERIAL_PRESSURE, 70, 150, method=MM.NON_INVASIVE),
    ]
    assert "CLIN-MAP-FALLING" not in ids(matches(old_peak, 151))  # peak outside 2 h


def test_newer_compatible_method_supersedes_and_methods_never_merge() -> None:
    base = [o for o in full_set(60) if o.observation_type != OT.MEAN_ARTERIAL_PRESSURE]
    cuff_low = [
        obs(OT.MEAN_ARTERIAL_PRESSURE, 60, 30, method=MM.NON_INVASIVE),
        obs(OT.MEAN_ARTERIAL_PRESSURE, 60, 50, method=MM.NON_INVASIVE),
    ]
    superseded = base + cuff_low + [obs(OT.MEAN_ARTERIAL_PRESSURE, 80, 55, method=MM.ARTERIAL)]
    assert "CLIN-MAP-LOW-SUSTAINED" not in ids(matches(superseded, 61))
    mixed = [
        *base,
        obs(OT.MEAN_ARTERIAL_PRESSURE, 60, 30, method=MM.NON_INVASIVE),
        obs(OT.MEAN_ARTERIAL_PRESSURE, 60, 55, method=MM.ARTERIAL),
    ]
    assert "CLIN-MAP-LOW-SUSTAINED" not in ids(matches(mixed, 61))  # one value per method
    low = [m for m in matches(base + cuff_low, 61) if m.rule_id == "CLIN-MAP-LOW-SUSTAINED"]
    assert low and low[0].scope_method == MM.NON_INVASIVE


def test_implausible_value_keeps_priority_but_is_marked_unsupported() -> None:
    # 10 °C cannot be a valid body temperature (plausibility FAIL).
    ms = matches(with_value(OT.TEMPERATURE, 10.0), 61)
    clinical = next(m for m in ms if m.rule_id == "CLIN-TEMP-LOW")
    assert clinical.category == AlertCategory.CLINICAL_OBSERVATION
    assert clinical.priority == AlertPriority.LOW  # rule priority, never changed by quality
    assert clinical.evidence_state == EvidenceState.INSUFFICIENT_INFORMATION
    assert clinical.evidence["quality_findings"]  # quality findings preserved
    assert clinical.evidence["observations"][0]["value"] == 10.0  # original value preserved
    verification = next(m for m in ms if m.rule_id == "DV-IMPLAUSIBLE")
    assert verification.category == AlertCategory.DATA_VERIFICATION
    assert verification.evidence_state == EvidenceState.DATA_PROBLEM
    assert verification.priority == AlertPriority.MEDIUM  # FAIL finding


def test_questionable_value_needs_verification_without_downgrade() -> None:
    # HR 0 is a plausibility *warning* (e.g. probe off): verify, keep the rule priority.
    ms = matches(with_value(OT.HEART_RATE, 0), 61)
    clinical = next(m for m in ms if m.rule_id == "CLIN-HR-LOW")
    assert clinical.priority == AlertPriority.MEDIUM
    assert clinical.evidence_state == EvidenceState.MEASUREMENT_NEEDS_VERIFICATION
    assert next(m for m in ms if m.rule_id == "DV-IMPLAUSIBLE").priority == AlertPriority.LOW


def test_unknown_bp_method_and_stale_value_need_verification() -> None:
    unknown = with_value(OT.SYSTOLIC_BLOOD_PRESSURE, 85, method=MM.UNKNOWN)
    unknown = [o for o in unknown if o.observation_type != OT.SYSTOLIC_BLOOD_PRESSURE] + [
        obs(OT.SYSTOLIC_BLOOD_PRESSURE, 85, 60, method=MM.UNKNOWN)
    ]
    ms = matches(unknown, 61)
    sbp = next(m for m in ms if m.rule_id == "CLIN-SBP-LOW")
    assert sbp.evidence_state == EvidenceState.MEASUREMENT_NEEDS_VERIFICATION
    assert "DV-METHOD-AMBIGUOUS" in ids(ms)
    stale = matches(with_value(OT.OXYGEN_SATURATION, 88), 60 + 8 * 60)
    spo2 = next(m for m in stale if m.rule_id == "CLIN-SPO2-LOW")
    assert spo2.evidence_state == EvidenceState.MEASUREMENT_NEEDS_VERIFICATION
    assert any("overdue" in n for n in spo2.evidence["evidence_notes"])


def test_categories_and_priorities_never_cross() -> None:
    observations = (
        full_set(0)
        + with_value(OT.HEART_RATE, 0)
        + with_value(OT.MEAN_ARTERIAL_PRESSURE, 50, times=(40, 60))
    )
    for m in matches(observations, 61) + matches(full_set(0), 600):
        if m.category == AlertCategory.DATA_VERIFICATION:
            assert m.evidence_state == EvidenceState.DATA_PROBLEM
            assert m.priority in (AlertPriority.LOW, AlertPriority.MEDIUM)
        else:
            assert m.evidence_state != EvidenceState.DATA_PROBLEM
        assert m.priority != AlertPriority.CRITICAL


# --- episodes ----------------------------------------------------------------------------


def _m(rule: str = "CLIN-SPO2-LOW", value: str = "a") -> Match:
    return Match(
        rule,
        AlertCategory.CLINICAL_OBSERVATION,
        OT.OXYGEN_SATURATION,
        MM.OTHER,
        AlertPriority.MEDIUM,
        EvidenceState.CLINICAL_CONCERN,
        "t",
        value,
        {"observations": []},
    )


def test_episode_dedup_clear_and_recurrence() -> None:
    tr = EpisodeTracker()
    tr.update(at(0), [_m()])
    tr.update(at(15), [_m()])  # same condition: same episode
    tr.update(at(30), [])  # cleared
    tr.update(at(45), [_m()])  # recurrence: new episode
    eps = tr.all_episodes
    assert len(eps) == 2
    assert eps[0].cleared_at == at(30) and eps[0].last_met_at == at(15)
    assert eps[1].opened_at == at(45) and eps[1].cleared_at is None
    assert eps[0].key != eps[1].key


def test_transient_verification_episodes_are_suppressed() -> None:
    dv = Match(
        "DV-STALE",
        AlertCategory.DATA_VERIFICATION,
        OT.HEART_RATE,
        MM.UNKNOWN,
        AlertPriority.LOW,
        EvidenceState.DATA_PROBLEM,
        "t",
        "s",
        {},
    )
    tr = EpisodeTracker({"DV-STALE": timedelta(minutes=60)})
    tr.update(at(0), [dv])
    tr.update(at(30), [])  # cleared before 60 min: suppressed
    tr.update(at(60), [dv])
    tr.update(at(120), [dv])  # held 60 min: raised
    first, second = tr.all_episodes
    assert first.raised_at is None and tr.suppressed["DV-STALE"] == 1
    assert second.raised_at == at(120)


# --- timeline: replay correctness ---------------------------------------------------------


def _scenario() -> list[ObsView]:
    """Hourly vitals; SpO2 dips at 3 h and 7 h; a late-recorded arterial low MAP pair
    (charted 9:10 and 9:40, both recorded 9:50) newer than the 9:00 cuff value."""
    out: list[ObsView] = []
    for h in range(10):
        out += [o for o in full_set(h * 60) if o.observation_type != OT.OXYGEN_SATURATION]
        out.append(obs(OT.OXYGEN_SATURATION, 89 if h in (3, 7) else 97, h * 60, method=MM.OTHER))
    out.append(
        obs(OT.MEAN_ARTERIAL_PRESSURE, 55, 9 * 60 + 10, recorded=9 * 60 + 50, method=MM.ARTERIAL)
    )
    out.append(
        obs(OT.MEAN_ARTERIAL_PRESSURE, 55, 9 * 60 + 40, recorded=9 * 60 + 50, method=MM.ARTERIAL)
    )
    return out


def _state(eps: list[Any], t: Any) -> list[tuple[Any, ...]]:
    """Episodes as visible at t: only what was raised by t; clearing only if by t."""
    out = []
    for e in eps:
        if e.raised_at is None or e.raised_at > t:
            continue
        cleared = e.cleared_at if e.cleared_at is not None and e.cleared_at <= t else None
        out.append((e.key, e.raised_at, cleared, e.at(t).evidence_state, e.at(t).observation_ids))
    return sorted(out, key=str)


def test_timeline_is_future_independent_and_deterministic() -> None:
    data = _scenario()
    full = build_timeline(data, T0, at(600)).episodes
    for minutes in (150, 200, 330, 500, 545, 560):
        t = at(minutes)
        visible_then = [o for o in data if o.available_at <= t]
        truncated = build_timeline(visible_then, T0, t).episodes
        assert _state(full, t) == _state(truncated, t), minutes
    again = build_timeline(list(reversed(data)), T0, at(600)).episodes
    assert _state(again, at(600)) == _state(full, at(600))


def test_cached_timeline_loads_only_when_the_result_can_differ() -> None:
    """A moving end (live view) reuses the timeline until data or a grid point is new."""
    data = _scenario()
    stay_id, version = uuid.uuid4(), (len(data), None, None)
    loads = 0

    def load() -> list[ObsView]:
        nonlocal loads
        loads += 1
        return data

    def get(minutes: float) -> tl.Timeline:
        end = at(minutes)
        available = sum(o.available_at <= end for o in data)
        return tl.cached_timeline(stay_id, version, available, load, T0, end)

    tl.clear_cache()
    try:
        first = get(541)
        assert get(541) is first and get(544) is first  # same data, same grid step
        assert loads == 1
        assert _state(first.episodes, at(544)) == _state(
            build_timeline(data, T0, at(544)).episodes, at(544)
        )
        assert get(556) is not first  # the 555 min grid point passed
        before = get(586)
        assert get(589) is before
        assert get(591) is not before  # the values recorded at 590 min became available
        assert loads == 4
    finally:
        tl.clear_cache()


def test_spo2_dips_raise_clear_and_recur_and_late_data_is_not_used_early() -> None:
    eps = [e for e in build_timeline(_scenario(), T0, at(600)).episodes if e.raised_at]
    spo2 = [e for e in eps if e.onset.rule_id == "CLIN-SPO2-LOW"]
    assert [e.opened_at for e in spo2] == [at(180), at(420)]
    assert spo2[0].cleared_at == at(240)
    map_low = [e for e in eps if e.onset.rule_id == "CLIN-MAP-LOW-SUSTAINED"]
    assert map_low and map_low[0].opened_at == at(590)  # when recorded, not when charted


def test_bounded_inputs_match_unbounded_evaluation() -> None:
    data = _scenario()
    bounded = build_timeline(data, T0, at(600)).episodes
    tracker = EpisodeTracker(MIN_DURATION)
    for t in tl.evaluation_instants(data, T0, at(600)):
        available = [o for o in data if o.available_at <= t]
        q = assess(available, t, T0)
        tracker.update(
            t,
            evaluate_clinical(CLINICAL_RULES, available, q, t)
            + evaluate_verification(VERIFICATION_RULES, q, t),
        )
    assert _state(bounded, at(600)) == _state(tracker.all_episodes, at(600))


def test_replay_alerts_at_t_only_show_raised_episodes_in_elapsed_time() -> None:
    data = _scenario()
    window = ReplayWindow(
        uuid.uuid4(), uuid.uuid4(), "X", "X-S1", "ICU", SD.MIMIC_IV_DEMO, T0, at(600)
    )
    timeline = build_timeline(data, T0, at(600))
    r = alerts_at(window, timeline, 200 * 60)
    assert [a.rule_id for a in r.active] == ["CLIN-SPO2-LOW"]
    assert all(a.raised_elapsed_seconds <= 200 * 60 for a in r.active)
    later = alerts_at(window, timeline, 250 * 60)
    assert later.recently_cleared[0].cleared_elapsed_seconds == 240 * 60
    dumped = json.dumps(r.model_dump(mode="json"))
    assert "2150-" not in dumped  # no calendar dates in replay output
    assert alerts_at(window, timeline, 200 * 60) == r


# --- persisted lifecycle (Virtual Hospital) -------------------------------------------------


def _vh_stay(session: Session) -> Any:
    p = make_patient(session, source_dataset=SD.VIRTUAL_HOSPITAL)
    stay = make_stay(
        session, p, admission_time=T0, source_dataset=SD.VIRTUAL_HOSPITAL, discharge_time=None
    )
    for h in range(10):
        for o in full_set(h * 60):
            value = 89.0 if o.observation_type == OT.OXYGEN_SATURATION and h in (3, 7) else o.value
            make_observation(
                session,
                stay,
                o.observation_type,
                value=value,
                charted_at=o.charted_at,
                recorded_at=o.charted_at,
                received_at=o.charted_at + timedelta(seconds=30),
                measurement_method=o.measurement_method,
                unit=o.unit,
                source_dataset=SD.VIRTUAL_HOSPITAL,
            )
    return stay


def _alerts(session: Session, stay: Any, rule: str) -> list[Alert]:
    return list(
        session.scalars(
            select(Alert)
            .where(Alert.icu_stay_id == stay.id, Alert.rule_id == rule)
            .order_by(Alert.triggered_at)
        )
    )


def test_live_sync_creates_clears_recurs_idempotently(db_session: Session) -> None:
    stay = _vh_stay(db_session)
    s1 = sync_live_alerts(db_session, now=at(300))
    (first,) = _alerts(db_session, stay, "CLIN-SPO2-LOW")
    assert first.status == AlertStatus.NEW and first.condition_cleared_at is not None
    assert (
        first.source_dataset == SD.VIRTUAL_HOSPITAL
        and first.category == AlertCategory.CLINICAL_OBSERVATION
    )
    assert [e.event_type for e in first.events] == [
        AlertEventType.CREATED,
        AlertEventType.CONDITION_CLEARED,
    ]
    again = sync_live_alerts(db_session, now=at(300))
    assert again.created == 0 and s1.created > 0
    sync_live_alerts(db_session, now=at(600))
    first_again, second = _alerts(db_session, stay, "CLIN-SPO2-LOW")
    assert first_again.id == first.id
    created = next(e for e in second.events if e.event_type == AlertEventType.CREATED)
    assert created.event_metadata["recurrence_of"] == str(first.id)
    evidence = second.evidence["latest"]["observations"][0]
    assert {"charted_at", "available_at", "received_at", "measurement_method"} <= set(evidence)


def test_lifecycle_transitions(db_session: Session) -> None:
    stay = _vh_stay(db_session)
    sync_live_alerts(db_session, now=at(430))
    first, active = _alerts(db_session, stay, "CLIN-SPO2-LOW")
    acknowledge(db_session, first.id, note="checked", now=at(431))
    assert first.status == AlertStatus.ACKNOWLEDGED and first.resolved_at is None
    with pytest.raises(ConflictError):
        acknowledge(db_session, first.id)
    resolved = resolve(db_session, first.id, now=at(432))  # its condition cleared at 4 h
    assert resolved.status == AlertStatus.RESOLVED
    with pytest.raises(ConflictError):
        resolve(db_session, first.id)
    acknowledge(db_session, active.id, now=at(431))
    with pytest.raises(ConflictError, match="still met"):
        resolve(db_session, active.id)  # condition still met at 7 h 10
    # Acknowledged + cleared later: still not resolved automatically.
    sync_live_alerts(db_session, now=at(600))
    db_session.refresh(active)
    assert active.condition_cleared_at is not None and active.status == AlertStatus.ACKNOWLEDGED
    kinds = [e.event_type for e in active.events]
    assert kinds.count(AlertEventType.CONDITION_CLEARED) == 1


def test_source_isolation(db_session: Session, settings: Settings) -> None:
    with pytest.raises(ValueError):
        sync_live_alerts(db_session, now=at(300), source=SD.MIMIC_IV_DEMO)
    mimic = make_stay(
        db_session,
        make_patient(db_session, source_dataset=SD.MIMIC_IV_DEMO),
        admission_time=T0,
        source_dataset=SD.MIMIC_IV_DEMO,
        discharge_time=None,
    )
    make_observation(
        db_session,
        mimic,
        OT.OXYGEN_SATURATION,
        value=80,
        charted_at=at(10),
        source_dataset=SD.MIMIC_IV_DEMO,
    )
    before = build_overview(db_session, settings, now=at(700)).metrics.alerts_requiring_review
    _vh_stay(db_session)
    sync_live_alerts(db_session, now=at(600))
    assert (
        db_session.scalar(
            select(func.count()).select_from(Alert).where(Alert.icu_stay_id == mimic.id)
        )
        == 0
    )
    after = build_overview(db_session, settings, now=at(700))
    assert after.metrics.alerts_requiring_review == before
    vh_alerts = (
        db_session.scalar(
            select(func.count())
            .select_from(Alert)
            .where(Alert.source_dataset == SD.VIRTUAL_HOSPITAL)
        )
        or 0
    )
    assert vh_alerts > 0


# --- API ------------------------------------------------------------------------------------


def test_alert_api_filters_detail_and_transitions(
    db_session: Session, db_client: TestClient
) -> None:
    stay = _vh_stay(db_session)
    sync_live_alerts(db_session, now=at(430))
    page = db_client.get(
        "/api/v1/alerts",
        params={"category": "CLINICAL_OBSERVATION", "source_dataset": "VIRTUAL_HOSPITAL"},
    ).json()
    assert page["total"] >= 2 and all(a["simulated"] for a in page["items"])
    dv = db_client.get(
        "/api/v1/alerts", params={"category": "DATA_VERIFICATION", "icu_stay_id": str(stay.id)}
    ).json()
    assert all(a["category"] == "DATA_VERIFICATION" for a in dv["items"])
    first, active = _alerts(db_session, stay, "CLIN-SPO2-LOW")
    detail = db_client.get(f"/api/v1/alerts/{first.id}").json()
    assert detail["rule"]["rule_id"] == "CLIN-SPO2-LOW" and "NEWS" in detail["rule"]["source"]
    assert detail["allowed_actions"] == ["acknowledge", "resolve"]
    assert db_client.get(f"/api/v1/alerts/{active.id}").json()["allowed_actions"] == ["acknowledge"]
    assert db_client.post(f"/api/v1/alerts/{active.id}/resolve").status_code == 409
    r = db_client.post(f"/api/v1/alerts/{first.id}/acknowledge", json={"note": "seen"})
    assert r.status_code == 200 and r.json()["status"] == "ACKNOWLEDGED"
    assert r.json()["events"][-1]["metadata"]["note"] == "seen"
    assert db_client.post(f"/api/v1/alerts/{first.id}/acknowledge").status_code == 409
    assert db_client.post(f"/api/v1/alerts/{first.id}/resolve").json()["status"] == "RESOLVED"
    assert db_client.post(f"/api/v1/alerts/{uuid.uuid4()}/acknowledge").status_code == 404
    text = json.dumps(page) + json.dumps(detail)
    assert "source_row_identifier" not in text and "vh-local/" not in text


def test_lifecycle_writes_refused_without_authentication_in_production(
    db_session: Session, settings: Settings
) -> None:
    prod = settings.model_copy(
        update={"environment": "production", "debug": False, "cors_origins": ["https://x.test"]}
    )
    app = create_app(prod)

    def _db() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: prod
    with TestClient(app) as client:
        assert client.post(f"/api/v1/alerts/{uuid.uuid4()}/acknowledge").status_code == 403
        assert client.post(f"/api/v1/alerts/{uuid.uuid4()}/resolve").status_code == 403
        assert client.get("/api/v1/alerts").status_code == 200  # reads stay available


def test_rules_endpoint_and_replay_alerts_endpoint(
    db_session: Session, db_client: TestClient
) -> None:
    rules = db_client.get("/api/v1/alerts/rules").json()
    assert rules["experimental"] is True and len(rules["rules"]) == len(CLINICAL_RULES) + len(
        VERIFICATION_RULES
    )
    assert all(r["source"] and r["limitations"] is not None for r in rules["rules"])
    stay = make_stay(
        db_session,
        make_patient(db_session, source_dataset=SD.MIMIC_IV_DEMO),
        admission_time=T0,
        source_dataset=SD.MIMIC_IV_DEMO,
        discharge_time=at(600),
    )
    for o in _scenario():
        make_observation(
            db_session,
            stay,
            o.observation_type,
            value=o.value,
            charted_at=o.charted_at,
            recorded_at=o.recorded_at,
            measurement_method=o.measurement_method,
            unit=o.unit,
            source_dataset=SD.MIMIC_IV_DEMO,
        )
    tl.clear_cache()
    a = db_client.get(f"/api/v1/replay/stays/{stay.id}/alerts", params={"t": 200 * 60}).json()
    b = db_client.get(f"/api/v1/replay/stays/{stay.id}/alerts", params={"t": 200 * 60}).json()
    assert a == b
    clinical = [x["rule_id"] for x in a["active"] if x["category"] == "CLINICAL_OBSERVATION"]
    assert clinical == ["CLIN-SPO2-LOW"]
    snap = db_client.get(f"/api/v1/replay/stays/{stay.id}/snapshot", params={"t": 200 * 60}).json()
    assert snap["alerts"] == a
    # Replay never persists alerts.
    assert (
        db_session.scalar(
            select(func.count()).select_from(Alert).where(Alert.icu_stay_id == stay.id)
        )
        == 0
    )


def test_existing_seed_remains_compatible(db_session: Session, settings: Settings) -> None:
    seed_demo_data(db_session)
    seeded = db_session.scalars(select(Alert)).all()
    assert seeded and all(
        a.source_dataset == SD.SYNTHETIC_DEMO and a.rule_id is None for a in seeded
    )
    assert {a.category for a in seeded} == {
        AlertCategory.CLINICAL_OBSERVATION,
        AlertCategory.DATA_VERIFICATION,
        None,
    }
    legacy = next(a for a in seeded if a.status == AlertStatus.NEW)
    assert legacy.id is not None
    resolve(db_session, legacy.id)  # legacy alerts have no rule condition gating resolution
    assert (db_session.scalar(select(func.count()).select_from(AlertEvent)) or 0) > 0
