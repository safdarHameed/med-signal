"""Synthetic seed command tests."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.devtools import seed as seed_module
from app.devtools.seed import SCENARIOS, SEED_PREFIX, SOURCE, SeedError, seed_demo_data
from app.models import (
    Alert,
    AlertEvent,
    DataQualityAssessment,
    IcuStay,
    Observation,
    Patient,
    RiskAssessment,
)
from app.services.dashboard import build_overview
from tests.factories import make_patient

NOW = datetime(2030, 6, 1, 12, 0, tzinfo=UTC)
TABLES = (Patient, IcuStay, Observation, RiskAssessment, DataQualityAssessment, Alert, AlertEvent)


def snapshot(session: Session) -> dict[str, int]:
    return {
        model.__tablename__: session.scalar(select(func.count()).select_from(model)) or 0
        for model in TABLES
    }


def test_seed_creates_labelled_synthetic_data(db_session: Session) -> None:
    result = seed_demo_data(db_session, now=NOW)
    assert result.created
    patients = db_session.scalars(select(Patient)).all()
    assert len(patients) == len(SCENARIOS)
    assert all(p.patient_identifier.startswith(SEED_PREFIX) for p in patients)
    sources = set(db_session.scalars(select(Observation.source).distinct()))
    assert sources == {SOURCE}
    assert "mimic" not in str(sources).lower()


def test_seed_is_idempotent(db_session: Session) -> None:
    seed_demo_data(db_session, now=NOW)
    first = snapshot(db_session)
    again = seed_demo_data(db_session, now=NOW)
    assert not again.created
    assert snapshot(db_session) == first


def test_reset_only_touches_seed_records(db_session: Session) -> None:
    other = make_patient(db_session, patient_identifier="SYN-OTHER-1", display_identifier="OTHER")
    seed_demo_data(db_session, now=NOW)
    first = snapshot(db_session)

    result = seed_demo_data(db_session, now=NOW, reset=True)
    assert result.created and result.reset_patients == len(SCENARIOS)
    assert snapshot(db_session) == first
    assert db_session.get(Patient, other.id) is not None


def test_partial_seed_is_rejected(db_session: Session) -> None:
    make_patient(db_session, patient_identifier=f"{SEED_PREFIX}SUBJ-001", display_identifier="X")
    with pytest.raises(SeedError):
        seed_demo_data(db_session, now=NOW)


def test_seeded_dashboard_covers_demo_scenarios(db_session: Session, settings: Settings) -> None:
    seed_demo_data(db_session, now=NOW)
    body = build_overview(db_session, settings, now=NOW).model_dump(mode="json")
    metrics, dist = body["metrics"], body["risk_distribution"]

    assert metrics["monitored_patients"] == 6  # DEMO-007 is discharged
    assert dist == {"low": 2, "moderate": 1, "high": 2, "unknown": 0, "not_assessed": 1}
    assert metrics["elevated_risk"] == 2
    assert metrics["data_verification_needed"] == 3  # two incomplete + one stale
    assert metrics["alerts_requiring_review"] == 4
    reliability = {p["display_identifier"]: p["data_reliability"] for p in body["patients"]}
    assert reliability["DEMO-004"] == "INCOMPLETE"
    assert reliability["DEMO-005"] == "STALE"
    assert reliability["DEMO-006"] == "NOT_ASSESSED"
    demo4 = next(p for p in body["patients"] if p["display_identifier"] == "DEMO-004")
    assert demo4["vitals"]["oxygen_saturation"] is None
    assert body["recent_alerts"][0]["priority"] == "CRITICAL"
    assert sum(p["total"] for p in body["alert_trends"]) > 0
    assert body["data_sources"] == [SOURCE]


def test_seed_refuses_production(monkeypatch: pytest.MonkeyPatch) -> None:
    production = Settings(_env_file=None, environment="production", postgres_password="x")
    monkeypatch.setattr(seed_module, "get_settings", lambda: production)
    assert seed_module.main([]) == 2
