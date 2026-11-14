"""Phase 10: outcome definition, labels, leakage-safe features, feasibility gate."""

import random
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.data_quality.types import ObsView
from app.models import TreatmentEvent
from app.models.enums import MeasurementMethod as MM
from app.models.enums import ObservationType as OT
from app.models.enums import SourceDataset as SD
from app.risk_prediction.courses import Segment, build_courses
from app.risk_prediction.definition import DEFAULT_DEFINITION as D
from app.risk_prediction.feasibility import analyse, load_cohort
from app.risk_prediction.features import compute_features, extract_features
from app.risk_prediction.labels import LabelReason, LabelValue, StayContext, label_stay
from tests.factories import T0, make_observation, make_patient, make_stay

H = timedelta(hours=1)


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


def seg(
    start: float, end: float | None, *, med: str = "Norepinephrine", avail: float | None = None
) -> Segment:
    return Segment(
        at(start), None if end is None else at(end), at(start if avail is None else avail), med
    )


def stay(hours: float = 48, source: SD = SD.MIMIC_IV_DEMO) -> StayContext:
    return StayContext(uuid.uuid4(), uuid.uuid4(), source, T0, at(hours))


def labels_by_hour(ctx: StayContext, segments: list[Segment]) -> dict[int, Any]:
    out = label_stay(ctx, build_courses(segments, D.course_gap), D)
    return {round(lab.assessment_elapsed_seconds / 3600): lab for lab in out}


# --- courses ---------------------------------------------------------------------------


def test_rate_changes_and_drug_switches_form_one_course() -> None:
    courses = build_courses(
        [seg(5, 6), seg(6, 7), seg(7.5, 9, med="Vasopressin"), seg(12, 13)], D.course_gap
    )
    assert [(c.start, c.end, c.segments) for c in courses] == [
        (at(5), at(9), 3),
        (at(12), at(13), 1),
    ]
    assert courses[0].medications == ("Norepinephrine", "Vasopressin")
    (open_ended,) = build_courses([seg(3, None)], D.course_gap)
    assert open_ended.duration == timedelta(0)  # never an assumed duration


# --- labels ----------------------------------------------------------------------------


def test_positive_window_then_ineligible_after_initiation() -> None:
    lab = labels_by_hour(stay(), [seg(10, 12), seg(12, 14)])
    assert min(lab) == 1  # warm-up: first assessment one hour after admission
    assert all(lab[h].label == LabelValue.NEGATIVE for h in (1, 2, 3))
    for h in range(4, 10):  # event at 10 h lies in (h, h + 6]
        assert lab[h].label == LabelValue.POSITIVE
        assert lab[h].event_elapsed_seconds == 10 * 3600
    for h in range(10, 47):  # rate changes later are not new initiations
        assert lab[h].label == LabelValue.INELIGIBLE
        assert lab[h].reason == LabelReason.VASOPRESSOR_ALREADY_STARTED


def test_short_course_and_censored_horizon_are_indeterminate_not_negative() -> None:
    lab = labels_by_hour(stay(20), [seg(10, 10.25)])
    assert lab[5].label == LabelValue.INDETERMINATE
    assert lab[5].reason == LabelReason.SHORT_COURSE_IN_HORIZON
    no_event = labels_by_hour(stay(20), [])
    assert no_event[13].label == LabelValue.NEGATIVE  # 13 + 6 = 19 <= 20
    assert no_event[15].label == LabelValue.INDETERMINATE
    assert no_event[15].reason == LabelReason.HORIZON_BEYOND_DISCHARGE


def test_infusion_running_on_arrival_makes_stay_ineligible() -> None:
    lab = labels_by_hour(stay(), [seg(-2, 30)])
    assert {v.label for v in lab.values()} == {LabelValue.INELIGIBLE}
    assert lab[1].reason == LabelReason.VASOPRESSOR_BEFORE_ICU_ADMISSION
    within_warmup = labels_by_hour(stay(), [seg(0.5, 20)])
    assert within_warmup[1].label == LabelValue.INELIGIBLE


def test_label_flags_course_qualification_after_horizon() -> None:
    lab = labels_by_hour(stay(), [seg(10.9, 14)])
    assert lab[5].label == LabelValue.POSITIVE and lab[5].used_data_after_horizon
    assert not lab[6].used_data_after_horizon


def test_labels_before_an_event_ignore_later_treatment() -> None:
    base = labels_by_hour(stay(60), [])
    later = labels_by_hour(stay(60), [seg(40, 45)])
    for h in range(1, 34):  # horizon (h, h+6] ends before 40 h
        assert later[h].label == base[h].label


def test_synthetic_sources_are_refused() -> None:
    for source in (SD.VIRTUAL_HOSPITAL, SD.SYNTHETIC_DEMO, SD.UNSPECIFIED):
        with pytest.raises(ValueError):
            label_stay(stay(source=source), [], D)


def test_label_record_has_definition_and_provenance() -> None:
    lab = labels_by_hour(stay(), [seg(10, 12)])[5].as_dict()
    assert lab["definition_id"] == "vasopressor_initiation_6h/0.1"
    assert lab["label"] == "POSITIVE" and lab["eligible"] is True
    assert lab["provenance"]["pre_icu_treatment_observed"] is False
    assert lab["provenance"]["event_medications"] == ["Norepinephrine"]


# --- features --------------------------------------------------------------------------


def ov(
    t: OT,
    value: float,
    charted: float,
    *,
    recorded: float | None = None,
    received: float | None = None,
    method: MM = MM.UNKNOWN,
    unit: str | None = None,
) -> ObsView:
    units = {OT.HEART_RATE: "bpm", OT.SYSTOLIC_BLOOD_PRESSURE: "mmHg", OT.TEMPERATURE: "°C"}
    u = unit or units.get(t, "%")
    return ObsView(
        id=uuid.uuid4(),
        observation_type=t,
        measurement_method=method,
        value=value,
        unit=u,
        normalized_value=None,
        normalized_unit=None,
        charted_at=at(charted),
        recorded_at=at(charted if recorded is None else recorded),
        recorded_at_is_fallback=False,
        received_at=None if received is None else at(received),
        source_dataset=SD.MIMIC_IV_DEMO,
        source_table="icu/chartevents",
        source_item_identifier="1",
    )


def test_features_use_only_available_data_and_never_impute() -> None:
    obs = [
        ov(OT.HEART_RATE, 80, 2.0),
        ov(OT.HEART_RATE, 95, 3.0),
        ov(OT.HEART_RATE, 150, 3.5, recorded=5.0),  # charted before t, stored after t
        ov(OT.HEART_RATE, 160, 3.6, received=4.5),  # received by MedSignal after t
        ov(OT.HEART_RATE, 170, 6.0),  # future
    ]
    f = compute_features(obs, at(4), T0)
    assert f["hr_value"] == 95 and f["hr_prev_value"] == 80
    assert f["hr_delta_per_hour"] == 15.0 and f["hr_age_minutes"] == 60.0
    assert f["hr_count_6h"] == 2
    # Nothing else was measured: explicit missingness, no imputed values.
    assert f["temp_missing"] is True and f["temp_value"] is None
    assert f["temp_age_minutes"] is None and f["temp_delta_per_hour"] is None


def test_future_data_cannot_change_features_and_output_is_deterministic() -> None:
    past = [ov(OT.HEART_RATE, 80 + i, i * 0.5) for i in range(8)] + [
        ov(OT.SYSTOLIC_BLOOD_PRESSURE, 120, 3, method=MM.NON_INVASIVE),
        ov(OT.SYSTOLIC_BLOOD_PRESSURE, 90, 3.5, method=MM.ARTERIAL),
    ]
    future = [ov(OT.HEART_RATE, 200, 4.5), ov(OT.TEMPERATURE, 40, 4.2)]
    base = compute_features(past, at(4), T0)
    shuffled = past + future
    random.Random(7).shuffle(shuffled)
    assert compute_features(shuffled, at(4), T0) == base
    assert base["sbp_method"] == "ARTERIAL"  # latest charted; method retained
    assert base["sbp_prev_value"] is None  # trends never mix methods


def test_features_contain_no_identifiers() -> None:
    f = compute_features([ov(OT.HEART_RATE, 80, 1)], at(2), T0)
    assert not [k for k in f if "id" in k.split("_") or "identifier" in k]
    for v in f.values():
        assert not isinstance(v, uuid.UUID)


def test_unrecognised_unit_is_flagged_not_guessed() -> None:
    f = compute_features([ov(OT.HEART_RATE, 80, 1, unit="furlongs")], at(2), T0)
    assert f["hr_missing"] is False and f["hr_unit_unrecognised"] is True
    assert f["hr_value"] is None


def test_known_vasopressor_exposure_uses_availability() -> None:
    late_doc = [seg(2, 5, avail=4.5)]  # started at 2 h, documented at 4.5 h
    assert (
        compute_features([], at(3), T0, vasopressor_segments=late_doc)["vasopressor_known_started"]
        is False
    )
    assert (
        compute_features([], at(5), T0, vasopressor_segments=late_doc)["vasopressor_known_started"]
        is True
    )


# --- database --------------------------------------------------------------------------


def _treatment(session: Session, stay: Any, start: float, end: float, row: str) -> None:
    session.add(
        TreatmentEvent(
            patient_id=stay.patient_id,
            icu_stay_id=stay.id,
            source_dataset=SD.MIMIC_IV_DEMO,
            source_table="icu/inputevents",
            source_row_identifier=row,
            source_item_identifier="221906",
            medication_name="Norepinephrine",
            status="FinishedRunning",
            administration_category="Continuous Med",
            start_time=at(start),
            end_time=at(end),
            recorded_at=at(start + 0.2),
            original_rate=0.05,
            original_unit="mcg/kg/min",
        )
    )
    session.flush()


def test_db_feature_extraction_matches_pure_function(db_session: Session) -> None:
    patient = make_patient(db_session, source_dataset=SD.MIMIC_IV_DEMO)
    s = make_stay(db_session, patient, source_dataset=SD.MIMIC_IV_DEMO, discharge_time=at(24))
    for i in range(6):
        make_observation(
            db_session,
            s,
            OT.HEART_RATE,
            value=80 + i,
            charted_at=at(i),
            recorded_at=at(i + 0.1),
            source_dataset=SD.MIMIC_IV_DEMO,
        )
    make_observation(
        db_session,
        s,
        OT.HEART_RATE,
        value=150,
        charted_at=at(3.9),
        recorded_at=at(6),
        source_dataset=SD.MIMIC_IV_DEMO,
    )
    _treatment(db_session, s, 2, 3, "r1")
    f = extract_features(db_session, s.id, at(4))
    assert f["hr_value"] == 83 and f["hr_count_6h"] == 4
    assert f["vasopressor_known_started"] is True


def test_feasibility_counts_and_gate_on_db(db_session: Session) -> None:
    patient = make_patient(db_session, source_dataset=SD.MIMIC_IV_DEMO)
    s1 = make_stay(db_session, patient, source_dataset=SD.MIMIC_IV_DEMO, discharge_time=at(30))
    _treatment(db_session, s1, 10, 14, "e1")
    make_stay(
        db_session,
        patient,
        source_dataset=SD.MIMIC_IV_DEMO,
        admission_time=at(100),
        discharge_time=at(120),
    )
    vh = make_patient(db_session, source_dataset=SD.VIRTUAL_HOSPITAL)
    make_stay(db_session, vh, source_dataset=SD.VIRTUAL_HOSPITAL, discharge_time=at(30))
    report = analyse(db_session, with_predictors=False)
    # Only MIMIC data is analysed (the virtual-hospital stay is ignored).
    assert report["cohort"]["completed_stays"] == 2
    assert report["cohort"]["patients_with_multiple_stays"] == 1
    assert report["events"]["stays_with_event"] == 1
    assert report["gate"]["independent_events_patients"] == 1
    assert report["assessments"]["by_label"]["POSITIVE"] == 6  # assessments at 4..9 h
    assert report["gate"]["required_total"] == 240
    assert report["gate"]["passed"] is (report["gate"]["independent_events_patients"] >= 240)
    with pytest.raises(ValueError):
        load_cohort(db_session, SD.VIRTUAL_HOSPITAL)


def test_risk_model_status_api_is_honest(client: TestClient) -> None:
    r = client.get("/api/v1/risk-model/status")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is False and body["status"] == "NOT_AVAILABLE"
    assert body["message"].startswith("Clinical prediction model not available")
    assert body["feasibility"]["gate_passed"] is False
    assert not {"score", "risk_score", "probability", "risk_level"} & set(body)
