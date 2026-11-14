"""Latest data-quality and risk assessment endpoint tests."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import QualityStatus, RiskLevel
from tests.factories import T0, make_dq, make_patient, make_risk, minutes


def test_latest_data_quality_empty_when_none(db_client: TestClient, db_session: Session) -> None:
    patient = make_patient(db_session)
    response = db_client.get(f"/api/v1/patients/{patient.id}/data-quality/latest")
    assert response.status_code == 200
    assert response.json() == {"patient_id": str(patient.id), "as_of": None, "assessment": None}


def test_latest_data_quality_returns_most_recent(
    db_client: TestClient, db_session: Session
) -> None:
    patient = make_patient(db_session)
    make_dq(db_session, patient, assessment_time=T0)
    newest = make_dq(
        db_session,
        patient,
        assessment_time=T0 + minutes(30),
        completeness_status=QualityStatus.WARNING,
        reliability_score=0.5,
        findings=[{"dimension": "completeness", "code": "SYNTHETIC_TEST", "message": "test"}],
        method_name="synthetic-test-method",
    )
    other_patient = make_patient(db_session)
    make_dq(db_session, other_patient, assessment_time=T0 + minutes(60))

    body = db_client.get(f"/api/v1/patients/{patient.id}/data-quality/latest").json()
    assessment = body["assessment"]
    assert assessment["id"] == str(newest.id)
    assert assessment["completeness_status"] == "WARNING"
    assert assessment["freshness_status"] == "NOT_ASSESSED"
    assert assessment["findings"][0]["code"] == "SYNTHETIC_TEST"


def test_latest_data_quality_as_of(db_client: TestClient, db_session: Session) -> None:
    patient = make_patient(db_session)
    first = make_dq(db_session, patient, assessment_time=T0)
    make_dq(db_session, patient, assessment_time=T0 + minutes(30))
    as_of = (T0 + minutes(10)).isoformat()
    body = db_client.get(
        f"/api/v1/patients/{patient.id}/data-quality/latest", params={"as_of": as_of}
    ).json()
    assert body["assessment"]["id"] == str(first.id)


def test_latest_risk_empty_and_most_recent(db_client: TestClient, db_session: Session) -> None:
    patient = make_patient(db_session)
    url = f"/api/v1/patients/{patient.id}/risk/latest"
    assert db_client.get(url).json()["assessment"] is None

    make_risk(db_session, patient, RiskLevel.LOW, assessment_time=T0)
    newest = make_risk(
        db_session,
        patient,
        RiskLevel.UNKNOWN,
        assessment_time=T0 + minutes(15),
        model_name="synthetic-test-model",
        model_version="0.0-test",
        prediction_horizon_minutes=60,
        contributing_factors=[{"factor": "synthetic", "contribution": 0.0}],
    )
    assessment = db_client.get(url).json()["assessment"]
    assert assessment["id"] == str(newest.id)
    assert assessment["risk_level"] == "UNKNOWN"
    assert assessment["risk_score"] is None
    assert assessment["model_version"] == "0.0-test"
    assert assessment["contributing_factors"] == [{"factor": "synthetic", "contribution": 0.0}]


def test_latest_assessments_missing_patient(db_client: TestClient) -> None:
    missing = uuid.uuid4()
    assert db_client.get(f"/api/v1/patients/{missing}/risk/latest").status_code == 404
    assert db_client.get(f"/api/v1/patients/{missing}/data-quality/latest").status_code == 404
