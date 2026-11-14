"""Analytics & evaluation (Phase 13): aggregation, denominators, source separation,
replay-time correctness, lifecycle handling, validation, privacy and evaluation boundaries.

All data is synthetic test data created inside the per-test transaction.
"""

import json
import re
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alert_engine import timeline as tl
from app.alert_engine.lifecycle import acknowledge, resolve, sync_live_alerts
from app.alert_engine.timeline import build_timeline
from app.analytics import service, study
from app.analytics.scope import AnalyticsSource as S
from app.analytics.scope import AnalyticsWindow as W
from app.data_quality.config import DEFAULT_PROFILE
from app.data_quality.engine import assess
from app.data_quality.loader import load_for_stay
from app.data_quality.types import ObsView, QualityLevel
from app.models import Alert, IcuStay, Observation
from app.models.enums import MeasurementMethod as MM
from app.models.enums import ObservationType as OT
from app.models.enums import SourceDataset as SD
from tests.factories import make_observation, make_patient, make_stay
from tests.test_alert_engine import _scenario, _vh_stay
from tests.test_data_quality import ADM as T0
from tests.test_data_quality import at, full_set, obs

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@pytest.fixture(autouse=True)
def _fresh_caches() -> Iterator[None]:
    study.clear_cache()
    tl.clear_cache()
    yield
    study.clear_cache()


def insert(db: Session, stay: IcuStay, views: list[ObsView], dataset: SD) -> None:
    for o in views:
        make_observation(
            db,
            stay,
            o.observation_type,
            value=o.value,
            charted_at=o.charted_at,
            recorded_at=o.recorded_at,
            received_at=o.received_at,
            measurement_method=o.measurement_method,
            unit=o.unit,
            normalized_value=o.normalized_value,
            normalized_unit=o.normalized_unit,
            source_dataset=dataset,
            source_table="icu/chartevents" if dataset == SD.MIMIC_IV_DEMO else None,
            source_item_identifier="220045" if dataset == SD.MIMIC_IV_DEMO else None,
            source_row_identifier=f"ROW-{o.id.hex[:12]}",
            source="mimic-iv-demo-2.2:chartevents"
            if dataset == SD.MIMIC_IV_DEMO
            else "fhir:virtual-hospital",
        )


@pytest.fixture
def mimic(db_session: Session) -> dict[str, Any]:
    """Patient A: a 10 h stay (scenario with SpO2 dips at 3 h and 7 h and a MAP pair charted
    9:10/9:40 but recorded 9:50) plus a 3 h stay; patient B: nothing else. One extra
    observation is charted at 1:40 but recorded at 8:20 (late), one only after discharge."""
    a = make_patient(
        db_session, source_dataset=SD.MIMIC_IV_DEMO, source_patient_identifier="SUBJ-99000001"
    )
    long_stay = make_stay(
        db_session,
        a,
        admission_time=T0,
        discharge_time=at(600),
        source_dataset=SD.MIMIC_IV_DEMO,
        source_stay_identifier="STAY-99000002",
    )
    insert(db_session, long_stay, _scenario(), SD.MIMIC_IV_DEMO)
    late = obs(OT.HEART_RATE, 300.0, 100, recorded=500, method=MM.UNKNOWN)  # implausible, late
    after = obs(OT.HEART_RATE, 81.0, 590, recorded=650)  # available after discharge
    insert(db_session, long_stay, [late, after], SD.MIMIC_IV_DEMO)
    short_admission = T0 + timedelta(days=3)
    short_stay = make_stay(
        db_session,
        a,
        admission_time=short_admission,
        discharge_time=short_admission + timedelta(minutes=180),
        source_dataset=SD.MIMIC_IV_DEMO,
    )
    short_views = [
        o
        for h in range(3)
        for o in full_set(h * 60 + 3 * 24 * 60)  # minutes relative to T0
    ]
    insert(db_session, short_stay, short_views, SD.MIMIC_IV_DEMO)
    return {"long": long_stay, "short": short_stay, "late": late, "after": after}


@pytest.fixture
def vh(db_session: Session) -> Any:
    stay = _vh_stay(db_session)  # 10 h of hourly vitals, SpO2 dips at 3 h and 7 h
    sync_live_alerts(db_session, now=at(430))
    return stay


def mimic_count(db: Session, *where: Any) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Observation)
            .join(IcuStay, IcuStay.id == Observation.icu_stay_id)
            .where(
                IcuStay.source_dataset == SD.MIMIC_IV_DEMO,
                Observation.source_dataset == SD.MIMIC_IV_DEMO,
                *where,
            )
        )
        or 0
    )


NOW = datetime(2030, 6, 1, tzinfo=UTC)  # irrelevant for replay


# --- 1. Observation aggregation -----------------------------------------------------------


def test_observation_aggregation_matches_direct_counts(db_session: Session, mimic: Any) -> None:
    ov = service.overview(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    avail = Observation.available_at_expression()
    expected = mimic_count(db_session, avail <= IcuStay.discharge_time)
    assert ov.observations == expected
    assert ov.excluded_available_after_cutoff == 1  # recorded after discharge
    assert ov.stays == 2 and ov.patients == 1 and ov.stays_with_observations == 2
    by_type = {i.key: i.count for i in ov.by_type.items}
    for t in OT:
        assert by_type[t.value] == mimic_count(
            db_session, avail <= IcuStay.discharge_time, Observation.observation_type == t
        )
    assert ov.by_type.total == ov.observations == ov.by_method.total == ov.by_source_feed.total
    assert sum(b.by_availability for b in ov.volume) == ov.observations
    assert sum(b.by_charted_time for b in ov.volume) + ov.charted_before_origin == ov.observations
    assert [i.label for i in ov.by_source_feed.items] == ["MIMIC-IV Demo 2.2 · chartevents"]


# --- 2. Quality status distribution -------------------------------------------------------


def test_quality_checkpoints_equal_the_replay_engine_result(
    db_session: Session, mimic: Any
) -> None:
    """Each checkpoint is exactly what the data-quality engine returns for the replay view at
    that hour (loader + assess), so the distribution is the engine's own output."""
    q = service.quality(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    expected: Counter[QualityLevel] = Counter()
    for stay, hours in ((mimic["long"], 10), (mimic["short"], 3)):
        studied = next(
            s for s in study.replay_studies(db_session, SD.MIMIC_IV_DEMO) if s.stay_id == stay.id
        )
        assert [c.at for c in studied.checkpoints] == [
            stay.admission_time + timedelta(hours=h) for h in range(1, hours + 1)
        ]
        for c in studied.checkpoints:
            ref = assess(
                load_for_stay(db_session, stay.id, c.at, DEFAULT_PROFILE), c.at, stay.admission_time
            )
            assert c.overall == ref.overall_status
            assert dict(c.dimensions) == {d.dimension: d.status for d in ref.dimensions}
            assert {(f.rule_id, f.severity) for f in c.flags} == {
                (f.rule_id, f.severity) for d in ref.dimensions for f in d.findings
            }
            expected[ref.overall_status] += 1
    assert q.checkpoints == 13
    assert {s.status: s.count for s in q.overall if s.count} == dict(expected)
    assert sum(s.count for s in q.overall) == q.checkpoints
    for d in q.dimensions:
        assert sum(s.count for s in d.statuses) == q.checkpoints
        assert d.checkpoints_flagged <= q.checkpoints
    # Screening covers exactly the overview's observations; the late HR 300 is flagged.
    ov = service.overview(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    assert q.screening.screened == ov.observations
    assert {i.key: i.count for i in q.screening.by_rule} == {"PLAUS-REVIEW-HIGH": 1}
    # Reliability index is never aggregated; missing data is described as such.
    assert "reliability_index" not in q.model_dump_json()
    assert any("not described as a faulty" in n for n in q.notes)


def test_timing_keeps_age_availability_and_recording_delay_apart(
    db_session: Session, mimic: Any
) -> None:
    q = service.quality(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    t = q.timing
    assert t.receipt_delay is None  # MIMIC has no receipt time
    assert t.recording_delay.max_minutes == 400.0  # charted 1:40, recorded 8:20
    assert t.availability_delay.observations == q.screening.screened
    hr_age = next(a for a in q.measurement_age if a.observation_type == OT.HEART_RATE)
    assert hr_age.checkpoints_with_value == 13 and hr_age.median_minutes is not None


# --- 3. Alert category and priority counts ------------------------------------------------


def _raised_by(db: Session, stay: IcuStay, cutoff: datetime) -> list[Any]:
    views = [
        ObsView.from_model(o)
        for o in db.scalars(select(Observation).where(Observation.icu_stay_id == stay.id))
    ]
    assert stay.discharge_time is not None
    return [
        e
        for e in build_timeline(views, stay.admission_time, stay.discharge_time).episodes
        if e.raised_at is not None and e.raised_at <= cutoff
    ]


def test_alert_counts_by_category_priority_and_rule(db_session: Session, mimic: Any) -> None:
    al = service.alerts(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    eps = [
        e
        for s in (mimic["long"], mimic["short"])
        for e in _raised_by(db_session, s, s.discharge_time)
    ]
    assert al.total == len(eps) > 0
    assert {i.key: i.count for i in al.by_category.items if i.count} == dict(
        Counter(e.onset.category.value for e in eps)
    )
    assert {i.key: i.count for i in al.by_priority.items if i.count} == dict(
        Counter(e.at(e.raised_at).priority.value for e in eps)
    )
    assert {r.rule_id: r.count for r in al.by_rule} == dict(Counter(e.onset.rule_id for e in eps))
    assert sum(i.count for i in al.by_category_priority) == al.total
    assert al.by_evidence_state.total == al.condition_state.total == al.total
    assert sum(b.clinical + b.verification for b in al.trend) == al.total
    spo2 = [e for e in eps if e.onset.rule_id == "CLIN-SPO2-LOW"]
    assert len(spo2) == 2 and al.recurrences >= 1 and al.stays_with_recurrence >= 1
    assert al.basis == "RECONSTRUCTED_REPLAY" and al.ruleset_version == "experimental-0.1"
    assert any("EXPERIMENTAL" in n for n in al.notes)


# --- 4. Denominators ----------------------------------------------------------------------


def test_stay_day_denominators(db_session: Session, mimic: Any) -> None:
    full = service.alerts(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    assert full.scope.exposure_stay_days == round((600 + 180) / 1440, 2)
    assert full.per_stay_day == round(full.total / ((600 + 180) / 1440), 2)
    six = service.alerts(db_session, S.MIMIC_IV_DEMO, W.H6, NOW)
    assert six.scope.exposure_stay_days == round((360 + 180) / 1440, 2)  # min(6 h, duration)
    assert six.scope.horizon_hours == 6 and six.scope.stays_included == 2
    hours = sum(b.exposure_stay_hours for b in six.trend)
    assert hours == pytest.approx((360 + 180) / 60)
    ov = service.overview(db_session, S.MIMIC_IV_DEMO, W.H6, NOW)
    assert sum(b.exposure_stay_hours for b in ov.volume) == pytest.approx(hours)


# --- 5. Source separation -----------------------------------------------------------------


def test_sources_are_never_mixed(db_session: Session, mimic: Any, vh: Any) -> None:
    # A synthetic stay and a mis-labelled observation inside a MIMIC stay must not count.
    syn = make_stay(db_session, make_patient(db_session), discharge_time=at(600))
    insert(db_session, syn, full_set(30), SD.SYNTHETIC_DEMO)
    insert(db_session, mimic["long"], [obs(OT.HEART_RATE, 70, 30)], SD.VIRTUAL_HOSPITAL)

    m = service.overview(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    avail = Observation.available_at_expression()
    assert m.observations == mimic_count(db_session, avail <= IcuStay.discharge_time)
    assert m.stays == 2 and not m.scope.simulated

    v = service.overview(db_session, S.VIRTUAL_HOSPITAL, W.H24, at(430))
    assert v.stays == 1 and v.scope.simulated
    vh_total = db_session.scalar(
        select(func.count())
        .select_from(Observation)
        .where(Observation.icu_stay_id == vh.id, avail <= at(430))
    )
    assert v.observations == vh_total
    ma = service.alerts(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    va = service.alerts(db_session, S.VIRTUAL_HOSPITAL, W.H24, at(430))
    persisted = db_session.scalar(
        select(func.count()).select_from(Alert).where(Alert.icu_stay_id == vh.id)
    )
    assert va.total == persisted and va.basis == "PERSISTED_LIVE"
    assert ma.total == sum(
        len(_raised_by(db_session, s, s.discharge_time)) for s in (mimic["long"], mimic["short"])
    )
    inv = service.inventory(db_session, NOW)
    by = {i.source: i for i in inv.sources}
    assert by[SD.MIMIC_IV_DEMO].analysed and by[SD.VIRTUAL_HOSPITAL].analysed
    assert not by[SD.SYNTHETIC_DEMO].analysed and by[SD.SYNTHETIC_DEMO].windows == []
    assert by[SD.VIRTUAL_HOSPITAL].simulated and not by[SD.MIMIC_IV_DEMO].simulated
    assert "total" not in inv.model_dump()  # never summed across sources


# --- 6. Replay-time correctness -----------------------------------------------------------


def test_replay_horizon_never_uses_later_data(db_session: Session, mimic: Any) -> None:
    six = W.H6
    ov = service.overview(db_session, S.MIMIC_IV_DEMO, six, NOW)
    long_cut, short_cut = at(360), mimic["short"].discharge_time
    avail = Observation.available_at_expression()
    expected = mimic_count(
        db_session, Observation.icu_stay_id == mimic["long"].id, avail <= long_cut
    ) + mimic_count(db_session, Observation.icu_stay_id == mimic["short"].id, avail <= short_cut)
    assert ov.observations == expected
    q = service.quality(db_session, S.MIMIC_IV_DEMO, six, NOW)
    assert q.checkpoints == 6 + 3
    # The late HR 300 (charted 1:40, recorded 8:20) is invisible at 6 h, visible at 10 h.
    assert q.screening.flagged == 0
    assert service.quality(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW).screening.flagged == 1
    # Alerts: only raised by the cutoff; state as of the cutoff; the late MAP pair
    # (recorded 9:50) is not visible in the 6 h horizon.
    al = service.alerts(db_session, S.MIMIC_IV_DEMO, six, NOW)
    expected_eps = _raised_by(db_session, mimic["long"], long_cut) + _raised_by(
        db_session, mimic["short"], short_cut
    )
    assert al.total == len(expected_eps)
    rules = {r.rule_id: r.count for r in al.by_rule}
    assert rules.get("CLIN-SPO2-LOW") == 1 and "CLIN-MAP-LOW-SUSTAINED" not in rules
    full_rules = {
        r.rule_id for r in service.alerts(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW).by_rule
    }
    assert "CLIN-MAP-LOW-SUSTAINED" in full_rules
    # Result for a horizon is identical whether or not later data exists in the database.
    before = service.alerts(db_session, S.MIMIC_IV_DEMO, six, NOW).model_dump(exclude={"scope"})
    insert(
        db_session,
        mimic["long"],
        [obs(OT.OXYGEN_SATURATION, 80, 400, method=MM.OTHER)],
        SD.MIMIC_IV_DEMO,
    )
    after = service.alerts(db_session, S.MIMIC_IV_DEMO, six, NOW).model_dump(exclude={"scope"})
    assert before == after


def test_replay_cache_follows_the_data_version(db_session: Session, mimic: Any) -> None:
    first = service.quality(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW).screening.screened
    assert study.is_cached(db_session, SD.MIMIC_IV_DEMO)
    insert(db_session, mimic["short"], [obs(OT.HEART_RATE, 75, 3 * 24 * 60 + 90)], SD.MIMIC_IV_DEMO)
    assert not study.is_cached(db_session, SD.MIMIC_IV_DEMO)
    q = service.quality(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    assert q.screening.screened == first + 1


# --- 7. Lifecycle events ------------------------------------------------------------------


def test_lifecycle_unavailable_for_replay_and_measured_for_live(
    db_session: Session, mimic: Any, vh: Any
) -> None:
    replay = service.alerts(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW).lifecycle
    assert not replay.available and replay.acknowledged is None
    assert replay.time_to_acknowledge is None and replay.time_to_resolve is None
    assert "no acknowledgement" in replay.explanation.lower()

    live = service.alerts(db_session, S.VIRTUAL_HOSPITAL, W.H24, at(430)).lifecycle
    assert live.available and live.acknowledged == 0 and live.resolved == 0
    assert live.time_to_acknowledge is not None and live.time_to_acknowledge.median_minutes is None
    assert "not clinical response times" in live.explanation

    alerts = list(
        db_session.scalars(
            select(Alert).where(Alert.icu_stay_id == vh.id).order_by(Alert.triggered_at)
        )
    )
    cleared = next(a for a in alerts if a.condition_cleared_at is not None)
    target = next(a for a in alerts if a.id != cleared.id)
    acknowledge(db_session, target.id, now=target.triggered_at + timedelta(minutes=12))
    assert cleared.condition_cleared_at is not None
    resolve(db_session, cleared.id, now=cleared.condition_cleared_at + timedelta(minutes=5))
    # Actions are counted once they happened by the window end.
    live = service.alerts(db_session, S.VIRTUAL_HOSPITAL, W.H24, at(500)).lifecycle
    assert live.acknowledged == 1 and live.resolved == 1
    assert live.time_to_acknowledge is not None and live.time_to_acknowledge.median_minutes == 12.0
    statuses = {i.key: i.count for i in live.statuses}
    assert statuses["ACKNOWLEDGED"] == 1 and statuses["RESOLVED"] == 1


# --- 8. Empty datasets and zero denominators ----------------------------------------------


def test_empty_sources_return_explicit_nulls_not_fabricated_zeros(db_session: Session) -> None:
    for source, window, now in ((S.MIMIC_IV_DEMO, W.FULL, NOW), (S.VIRTUAL_HOSPITAL, W.H24, NOW)):
        ov = service.overview(db_session, source, window, now)
        assert ov.observations == 0 and ov.observations_per_stay_day is None
        assert all(i.share is None for i in ov.by_type.items)
        q = service.quality(db_session, source, window, now)
        assert q.checkpoints == 0 and all(s.share is None for s in q.overall)
        assert all(a.median_minutes is None for a in q.measurement_age)
        assert q.timing.availability_delay.median_minutes is None
        al = service.alerts(db_session, source, window, now)
        assert al.total == 0 and al.per_stay_day is None and al.scope.exposure_stay_days == 0
        ev = service.evaluation(db_session, source, window, now)
        assert ev.statements[0].text.endswith(
            "so no data-quality or alert behaviour can be described."
        )


# --- 9. Validation ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query",
    [
        "",  # source required
        "source=SYNTHETIC_DEMO",  # never analysed
        "source=ALL",
        "source=MIMIC_IV_DEMO&window=30d",
        "source=MIMIC_IV_DEMO&window=1h",  # not offered for replay
        "source=VIRTUAL_HOSPITAL&window=full",  # unbounded live window
        "source=VIRTUAL_HOSPITAL&window=-1h",
    ],
)
def test_invalid_parameters_are_rejected(db_client: TestClient, query: str) -> None:
    for path in ("overview", "data-quality", "alerts", "evaluation"):
        r = db_client.get(f"/api/v1/analytics/{path}?{query}")
        assert r.status_code == 422, (path, query, r.text)
        assert r.json()["error"]["code"] == "validation_error"


# --- 10. No identifiers -------------------------------------------------------------------


def test_responses_contain_no_identifiers(
    db_client: TestClient, db_session: Session, mimic: Any
) -> None:
    now = datetime.now(UTC)
    p = make_patient(
        db_session, source_dataset=SD.VIRTUAL_HOSPITAL, source_patient_identifier="fhir-Patient-77"
    )
    live = make_stay(
        db_session,
        p,
        admission_time=now - timedelta(hours=3),
        source_dataset=SD.VIRTUAL_HOSPITAL,
        source_stay_identifier="fhir-Encounter-88",
    )
    for h in range(3):
        for o in full_set(0):
            make_observation(
                db_session,
                live,
                o.observation_type,
                value=o.value,
                unit=o.unit,
                charted_at=now - timedelta(hours=3 - h),
                received_at=now - timedelta(hours=3 - h),
                measurement_method=o.measurement_method,
                source_dataset=SD.VIRTUAL_HOSPITAL,
                source_row_identifier=f"fhir-Observation-{h}-{o.observation_type.value}",
            )
    sync_live_alerts(db_session, now=now)
    forbidden = [
        "SUBJ-99000001",
        "STAY-99000002",
        "ROW-",
        "fhir-Patient",
        "fhir-Encounter",
        "fhir-Observation",
        "220045",
        mimic["long"].admission_identifier,
        live.admission_identifier,
    ]
    bodies = [db_client.get("/api/v1/analytics/sources").text]
    for source in ("MIMIC_IV_DEMO", "VIRTUAL_HOSPITAL"):
        for path in ("overview", "data-quality", "alerts", "evaluation"):
            r = db_client.get(f"/api/v1/analytics/{path}?source={source}")
            assert r.status_code == 200, r.text
            bodies.append(r.text)
    for body in bodies:
        assert not UUID_RE.search(body)  # no patient, stay, observation or alert ids
        for f in forbidden:
            assert f not in body, f


# --- 11. No fabricated performance metrics ------------------------------------------------


PERFORMANCE = re.compile(
    r"auroc|auprc|auc|sensitivity|specificity|precision|recall|f1|calibration|accuracy|"
    r"false_positive|false_negative|ppv|npv",
    re.IGNORECASE,
)


def _keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _keys(v)


def test_no_performance_metric_is_reported(db_session: Session, mimic: Any) -> None:
    ev = service.evaluation(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    data = json.loads(ev.model_dump_json())
    for section in (
        data,
        json.loads(service.alerts(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW).model_dump_json()),
        json.loads(service.quality(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW).model_dump_json()),
    ):
        assert not [k for k in _keys(section) if PERFORMANCE.search(k)]
    names = " ".join(m["metric"] for m in data["not_measured"]).lower()
    for metric in (
        "auroc",
        "sensitivity",
        "specificity",
        "precision",
        "calibration",
        "false-positive",
        "outcome",
    ):
        assert metric in names
    assert all(set(m) == {"metric", "reason"} for m in data["not_measured"])  # no values
    assert data["risk_model"]["available"] is False
    assert data["risk_model"]["feasibility"]["gate_passed"] is False
    for st in data["statements"]:
        assert st["basis"], st["id"]
        text = st["text"].lower()
        assert not re.search(
            r"\b(accurate|accurately|detects deterioration|validated)\b",
            text.replace("not validated", ""),
        ), text
    assert any(
        s["id"] == "no-model" and "23" in s["text"] and "240" in s["text"]
        for s in data["statements"]
    )


# --- 12. API values are internally consistent (what the UI renders) -----------------------


def test_api_endpoints_agree_with_each_other(db_client: TestClient, mimic: Any) -> None:
    def get(path: str) -> Any:
        return db_client.get(f"/api/v1/analytics/{path}?source=MIMIC_IV_DEMO&window=24h").json()

    ov, q, al, ev = get("overview"), get("data-quality"), get("alerts"), get("evaluation")
    for body in (ov, q, al, ev):
        assert body["scope"]["source"] == "MIMIC_IV_DEMO" and body["scope"]["window"] == "24h"
        assert body["scope"]["stays_included"] == 2
        assert body["scope"]["exposure_stay_days"] == ov["scope"]["exposure_stay_days"]
    assert q["screening"]["screened"] == ov["observations"]
    assert (
        al["total"]
        == al["by_category"]["total"]
        == sum(i["count"] for i in al["by_priority"]["items"])
    )
    by_id = {s["id"]: s["text"] for s in ev["statements"]}
    assert f"{ov['observations']:,} observations" in by_id["data-volume"]
    assert f"raised {al['total']:,} alerts" in by_id["alert-volume"]
    src = db_client.get("/api/v1/analytics/sources").json()
    mimic_item = next(s for s in src["sources"] if s["source"] == "MIMIC_IV_DEMO")
    assert mimic_item["precomputed"] is True and mimic_item["default_window"] == "full"
    assert mimic_item["patients"] == ov["patients"] and mimic_item["stays"] == ov["stays"]
    assert ev["scope"]["simulated"] is False


def test_live_window_counts_only_inside_the_window(db_session: Session, vh: Any) -> None:
    now = at(430)
    one = service.alerts(db_session, S.VIRTUAL_HOSPITAL, W.H1, now)
    triggered = list(
        db_session.scalars(select(Alert.triggered_at).where(Alert.icu_stay_id == vh.id))
    )
    assert one.total == sum(now - timedelta(hours=1) < t <= now for t in triggered)
    assert one.scope.exposure_stay_days == round(1 / 24, 2)
    ov = service.overview(db_session, S.VIRTUAL_HOSPITAL, W.H1, now)
    avail = Observation.available_at_expression()
    assert ov.observations == db_session.scalar(
        select(func.count())
        .select_from(Observation)
        .where(Observation.icu_stay_id == vh.id, avail > now - timedelta(hours=1), avail <= now)
    )
    q = service.quality(db_session, S.VIRTUAL_HOSPITAL, W.H24, now)
    assert q.checkpoints == 7  # whole hours since admission up to 7:10
    assert q.timing.receipt_delay is not None and q.timing.receipt_delay.median_minutes == 0.5


# --- Task 14: one consistent page snapshot ---------------------------------------------------


def _live_stay_now(db: Session) -> IcuStay:
    """A Virtual Hospital stay admitted 5 h before the real clock, still open."""
    now = datetime.now(UTC)
    p = make_patient(db, source_dataset=SD.VIRTUAL_HOSPITAL)
    stay = make_stay(
        db, p, admission_time=now - timedelta(hours=5), source_dataset=SD.VIRTUAL_HOSPITAL
    )
    for h in range(5):
        t = now - timedelta(hours=5 - h)
        for o in full_set(0):
            value = 0.0 if o.observation_type == OT.HEART_RATE and h == 3 else o.value
            make_observation(
                db,
                stay,
                o.observation_type,
                value=value,
                unit=o.unit,
                charted_at=t,
                recorded_at=t,
                received_at=t + timedelta(seconds=20),
                measurement_method=o.measurement_method,
                source_dataset=SD.VIRTUAL_HOSPITAL,
            )
    sync_live_alerts(db, now=now)
    return stay


def test_one_as_of_makes_a_live_snapshot_internally_consistent(
    db_client: TestClient, db_session: Session
) -> None:
    _live_stay_now(db_session)
    as_of = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    bodies = {}
    for path in ("overview", "data-quality", "alerts", "evaluation"):
        r = db_client.get(
            f"/api/v1/analytics/{path}",
            params={"source": "VIRTUAL_HOSPITAL", "window": "6h", "as_of": as_of},
        )
        assert r.status_code == 200, r.text
        bodies[path] = r.json()
    scopes = [b["scope"] for b in bodies.values()]
    # Same boundary, same denominator, everywhere (no drift between requests).
    for key in ("as_of", "window_end", "window_start", "exposure_stay_days", "stays_included"):
        assert len({json.dumps(s[key]) for s in scopes}) == 1, key
    assert datetime.fromisoformat(scopes[0]["as_of"]) == datetime.fromisoformat(as_of)
    al, ov = bodies["alerts"], bodies["overview"]
    assert al["total"] > 0 and al["per_stay_day"] is not None
    stmt = {s["id"]: s["text"] for s in bodies["evaluation"]["statements"]}
    assert f"({al['per_stay_day']} per stay-day)" in stmt["alert-volume"]
    assert f"{ov['observations']:,} observations" in stmt["data-volume"]
    assert bodies["data-quality"]["screening"]["screened"] == ov["observations"]
    # Repeating the snapshot later gives identical figures.
    again = db_client.get(
        "/api/v1/analytics/alerts",
        params={"source": "VIRTUAL_HOSPITAL", "window": "6h", "as_of": as_of},
    ).json()
    assert again["per_stay_day"] == al["per_stay_day"] and again["total"] == al["total"]


@pytest.mark.parametrize(
    "as_of",
    [
        "2020-01-01T00:00:00Z",  # older than one hour
        (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),  # future
        "2026-01-01T12:00:00",  # no timezone
        "yesterday",
    ],
)
def test_as_of_is_bounded(db_client: TestClient, as_of: str) -> None:
    r = db_client.get(
        "/api/v1/analytics/overview", params={"source": "VIRTUAL_HOSPITAL", "as_of": as_of}
    )
    assert r.status_code == 422


def test_replay_analysis_is_computed_once_and_reports_when(
    db_session: Session, mimic: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []
    real = study.study_stays

    def counting(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(study, "study_stays", counting)
    q = service.quality(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    service.alerts(db_session, S.MIMIC_IV_DEMO, W.H24, NOW)
    ev = service.evaluation(db_session, S.MIMIC_IV_DEMO, W.H6, NOW)
    assert len(calls) == 1  # one computation for every window and endpoint
    computed = q.scope.replay_analysis_computed_at
    assert computed is not None and ev.scope.replay_analysis_computed_at == computed
    # New data invalidates it: recomputed, with a new timestamp.
    insert(db_session, mimic["short"], [obs(OT.HEART_RATE, 75, 3 * 24 * 60 + 90)], SD.MIMIC_IV_DEMO)
    q2 = service.quality(db_session, S.MIMIC_IV_DEMO, W.FULL, NOW)
    assert len(calls) == 2 and q2.scope.replay_analysis_computed_at != computed
