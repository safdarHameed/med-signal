"""Database model, relationship and constraint tests (real PostgreSQL)."""

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Alert,
    AlertEvent,
    DataQualityAssessment,
    IcuStay,
    Observation,
    Patient,
)
from app.models.enums import AlertEventType, AlertStatus, ObservationType, RiskLevel
from tests.factories import (
    T0,
    make_alert,
    make_alert_event,
    make_dq,
    make_observation,
    make_patient,
    make_risk,
    make_stay,
    minutes,
)


def assert_integrity_error(session: Session, fn: object) -> None:
    """Run ``fn`` in a savepoint and assert the database rejects it."""
    assert callable(fn)
    with pytest.raises(IntegrityError), session.begin_nested():
        fn()
        session.flush()


# --- Patients & stays --------------------------------------------------------------


def test_patient_gets_uuid_and_timestamps(db_session: Session) -> None:
    patient = make_patient(db_session)
    db_session.refresh(patient)
    assert isinstance(patient.id, uuid.UUID)
    assert patient.created_at.tzinfo is not None
    assert patient.updated_at.tzinfo is not None


def test_patient_with_multiple_stays_ordered_latest_first(db_session: Session) -> None:
    patient = make_patient(db_session)
    first = make_stay(db_session, patient, admission_time=T0, discharge_time=T0 + minutes(600))
    second = make_stay(db_session, patient, admission_time=T0 + minutes(10_000))
    db_session.expire(patient)
    assert [s.id for s in patient.stays] == [second.id, first.id]
    assert second.patient.id == patient.id


def test_patient_identifier_unique(db_session: Session) -> None:
    make_patient(db_session, patient_identifier="SYN-DUP")
    assert_integrity_error(
        db_session,
        lambda: db_session.add(Patient(patient_identifier="SYN-DUP", display_identifier="X")),
    )


def test_display_identifier_unique(db_session: Session) -> None:
    make_patient(db_session, display_identifier="SYN-SAME")
    assert_integrity_error(
        db_session,
        lambda: db_session.add(Patient(patient_identifier="P2", display_identifier="SYN-SAME")),
    )


def test_admission_identifier_unique(db_session: Session) -> None:
    patient = make_patient(db_session)
    make_stay(db_session, patient, admission_identifier="SYN-ADM")
    assert_integrity_error(
        db_session,
        lambda: db_session.add(
            IcuStay(
                patient_id=patient.id,
                admission_identifier="SYN-ADM",
                unit_name="U",
                admission_time=T0,
            )
        ),
    )


def test_discharge_cannot_precede_admission(db_session: Session) -> None:
    patient = make_patient(db_session)
    assert_integrity_error(
        db_session,
        lambda: db_session.add(
            IcuStay(
                patient_id=patient.id,
                admission_identifier="SYN-BAD",
                unit_name="U",
                admission_time=T0,
                discharge_time=T0 - minutes(1),
            )
        ),
    )


def test_deleting_patient_cascades_to_clinical_records(db_session: Session) -> None:
    patient = make_patient(db_session)
    stay = make_stay(db_session, patient)
    make_observation(db_session, stay)
    make_risk(db_session, patient)
    make_alert(db_session, patient)
    db_session.delete(patient)
    db_session.flush()
    assert db_session.scalar(select(IcuStay).where(IcuStay.id == stay.id)) is None
    assert db_session.scalars(select(Observation)).all() == []
    assert db_session.scalars(select(Alert)).all() == []


# --- Observations --------------------------------------------------------------------


def test_multiple_observations_per_stay_preserve_unit_and_timestamps(db_session: Session) -> None:
    patient = make_patient(db_session)
    stay = make_stay(db_session, patient)
    for i in range(3):
        make_observation(
            db_session,
            stay,
            ObservationType.TEMPERATURE,
            value=37.0 + i / 10,
            unit="°C",
            charted_at=T0 + minutes(i * 15),
            recorded_at=T0 + minutes(i * 15 + 7),
        )
    rows = db_session.scalars(
        select(Observation)
        .where(Observation.icu_stay_id == stay.id)
        .order_by(Observation.charted_at)
    ).all()
    assert len(rows) == 3
    assert {r.unit for r in rows} == {"°C"}
    assert all(r.recorded_at is not None and r.recorded_at > r.charted_at for r in rows)


def test_observation_stay_must_belong_to_same_patient(db_session: Session) -> None:
    patient_a = make_patient(db_session)
    patient_b = make_patient(db_session)
    stay_b = make_stay(db_session, patient_b)
    assert_integrity_error(
        db_session,
        lambda: db_session.add(
            Observation(
                patient_id=patient_a.id,
                icu_stay_id=stay_b.id,
                observation_type=ObservationType.HEART_RATE,
                numeric_value=70,
                unit="bpm",
                charted_at=T0,
                source="synthetic-test",
            )
        ),
    )


def test_observation_type_check_constraint(db_session: Session) -> None:
    patient = make_patient(db_session)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(
            text(
                "INSERT INTO observations (patient_id, observation_type, numeric_value, unit,"
                " charted_at, source) VALUES (:p, 'GLUCOSE', 1, 'x', now(), 'synthetic-test')"
            ),
            {"p": patient.id},
        )


# --- Assessments ---------------------------------------------------------------------


def test_reliability_score_must_be_between_0_and_1(db_session: Session) -> None:
    patient = make_patient(db_session)
    assert_integrity_error(
        db_session,
        lambda: db_session.add(
            DataQualityAssessment(patient_id=patient.id, assessment_time=T0, reliability_score=1.5)
        ),
    )


def test_dq_assessment_defaults_and_observation_links(db_session: Session) -> None:
    patient = make_patient(db_session)
    stay = make_stay(db_session, patient)
    obs = [make_observation(db_session, stay, charted_at=T0 + minutes(i)) for i in range(2)]
    dq = make_dq(db_session, patient, icu_stay_id=stay.id)
    dq.observations.extend(obs)
    db_session.flush()
    db_session.refresh(dq)
    assert dq.findings == []
    assert dq.freshness_status == "NOT_ASSESSED"
    assert {o.id for o in dq.observations} == {o.id for o in obs}


def test_prediction_horizon_must_be_positive(db_session: Session) -> None:
    patient = make_patient(db_session)
    assert_integrity_error(
        db_session,
        lambda: make_risk(db_session, patient, RiskLevel.LOW, prediction_horizon_minutes=0),
    )


# --- Alerts --------------------------------------------------------------------------


def test_new_alert_cannot_have_lifecycle_timestamps(db_session: Session) -> None:
    patient = make_patient(db_session)
    assert_integrity_error(
        db_session,
        lambda: make_alert(db_session, patient, acknowledged_at=T0 + minutes(5)),
    )


def test_resolved_alert_requires_resolved_at(db_session: Session) -> None:
    patient = make_patient(db_session)
    assert_integrity_error(
        db_session, lambda: make_alert(db_session, patient, status=AlertStatus.RESOLVED)
    )


def test_alert_events_ordered_and_metadata_column(db_session: Session) -> None:
    patient = make_patient(db_session)
    alert = make_alert(db_session, patient)
    make_alert_event(db_session, alert, AlertEventType.NOTE_ADDED, occurred_at=T0 + minutes(5))
    make_alert_event(
        db_session, alert, AlertEventType.CREATED, occurred_at=T0, event_metadata={"k": "v"}
    )
    db_session.expire(alert)
    assert [e.event_type for e in alert.events] == ["CREATED", "NOTE_ADDED"]
    raw = db_session.execute(
        text("SELECT metadata FROM alert_events WHERE event_type = 'CREATED'")
    ).scalar_one()
    assert raw == {"k": "v"}


def test_deleting_linked_assessment_keeps_alert(db_session: Session) -> None:
    patient = make_patient(db_session)
    risk = make_risk(db_session, patient, RiskLevel.HIGH)
    alert = make_alert(db_session, patient, risk_assessment_id=risk.id)
    db_session.delete(risk)
    db_session.flush()
    db_session.expire(alert)
    assert alert.risk_assessment_id is None


def test_deleting_alert_removes_its_events(db_session: Session) -> None:
    patient = make_patient(db_session)
    alert = make_alert(db_session, patient)
    make_alert_event(db_session, alert)
    db_session.delete(alert)
    db_session.flush()
    assert db_session.scalars(select(AlertEvent)).all() == []
