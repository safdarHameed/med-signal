"""Data-quality engine tests on SYNTHETIC observation fixtures."""

import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.data_quality.engine import assess
from app.data_quality.types import ObsView, QualityLevel
from app.devtools.seed import seed_demo_data
from app.models import IcuStay
from app.models.enums import MeasurementMethod as MM
from app.models.enums import ObservationType as OT
from app.models.enums import SourceDataset as SD
from tests.factories import T0, make_observation, make_patient, make_stay

ADM = datetime(2150, 1, 1, 0, 0, tzinfo=UTC)
UNITS = {
    OT.HEART_RATE: "bpm",
    OT.RESPIRATORY_RATE: "insp/min",
    OT.OXYGEN_SATURATION: "%",
    OT.SYSTOLIC_BLOOD_PRESSURE: "mmHg",
    OT.DIASTOLIC_BLOOD_PRESSURE: "mmHg",
    OT.MEAN_ARTERIAL_PRESSURE: "mmHg",
    OT.TEMPERATURE: "°C",
}


def at(minutes: float) -> datetime:
    return ADM + timedelta(minutes=minutes)


def obs(
    t: OT,
    value: float,
    charted: float,
    *,
    recorded: float | None = None,
    method: MM = MM.UNKNOWN,
    unit: str | None = None,
    norm: float | None = None,
    norm_unit: str | None = None,
    dataset: SD = SD.MIMIC_IV_DEMO,
    table: str | None = "icu/chartevents",
    item: str | None = "1",
    fallback: bool = False,
    received: float | None = None,
) -> ObsView:
    u = unit or UNITS[t]
    return ObsView(
        id=uuid.uuid4(),
        observation_type=t,
        measurement_method=method,
        value=value,
        unit=u,
        normalized_value=value if norm is None and norm_unit is None else norm,
        normalized_unit=u if norm_unit is None else norm_unit,
        charted_at=at(charted),
        recorded_at=at(charted if recorded is None else recorded),
        recorded_at_is_fallback=fallback,
        received_at=None if received is None else at(received),
        source_dataset=dataset,
        source_table=table,
        source_item_identifier=item,
    )


def full_set(charted: float, **kw: Any) -> list[ObsView]:
    """One plausible, complete set of all seven vitals (NIBP), charted together."""
    return [
        obs(OT.HEART_RATE, 80, charted, **kw),
        obs(OT.RESPIRATORY_RATE, 16, charted, **kw),
        obs(OT.OXYGEN_SATURATION, 97, charted, method=MM.OTHER, **kw),
        obs(OT.SYSTOLIC_BLOOD_PRESSURE, 120, charted, method=MM.NON_INVASIVE, **kw),
        obs(OT.DIASTOLIC_BLOOD_PRESSURE, 70, charted, method=MM.NON_INVASIVE, **kw),
        obs(OT.MEAN_ARTERIAL_PRESSURE, 87, charted, method=MM.NON_INVASIVE, **kw),
        obs(OT.TEMPERATURE, 37.0, charted, **kw),
    ]


def dim(a: Any, name: str) -> Any:
    return next(d for d in a.dimensions if d.dimension == name)


def rules(a: Any, name: str) -> set[str]:
    return {f.rule_id for f in dim(a, name).findings}


# --- Freshness ---------------------------------------------------------------------------


def test_fresh_stale_and_very_stale() -> None:
    data = full_set(600)
    assert dim(assess(data, at(630), ADM), "freshness").status == QualityLevel.GOOD
    stale = assess(data, at(600 + 180), ADM)  # 3 h old, hourly profile: stale after 2 h
    assert dim(stale, "freshness").status == QualityLevel.WARNING
    finding = next(
        f for f in dim(stale, "freshness").findings if f.observation_type == OT.HEART_RATE
    )
    assert finding.rule_id == "FRESH-STALE" and finding.threshold == "> 120 min"
    assert finding.details["age_seconds"] == 3 * 3600
    very = assess(data, at(600 + 300), ADM)
    assert dim(very, "freshness").status == QualityLevel.FAIL
    # Temperature has its own (4-hourly) profile: 5 h old is not stale, 7 h is.
    temp_at = {f.observation_type for f in dim(very, "freshness").findings}
    assert OT.TEMPERATURE not in temp_at
    seven = assess(data, at(600 + 420), ADM)
    temp = next(f for f in dim(seven, "freshness").findings if f.observation_type == OT.TEMPERATURE)
    assert temp.rule_id == "FRESH-STALE" and temp.threshold == "> 360 min"


def test_freshest_method_decides_and_old_method_is_superseded() -> None:
    data = [
        *full_set(60),
        obs(OT.SYSTOLIC_BLOOD_PRESSURE, 110, 590, method=MM.ARTERIAL),
        *[obs(t, 80, 590) for t in (OT.HEART_RATE, OT.RESPIRATORY_RATE)],
        obs(OT.OXYGEN_SATURATION, 97, 590, method=MM.OTHER),
        obs(OT.DIASTOLIC_BLOOD_PRESSURE, 60, 590, method=MM.ARTERIAL),
        obs(OT.MEAN_ARTERIAL_PRESSURE, 77, 590, method=MM.ARTERIAL),
        obs(OT.TEMPERATURE, 37, 590),
    ]
    a = assess(data, at(600), ADM)
    assert dim(a, "freshness").status == QualityLevel.GOOD  # arterial is fresh
    cuff = next(
        m
        for m in a.measurements
        if m.observation_type == OT.SYSTOLIC_BLOOD_PRESSURE
        and m.measurement_method == MM.NON_INVASIVE
    )
    assert cuff.freshness_status == QualityLevel.FAIL  # factual: 9 h old
    assert cuff.superseded_by_method == MM.ARTERIAL and cuff.status == QualityLevel.GOOD


def test_missing_is_not_stale() -> None:
    data = [o for o in full_set(590) if o.observation_type != OT.OXYGEN_SATURATION]
    a = assess(data, at(600), ADM)
    assert dim(a, "freshness").status == QualityLevel.GOOD
    assert "FRESH-NO-VALUE" in rules(a, "freshness")  # INFO, does not count as stale
    comp = dim(a, "completeness")
    assert comp.status == QualityLevel.WARNING
    (missing,) = comp.findings
    assert (
        missing.observation_type == OT.OXYGEN_SATURATION and "charting schedule" in missing.message
    )


# --- Completeness & insufficient data ----------------------------------------------------


def test_completeness_grace_all_missing_and_insufficient() -> None:
    early = assess(full_set(10), at(30), ADM)
    assert dim(early, "completeness").status == QualityLevel.INSUFFICIENT_DATA
    none = assess([], at(0), ADM)
    assert none.overall_status == QualityLevel.INSUFFICIENT_DATA
    assert none.reliability_index is None
    assert {d.status for d in none.dimensions} == {QualityLevel.INSUFFICIENT_DATA}
    gap = assess(full_set(60), at(60 * 10), ADM)  # nothing charted for 9 h
    assert dim(gap, "completeness").status == QualityLevel.FAIL


# --- Plausibility & units ------------------------------------------------------------------


def plaus(*values: ObsView) -> Any:
    return assess(list(values), at(100), ADM)


def test_plausibility_fail_versus_review() -> None:
    a = plaus(
        obs(OT.HEART_RATE, -5, 90),
        obs(OT.HEART_RATE, 0, 95),
        obs(OT.OXYGEN_SATURATION, 101, 90, method=MM.OTHER),
        obs(OT.MEAN_ARTERIAL_PRESSURE, 801, 90, method=MM.ARTERIAL),
        obs(OT.RESPIRATORY_RATE, 18, 90),
    )
    by_value = {f.value: f for f in dim(a, "plausibility").findings}
    assert by_value[-5].rule_id == "PLAUS-INVALID-LOW" and by_value[-5].severity == "FAIL"
    assert by_value[0].rule_id == "PLAUS-REVIEW-LOW" and by_value[0].severity == "WARNING"
    assert by_value[101].rule_id == "PLAUS-INVALID-HIGH"
    assert by_value[801].threshold == "> 350 mmHg"
    assert dim(a, "plausibility").status == QualityLevel.FAIL
    assert 18 not in by_value


def test_temperature_units_never_mixed() -> None:
    f_ok = obs(OT.TEMPERATURE, 98.6, 90, unit="°F", norm=37.0, norm_unit="°C")
    f_hot = obs(OT.TEMPERATURE, 104.0, 90, unit="°F", norm=40.0, norm_unit="°C")
    f_raw = obs(OT.TEMPERATURE, 50.0, 90, unit="°F", norm_unit="", norm=None)
    c_wrong = obs(OT.TEMPERATURE, 99.0, 90, unit="°C")
    a = plaus(f_ok, f_hot, f_raw, c_wrong)
    findings = {f.observation_ids[0]: f for f in dim(a, "plausibility").findings}
    assert f_ok.id not in findings and f_hot.id not in findings  # 104 °F = 40 °C is valid
    assert findings[f_raw.id].details["conversion"] == "converted °F→°C"  # 10 °C
    assert findings[f_raw.id].rule_id == "PLAUS-INVALID-LOW"
    assert findings[c_wrong.id].rule_id == "PLAUS-INVALID-HIGH"
    assert "Fahrenheit" in findings[c_wrong.id].details["hint"]


def test_normalized_value_preferred_and_unknown_unit_not_guessed() -> None:
    norm = obs(OT.TEMPERATURE, 310.15, 90, unit="K", norm=37.0, norm_unit="°C")
    unknown = obs(OT.TEMPERATURE, 310.15, 90, unit="K", norm_unit="", norm=None)
    a = plaus(norm, unknown)
    findings = {f.observation_ids[0]: f for f in dim(a, "plausibility").findings}
    assert norm.id not in findings
    assert findings[unknown.id].rule_id == "PLAUS-UNIT-UNRECOGNISED"
    assert findings[unknown.id].severity == "WARNING"


# --- Consistency ----------------------------------------------------------------------------


def bp(method: MM, s: float, d: float, m: float | None, charted: float) -> list[ObsView]:
    out = [
        obs(OT.SYSTOLIC_BLOOD_PRESSURE, s, charted, method=method),
        obs(OT.DIASTOLIC_BLOOD_PRESSURE, d, charted, method=method),
    ]
    if m is not None:
        out.append(obs(OT.MEAN_ARTERIAL_PRESSURE, m, charted, method=method))
    return out


def test_bp_consistency_same_method_only() -> None:
    a = assess([*bp(MM.NON_INVASIVE, 90, 100, 95, 90)], at(100), ADM)
    assert "CONS-DBP-ABOVE-SBP" in rules(a, "consistency")
    assert dim(a, "consistency").status == QualityLevel.FAIL
    m = assess([*bp(MM.ARTERIAL, 120, 60, 150, 90)], at(100), ADM)
    assert rules(m, "consistency") == {"CONS-MAP-OUTSIDE-RANGE"}
    # Arterial systolic lower than cuff diastolic: different methods, never compared.
    cross = assess(
        [*bp(MM.ARTERIAL, 100, 60, 75, 90), *bp(MM.NON_INVASIVE, 140, 110, 120, 90)], at(100), ADM
    )
    assert rules(cross, "consistency") == {"CONS-CROSS-METHOD-NOT-COMPARED"}
    assert dim(cross, "consistency").status == QualityLevel.GOOD
    unknown = assess(bp(MM.UNKNOWN, 90, 100, None, 90), at(100), ADM)
    assert dim(unknown, "consistency").status == QualityLevel.INSUFFICIENT_DATA
    far = assess(
        [
            obs(OT.SYSTOLIC_BLOOD_PRESSURE, 90, 60, method=MM.ARTERIAL),
            obs(OT.DIASTOLIC_BLOOD_PRESSURE, 100, 90, method=MM.ARTERIAL),
        ],
        at(100),
        ADM,
    )
    assert dim(far, "consistency").status == QualityLevel.INSUFFICIENT_DATA  # > 5 min apart


def test_dual_unit_temperature_disagreement() -> None:
    a = assess(
        [
            obs(OT.TEMPERATURE, 101.0, 90, unit="°F", norm=38.33, norm_unit="°C"),
            obs(OT.TEMPERATURE, 36.5, 92),
        ],
        at(100),
        ADM,
    )
    assert "CONS-TEMPERATURE-UNITS-DISAGREE" in rules(a, "consistency")


# --- Timestamps, availability, provenance ------------------------------------------------


def test_effective_availability_and_inversion() -> None:
    late = obs(OT.HEART_RATE, 150, 90, recorded=130)  # charted 90, recorded 130
    inverted = obs(OT.RESPIRATORY_RATE, 18, 95, recorded=80)
    a = assess([late, inverted], at(100), ADM)
    assert a.observations_considered == 1  # the late value is not yet available
    assert {m.observation_type for m in a.measurements} == {OT.RESPIRATORY_RATE}
    assert "PROV-RECORDED-BEFORE-CHARTED" in rules(a, "provenance")
    assert dim(a, "provenance").status == QualityLevel.GOOD  # INFO only
    b = assess([late, inverted], at(130), ADM)
    assert b.observations_considered == 2


def test_provenance_problems() -> None:
    a = assess(
        [
            obs(OT.HEART_RATE, 80, 90, dataset=SD.UNSPECIFIED),
            obs(OT.RESPIRATORY_RATE, 16, 90, table=None),
            obs(OT.SYSTOLIC_BLOOD_PRESSURE, 120, 90),  # BP with UNKNOWN method
            obs(OT.OXYGEN_SATURATION, 97, 90, method=MM.OTHER, fallback=True),
        ],
        at(100),
        ADM,
    )
    assert rules(a, "provenance") >= {
        "PROV-UNSPECIFIED-SOURCE",
        "PROV-MISSING-SOURCE-REFERENCE",
        "PROV-BP-METHOD-UNKNOWN",
        "PROV-AVAILABILITY-INFERRED",
    }
    assert dim(a, "provenance").status == QualityLevel.WARNING
    synthetic = assess(full_set(90, dataset=SD.SYNTHETIC_DEMO, table=None, item=None), at(100), ADM)
    assert rules(synthetic, "provenance") == {"PROV-SYNTHETIC-DATA"}
    assert dim(synthetic, "provenance").status == QualityLevel.GOOD


# --- Determinism, future independence, overall ------------------------------------------


def test_deterministic_and_order_independent() -> None:
    data = [*full_set(500), *bp(MM.ARTERIAL, 90, 100, 95, 550), obs(OT.HEART_RATE, -1, 560)]
    shuffled = data[:]
    random.Random(7).shuffle(shuffled)
    assert assess(data, at(600), ADM) == assess(shuffled, at(600), ADM)


def test_future_observations_never_change_an_earlier_assessment() -> None:
    past = [*full_set(300), *full_set(360)]
    future = [
        obs(OT.HEART_RATE, -50, 420),
        *bp(MM.NON_INVASIVE, 80, 120, 300, 400),
        obs(OT.TEMPERATURE, 99.0, 380),
        obs(OT.HEART_RATE, 70, 350, recorded=500),
    ]
    assert assess(past, at(370), ADM) == assess(past + future, at(370), ADM)


def test_overall_is_worst_and_index_documented() -> None:
    a = assess([*full_set(590), obs(OT.HEART_RATE, -1, 595)], at(600), ADM)
    assert a.overall_status == QualityLevel.FAIL
    assert "plausibility" in a.overall_explanation
    statuses = [d.status for d in a.dimensions]
    score = {QualityLevel.GOOD: 1, QualityLevel.WARNING: 0.5, QualityLevel.FAIL: 0}
    assessed = [score[s] for s in statuses if s in score]
    assert a.reliability_index == round(sum(assessed) / len(assessed), 3)
    hr = next(m for m in a.measurements if m.observation_type == OT.HEART_RATE)
    assert hr.status == QualityLevel.FAIL and hr.findings[0].rule_id == "PLAUS-INVALID-LOW"


# --- Replay integration (database) --------------------------------------------------------


def _stay(db_session: Session) -> IcuStay:
    patient = make_patient(db_session, display_identifier="SYN-DQ")
    return make_stay(
        db_session, patient, admission_time=T0, discharge_time=T0 + timedelta(hours=12)
    )


def test_replay_quality_has_no_future_leakage(db_client: TestClient, db_session: Session) -> None:
    stay = _stay(db_session)
    for minute in (30, 90, 150):
        make_observation(
            db_session,
            stay,
            OT.HEART_RATE,
            value=80,
            charted_at=T0 + timedelta(minutes=minute),
            recorded_at=T0 + timedelta(minutes=minute + 2),
        )
    url = f"/api/v1/replay/stays/{stay.id}"
    before = db_client.get(f"{url}/quality", params={"t": 3 * 3600}).json()
    snap = db_client.get(f"{url}/snapshot", params={"t": 3 * 3600}).json()["data_quality"]
    assert before == snap  # snapshot embeds the same assessment
    # Add data after t=3h (including a late-recorded value charted earlier).
    make_observation(db_session, stay, OT.HEART_RATE, value=-10, charted_at=T0 + timedelta(hours=4))
    make_observation(
        db_session,
        stay,
        OT.HEART_RATE,
        value=500,
        charted_at=T0 + timedelta(minutes=170),
        recorded_at=T0 + timedelta(hours=5),
    )
    after = db_client.get(f"{url}/quality", params={"t": 3 * 3600}).json()
    assert after == before
    later = db_client.get(f"{url}/quality", params={"t": 6 * 3600}).json()
    assert later["overall_status"] == "FAIL"  # the invalid values are now available
    assert db_client.get(f"{url}/quality", params={"t": -1}).status_code == 422


def test_quality_on_existing_synthetic_seed(db_client: TestClient, db_session: Session) -> None:
    seed_demo_data(db_session, now=datetime(2030, 6, 1, 12, 0, tzinfo=UTC))
    stays = db_client.get(
        "/api/v1/replay/stays", params={"source_dataset": "SYNTHETIC_DEMO"}
    ).json()
    (discharged,) = stays["items"]  # DEMO-007 is the only completed synthetic stay
    q = db_client.get(
        f"/api/v1/replay/stays/{discharged['stay_id']}/quality",
        params={"t": 48 * 3600},  # the seed's last charted data lies 44-48 h in
    ).json()
    prov = next(d for d in q["dimensions"] if d["dimension"] == "provenance")
    prov_rules = {f["rule_id"] for f in prov["findings"]}
    assert "PROV-SYNTHETIC-DATA" in prov_rules
    # Seed blood pressures carry no measurement method: a genuine provenance warning.
    assert "PROV-BP-METHOD-UNKNOWN" in prov_rules
    assert q["disclaimer"].startswith("Experimental")
