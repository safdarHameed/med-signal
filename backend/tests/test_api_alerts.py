"""Alert endpoint tests."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import (
    AlertEventType,
    AlertPriority,
    AlertStatus,
    AlertType,
    RiskLevel,
)
from tests.factories import (
    T0,
    make_alert,
    make_alert_event,
    make_dq,
    make_patient,
    make_risk,
    minutes,
)


def _seed(db_session: Session) -> dict[str, object]:
    a = make_patient(db_session, display_identifier="SYN-ALERT-A")
    b = make_patient(db_session, display_identifier="SYN-ALERT-B")
    make_alert(
        db_session,
        a,
        alert_type=AlertType.URGENT_CLINICAL_REVIEW,
        priority=AlertPriority.CRITICAL,
        triggered_at=T0 + minutes(30),
    )
    make_alert(
        db_session,
        a,
        alert_type=AlertType.MEASUREMENT_VERIFICATION,
        priority=AlertPriority.MEDIUM,
        status=AlertStatus.ACKNOWLEDGED,
        triggered_at=T0 + minutes(10),
        acknowledged_at=T0 + minutes(12),
    )
    make_alert(
        db_session,
        b,
        alert_type=AlertType.OBSERVATION_UPDATE_REQUIRED,
        priority=AlertPriority.LOW,
        status=AlertStatus.RESOLVED,
        triggered_at=T0 + minutes(20),
        resolved_at=T0 + minutes(25),
    )
    return {"a": a, "b": b}


def test_list_alerts_sorted_by_trigger_time(db_client: TestClient, db_session: Session) -> None:
    _seed(db_session)
    desc = db_client.get("/api/v1/alerts").json()
    assert desc["total"] == 3
    times = [a["triggered_at"] for a in desc["items"]]
    assert times == sorted(times, reverse=True)
    assert desc["items"][0]["patient_display_identifier"] == "SYN-ALERT-A"

    asc = db_client.get("/api/v1/alerts", params={"sort_order": "asc"}).json()
    assert [a["triggered_at"] for a in asc["items"]] == sorted(times)


def test_alert_filters(db_client: TestClient, db_session: Session) -> None:
    seeded = _seed(db_session)
    patient_b = seeded["b"]

    def total(params: object) -> int:
        response = db_client.get("/api/v1/alerts", params=params)  # type: ignore[arg-type]
        assert response.status_code == 200
        return int(response.json()["total"])

    assert total({"status": "NEW"}) == 1
    assert total([("status", "NEW"), ("status", "ACKNOWLEDGED")]) == 2
    assert total({"priority": "CRITICAL"}) == 1
    assert total({"alert_type": "MEASUREMENT_VERIFICATION"}) == 1
    assert total({"patient_id": str(patient_b.id)}) == 1  # type: ignore[attr-defined]
    assert total({"patient_id": str(uuid.uuid4())}) == 0
    assert total({"status": "NEW", "priority": "LOW"}) == 0


def test_alert_pagination(db_client: TestClient, db_session: Session) -> None:
    _seed(db_session)
    page = db_client.get("/api/v1/alerts", params={"page_size": 2, "page": 2}).json()
    assert (page["total"], page["total_pages"], len(page["items"])) == (3, 2, 1)


def test_alert_filter_validation(db_client: TestClient) -> None:
    for params in (
        {"status": "OPEN"},
        {"priority": "URGENT"},
        {"sort_order": "sideways"},
        {"patient_id": "x"},
    ):
        response = db_client.get("/api/v1/alerts", params=params)
        assert response.status_code == 422, params
        assert response.json()["error"]["code"] == "validation_error"


def test_alert_detail_includes_linked_assessments_and_events(
    db_client: TestClient, db_session: Session
) -> None:
    patient = make_patient(db_session)
    risk = make_risk(db_session, patient, RiskLevel.HIGH, model_name="synthetic-test-model")
    dq = make_dq(db_session, patient)
    alert = make_alert(
        db_session,
        patient,
        alert_type=AlertType.URGENT_CLINICAL_REVIEW,
        priority=AlertPriority.HIGH,
        risk_assessment_id=risk.id,
        data_quality_assessment_id=dq.id,
        explanation="Synthetic explanation for tests.",
    )
    make_alert_event(db_session, alert, AlertEventType.NOTE_ADDED, occurred_at=T0 + minutes(5))
    make_alert_event(
        db_session, alert, AlertEventType.CREATED, occurred_at=T0, event_metadata={"origin": "test"}
    )

    body = db_client.get(f"/api/v1/alerts/{alert.id}").json()
    assert body["risk_assessment"]["id"] == str(risk.id)
    assert body["risk_assessment"]["risk_level"] == "HIGH"
    assert body["data_quality_assessment"]["id"] == str(dq.id)
    assert [e["event_type"] for e in body["events"]] == ["CREATED", "NOTE_ADDED"]
    assert body["events"][0]["metadata"] == {"origin": "test"}
    assert body["explanation"] == "Synthetic explanation for tests."


def test_alert_detail_without_links(db_client: TestClient, db_session: Session) -> None:
    alert = make_alert(db_session, make_patient(db_session))
    body = db_client.get(f"/api/v1/alerts/{alert.id}").json()
    assert body["risk_assessment"] is None
    assert body["data_quality_assessment"] is None
    assert body["events"] == []
    assert body["explanation"] is None


def test_alert_not_found(db_client: TestClient) -> None:
    response = db_client.get(f"/api/v1/alerts/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_alert_status_cannot_be_modified_yet(db_client: TestClient, db_session: Session) -> None:
    alert = make_alert(db_session, make_patient(db_session))
    for method in ("patch", "put", "delete"):
        response = db_client.request(
            method.upper(), f"/api/v1/alerts/{alert.id}", json={"status": "RESOLVED"}
        )
        assert response.status_code == 405
