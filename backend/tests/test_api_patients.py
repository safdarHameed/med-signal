"""Patient and ICU stay endpoint tests."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import RiskLevel
from tests.factories import T0, make_patient, make_risk, make_stay, minutes

PAGE_KEYS = {"items", "total", "page", "page_size", "total_pages"}


def test_list_patients_empty_page(db_client: TestClient) -> None:
    response = db_client.get("/api/v1/patients")
    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": 20,
        "total_pages": 0,
    }


def test_list_patients_pagination(db_client: TestClient, db_session: Session) -> None:
    for i in range(3):
        make_patient(db_session, display_identifier=f"SYN-P{i}")

    first = db_client.get("/api/v1/patients", params={"page_size": 2}).json()
    assert set(first) == PAGE_KEYS
    assert (first["total"], first["total_pages"], len(first["items"])) == (3, 2, 2)
    assert [p["display_identifier"] for p in first["items"]] == ["SYN-P0", "SYN-P1"]

    second = db_client.get("/api/v1/patients", params={"page_size": 2, "page": 2}).json()
    assert [p["display_identifier"] for p in second["items"]] == ["SYN-P2"]

    beyond = db_client.get("/api/v1/patients", params={"page_size": 2, "page": 5}).json()
    assert beyond["items"] == [] and beyond["total"] == 3


def test_list_patients_rejects_invalid_pagination(db_client: TestClient) -> None:
    for params in ({"page": 0}, {"page_size": 0}, {"page_size": 101}):
        response = db_client.get("/api/v1/patients", params=params)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


def test_list_patients_search_is_case_insensitive_and_literal(
    db_client: TestClient, db_session: Session
) -> None:
    make_patient(db_session, patient_identifier="SYN-SUBJ-ALPHA", display_identifier="SYN-A")
    make_patient(db_session, patient_identifier="SYN-SUBJ-BETA", display_identifier="SYN-B")

    body = db_client.get("/api/v1/patients", params={"search": "alpha"}).json()
    assert [p["display_identifier"] for p in body["items"]] == ["SYN-A"]

    # LIKE wildcards in user input are matched literally, not as patterns.
    assert db_client.get("/api/v1/patients", params={"search": "%"}).json()["total"] == 0


def test_list_patients_includes_latest_stay_and_risk(
    db_client: TestClient, db_session: Session
) -> None:
    patient = make_patient(db_session)
    make_stay(
        db_session,
        patient,
        unit_name="Old Unit",
        admission_time=T0,
        discharge_time=T0 + minutes(60),
    )
    latest = make_stay(db_session, patient, unit_name="New Unit", admission_time=T0 + minutes(1000))
    make_risk(db_session, patient, RiskLevel.HIGH, assessment_time=T0)
    newest_risk = make_risk(db_session, patient, RiskLevel.LOW, assessment_time=T0 + minutes(30))

    item = db_client.get("/api/v1/patients").json()["items"][0]
    assert item["latest_stay"]["id"] == str(latest.id)
    assert item["latest_stay"]["is_active"] is True
    assert item["latest_risk"]["id"] == str(newest_risk.id)
    assert item["latest_risk"]["risk_level"] == "LOW"


def test_list_patients_without_stay_or_risk_has_explicit_nulls(
    db_client: TestClient, db_session: Session
) -> None:
    make_patient(db_session)
    item = db_client.get("/api/v1/patients").json()["items"][0]
    assert item["latest_stay"] is None
    assert item["latest_risk"] is None


def test_risk_filter_uses_latest_assessment_only(
    db_client: TestClient, db_session: Session
) -> None:
    was_high = make_patient(db_session, display_identifier="SYN-WAS-HIGH")
    make_risk(db_session, was_high, RiskLevel.HIGH, assessment_time=T0)
    make_risk(db_session, was_high, RiskLevel.LOW, assessment_time=T0 + minutes(10))
    is_high = make_patient(db_session, display_identifier="SYN-IS-HIGH")
    make_risk(db_session, is_high, RiskLevel.HIGH, assessment_time=T0)
    make_patient(db_session, display_identifier="SYN-NO-RISK")

    high = db_client.get("/api/v1/patients", params={"risk_level": "HIGH"}).json()
    assert [p["display_identifier"] for p in high["items"]] == ["SYN-IS-HIGH"]

    several = db_client.get(
        "/api/v1/patients", params=[("risk_level", "HIGH"), ("risk_level", "LOW")]
    ).json()
    assert several["total"] == 2

    invalid = db_client.get("/api/v1/patients", params={"risk_level": "SEVERE"})
    assert invalid.status_code == 422


def test_unit_filter_uses_latest_stay(db_client: TestClient, db_session: Session) -> None:
    moved = make_patient(db_session, display_identifier="SYN-MOVED")
    make_stay(
        db_session, moved, unit_name="Unit A", admission_time=T0, discharge_time=T0 + minutes(5)
    )
    make_stay(db_session, moved, unit_name="Unit B", admission_time=T0 + minutes(100))
    stayed = make_patient(db_session, display_identifier="SYN-STAYED")
    make_stay(db_session, stayed, unit_name="Unit A", admission_time=T0)

    body = db_client.get("/api/v1/patients", params={"unit": "unit a"}).json()
    assert [p["display_identifier"] for p in body["items"]] == ["SYN-STAYED"]


def test_get_patient_detail_with_stays(db_client: TestClient, db_session: Session) -> None:
    patient = make_patient(db_session)
    older = make_stay(db_session, patient, admission_time=T0, discharge_time=T0 + minutes(60))
    newer = make_stay(db_session, patient, admission_time=T0 + minutes(500))

    body = db_client.get(f"/api/v1/patients/{patient.id}").json()
    assert body["id"] == str(patient.id)
    assert [s["id"] for s in body["stays"]] == [str(newer.id), str(older.id)]
    assert body["latest_stay"]["id"] == str(newer.id)
    assert body["stays"][1]["is_active"] is False
    # ISO 8601 with timezone offset.
    assert body["stays"][1]["admission_time"].endswith(("Z", "+00:00"))


def test_get_patient_not_found_uses_error_envelope(db_client: TestClient) -> None:
    missing = uuid.uuid4()
    response = db_client.get(f"/api/v1/patients/{missing}")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert str(missing) in error["message"]


def test_get_patient_invalid_uuid_is_validation_error(db_client: TestClient) -> None:
    response = db_client.get("/api/v1/patients/not-a-uuid")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_list_patient_stays_and_get_stay(db_client: TestClient, db_session: Session) -> None:
    patient = make_patient(db_session)
    stays = [
        make_stay(db_session, patient, admission_time=T0 + minutes(i * 1000)) for i in range(2)
    ]

    listed = db_client.get(f"/api/v1/patients/{patient.id}/stays").json()
    assert [s["id"] for s in listed] == [str(stays[1].id), str(stays[0].id)]

    single = db_client.get(f"/api/v1/stays/{stays[0].id}").json()
    assert single["patient_id"] == str(patient.id)
    assert set(single) == {
        "id",
        "patient_id",
        "admission_identifier",
        "unit_name",
        "admission_time",
        "discharge_time",
        "is_active",
    }


def test_stays_not_found(db_client: TestClient) -> None:
    assert db_client.get(f"/api/v1/patients/{uuid.uuid4()}/stays").status_code == 404
    assert db_client.get(f"/api/v1/stays/{uuid.uuid4()}").status_code == 404
