"""Synthetic test-data builders.

All records are fictitious (``SYN-`` identifiers, source ``"synthetic-test"``) and
exist only inside the per-test transaction. Values are arbitrary test inputs, not
clinical reference values.
"""

import itertools
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    Alert,
    AlertEvent,
    DataQualityAssessment,
    IcuStay,
    Observation,
    Patient,
    RiskAssessment,
)
from app.models.enums import (
    AlertEventType,
    AlertPriority,
    AlertStatus,
    AlertType,
    ObservationType,
    RiskLevel,
    SourceDataset,
)

T0 = datetime(2030, 1, 1, 8, 0, tzinfo=UTC)
SOURCE = "synthetic-test"
_seq = itertools.count(1)


def minutes(n: float) -> timedelta:
    return timedelta(minutes=n)


def make_patient(session: Session, **overrides: Any) -> Patient:
    n = next(_seq)
    patient = Patient(
        patient_identifier=overrides.pop("patient_identifier", f"SYN-SUBJ-{n:05d}"),
        display_identifier=overrides.pop("display_identifier", f"SYN-{n:03d}"),
        source_dataset=overrides.pop("source_dataset", SourceDataset.SYNTHETIC_DEMO),
        **overrides,
    )
    session.add(patient)
    session.flush()
    return patient


def make_stay(session: Session, patient: Patient, **overrides: Any) -> IcuStay:
    n = next(_seq)
    stay = IcuStay(
        patient_id=patient.id,
        admission_identifier=overrides.pop("admission_identifier", f"SYN-STAY-{n:05d}"),
        unit_name=overrides.pop("unit_name", "Synthetic ICU"),
        source_dataset=overrides.pop("source_dataset", SourceDataset.SYNTHETIC_DEMO),
        admission_time=overrides.pop("admission_time", T0),
        **overrides,
    )
    session.add(stay)
    session.flush()
    return stay


DEFAULT_UNITS = {
    ObservationType.HEART_RATE: "bpm",
    ObservationType.RESPIRATORY_RATE: "breaths/min",
    ObservationType.OXYGEN_SATURATION: "%",
    ObservationType.SYSTOLIC_BLOOD_PRESSURE: "mmHg",
    ObservationType.DIASTOLIC_BLOOD_PRESSURE: "mmHg",
    ObservationType.MEAN_ARTERIAL_PRESSURE: "mmHg",
    ObservationType.TEMPERATURE: "°C",
}


def make_observation(
    session: Session,
    stay: IcuStay,
    observation_type: ObservationType = ObservationType.HEART_RATE,
    *,
    value: float = 80.0,
    charted_at: datetime = T0,
    **overrides: Any,
) -> Observation:
    obs = Observation(
        patient_id=stay.patient_id,
        icu_stay_id=stay.id,
        observation_type=observation_type,
        numeric_value=value,
        unit=overrides.pop("unit", DEFAULT_UNITS[observation_type]),
        charted_at=charted_at,
        source=overrides.pop("source", SOURCE),
        source_dataset=overrides.pop("source_dataset", SourceDataset.SYNTHETIC_DEMO),
        **overrides,
    )
    session.add(obs)
    session.flush()
    return obs


def make_risk(
    session: Session,
    patient: Patient,
    level: RiskLevel = RiskLevel.UNKNOWN,
    *,
    assessment_time: datetime = T0,
    **overrides: Any,
) -> RiskAssessment:
    risk = RiskAssessment(
        patient_id=patient.id,
        risk_level=level,
        assessment_time=assessment_time,
        **overrides,
    )
    session.add(risk)
    session.flush()
    return risk


def make_dq(
    session: Session, patient: Patient, *, assessment_time: datetime = T0, **overrides: Any
) -> DataQualityAssessment:
    dq = DataQualityAssessment(patient_id=patient.id, assessment_time=assessment_time, **overrides)
    session.add(dq)
    session.flush()
    return dq


def make_alert(
    session: Session,
    patient: Patient,
    *,
    alert_type: AlertType = AlertType.INFORMATIONAL,
    priority: AlertPriority = AlertPriority.LOW,
    status: AlertStatus = AlertStatus.NEW,
    triggered_at: datetime = T0,
    **overrides: Any,
) -> Alert:
    alert = Alert(
        patient_id=patient.id,
        alert_type=alert_type,
        priority=priority,
        status=status,
        title=overrides.pop("title", "Synthetic test alert"),
        description=overrides.pop("description", "Synthetic alert for automated tests."),
        triggered_at=triggered_at,
        **overrides,
    )
    session.add(alert)
    session.flush()
    return alert


def make_alert_event(
    session: Session,
    alert: Alert,
    event_type: AlertEventType = AlertEventType.CREATED,
    *,
    occurred_at: datetime = T0,
    **overrides: Any,
) -> AlertEvent:
    event = AlertEvent(
        alert_id=alert.id,
        event_type=event_type,
        description=overrides.pop("description", f"Synthetic {event_type.value} event"),
        occurred_at=occurred_at,
        **overrides,
    )
    session.add(event)
    session.flush()
    return event
