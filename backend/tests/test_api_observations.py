"""Observation endpoint tests."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import ObservationType
from tests.factories import T0, make_observation, make_patient, make_stay, minutes

HR = ObservationType.HEART_RATE
SPO2 = ObservationType.OXYGEN_SATURATION


def _url(stay_id: object) -> str:
    return f"/api/v1/stays/{stay_id}/observations"


def iso(minutes_after_t0: float) -> str:
    return (T0 + minutes(minutes_after_t0)).isoformat()


def test_list_observations_paginated_in_time_order(
    db_client: TestClient, db_session: Session
) -> None:
    stay = make_stay(db_session, make_patient(db_session))
    for i in range(5):
        make_observation(db_session, stay, HR, value=60 + i, charted_at=T0 + minutes(i))

    page1 = db_client.get(_url(stay.id), params={"page_size": 2}).json()
    assert page1["total"] == 5 and page1["total_pages"] == 3
    assert [o["numeric_value"] for o in page1["items"]] == [60, 61]

    desc = db_client.get(_url(stay.id), params={"page_size": 2, "sort_order": "desc"}).json()
    assert [o["numeric_value"] for o in desc["items"]] == [64, 63]


def test_observation_response_shape_preserves_provenance(
    db_client: TestClient, db_session: Session
) -> None:
    stay = make_stay(db_session, make_patient(db_session))
    make_observation(
        db_session,
        stay,
        ObservationType.TEMPERATURE,
        value=37.2,
        unit="°C",
        charted_at=T0,
        recorded_at=T0 + minutes(12),
        source_reference="synthetic-item-1",
    )
    item = db_client.get(_url(stay.id)).json()["items"][0]
    assert item["observation_type"] == "TEMPERATURE"
    assert item["unit"] == "°C"
    assert item["source"] == "synthetic-test"
    assert item["source_reference"] == "synthetic-item-1"
    assert item["charted_at"] != item["recorded_at"]
    assert "created_at" not in item  # internal storage time is not exposed


def test_filter_by_types_and_half_open_time_range(
    db_client: TestClient, db_session: Session
) -> None:
    stay = make_stay(db_session, make_patient(db_session))
    make_observation(db_session, stay, HR, charted_at=T0)
    make_observation(db_session, stay, HR, charted_at=T0 + minutes(10))
    make_observation(db_session, stay, SPO2, value=97, charted_at=T0 + minutes(10))
    make_observation(
        db_session, stay, ObservationType.TEMPERATURE, value=37, charted_at=T0 + minutes(10)
    )
    make_observation(db_session, stay, HR, charted_at=T0 + minutes(20))

    hr_only = db_client.get(_url(stay.id), params={"type": "HEART_RATE"}).json()
    assert hr_only["total"] == 3

    two_types = db_client.get(
        _url(stay.id), params=[("type", "HEART_RATE"), ("type", "OXYGEN_SATURATION")]
    )
    assert two_types.json()["total"] == 4

    # [start, end): includes 10, excludes 20.
    window = db_client.get(_url(stay.id), params={"start": iso(10), "end": iso(20)}).json()
    assert window["total"] == 3
    assert all(o["charted_at"] == window["items"][0]["charted_at"] for o in window["items"])


def test_invalid_time_range_and_naive_datetimes_rejected(
    db_client: TestClient, db_session: Session
) -> None:
    stay = make_stay(db_session, make_patient(db_session))

    reversed_range = db_client.get(_url(stay.id), params={"start": iso(10), "end": iso(0)})
    assert reversed_range.status_code == 422
    assert reversed_range.json()["error"]["code"] == "validation_error"

    naive = db_client.get(_url(stay.id), params={"start": "2030-01-01T08:00:00"})
    assert naive.status_code == 422

    bad_type = db_client.get(_url(stay.id), params={"type": "GLUCOSE"})
    assert bad_type.status_code == 422


def test_observations_for_missing_stay(db_client: TestClient) -> None:
    response = db_client.get(_url(uuid.uuid4()))
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_latest_observations_one_per_type_with_explicit_nulls(
    db_client: TestClient, db_session: Session
) -> None:
    patient = make_patient(db_session)
    old_stay = make_stay(db_session, patient, admission_time=T0, discharge_time=T0 + minutes(100))
    new_stay = make_stay(db_session, patient, admission_time=T0 + minutes(200))
    make_observation(db_session, old_stay, HR, value=70, charted_at=T0 + minutes(5))
    latest_hr = make_observation(db_session, new_stay, HR, value=90, charted_at=T0 + minutes(250))
    make_observation(db_session, new_stay, HR, value=80, charted_at=T0 + minutes(210))
    latest_spo2 = make_observation(
        db_session, new_stay, SPO2, value=96, charted_at=T0 + minutes(240)
    )

    body = db_client.get(f"/api/v1/patients/{patient.id}/observations/latest").json()
    observations = body["observations"]
    assert set(observations) == {t.value for t in ObservationType}
    assert observations["HEART_RATE"]["id"] == str(latest_hr.id)
    assert observations["OXYGEN_SATURATION"]["id"] == str(latest_spo2.id)
    assert observations["TEMPERATURE"] is None
    assert body["as_of"] is None


def test_latest_observations_as_of_respects_availability_time(
    db_client: TestClient, db_session: Session
) -> None:
    patient = make_patient(db_session)
    stay = make_stay(db_session, patient)
    early = make_observation(
        db_session, stay, HR, value=70, charted_at=T0, recorded_at=T0 + minutes(1)
    )
    # Charted at +10 but only entered into the source system at +30.
    delayed = make_observation(
        db_session, stay, HR, value=95, charted_at=T0 + minutes(10), recorded_at=T0 + minutes(30)
    )
    url = f"/api/v1/patients/{patient.id}/observations/latest"

    at_20 = db_client.get(url, params={"as_of": iso(20)}).json()
    assert at_20["observations"]["HEART_RATE"]["id"] == str(early.id)
    assert at_20["as_of"] is not None

    at_40 = db_client.get(url, params={"as_of": iso(40)}).json()
    assert at_40["observations"]["HEART_RATE"]["id"] == str(delayed.id)

    before_any = db_client.get(url, params={"as_of": iso(-5)}).json()
    assert before_any["observations"]["HEART_RATE"] is None


def test_latest_observations_missing_patient(db_client: TestClient) -> None:
    response = db_client.get(f"/api/v1/patients/{uuid.uuid4()}/observations/latest")
    assert response.status_code == 404
