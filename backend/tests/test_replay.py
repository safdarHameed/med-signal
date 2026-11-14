"""Historical replay tests on a small SYNTHETIC stay with crafted edge cases.

Timeline (elapsed from admission T0; discharge at 10 h = 36,000 s):
  pre-admission HR charted -30 min, recorded -20 min        -> visible from t=0
  HR charted 1 h, recorded 1 h 05                            -> available 3,900
  SBP NON_INVASIVE + SBP ARTERIAL charted 1 h, recorded 1 h  -> available 3,600 (both kept)
  HR charted 2 h, recorded 1 h 55 (inverted)                 -> available 7,200
  RR charted 3 h, recorded NULL (fallback)                   -> available 10,800
  two RR charted 4 h, recorded 4 h (tie)                     -> deterministic order
  HR charted 9 h 59, recorded 10 h 30                        -> available after discharge
  HR charted 11 h (after discharge)                          -> never in a snapshot
  Norepinephrine group L1: 2-3 h (rec 2 h 05), 3-5 h (rec 2 h 58, inverted)
  Phenylephrine group L2: start 4 h, no end, recorded NULL   -> available 14,400
"""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import IcuStay, Observation, Patient, TreatmentEvent
from app.models.enums import MeasurementMethod, ObservationType, SourceDataset
from tests.factories import T0, make_observation, make_patient, make_stay

H = 3600
DURATION = 10 * H
HR, RR, SBP = (
    ObservationType.HEART_RATE,
    ObservationType.RESPIRATORY_RATE,
    ObservationType.SYSTOLIC_BLOOD_PRESSURE,
)


def at(seconds: float) -> Any:
    return T0 + timedelta(seconds=seconds)


def _segment(
    session: Session,
    stay: IcuStay,
    row: str,
    med: str,
    link: str,
    start: float,
    end: float | None,
    recorded: float | None,
    rate: float,
) -> TreatmentEvent:
    seg = TreatmentEvent(
        patient_id=stay.patient_id,
        icu_stay_id=stay.id,
        source_dataset=SourceDataset.SYNTHETIC_DEMO,
        source_table="synthetic",
        source_row_identifier=row,
        source_item_identifier="0",
        source_link_order_identifier=link,
        medication_name=med,
        status="FinishedRunning",
        administration_category="Continuous Med",
        start_time=at(start),
        end_time=None if end is None else at(end),
        recorded_at=None if recorded is None else at(recorded),
        original_rate=rate,
        original_unit="mcg/kg/min",
        original_amount=1.0,
        original_amount_unit="mg",
    )
    session.add(seg)
    session.flush()
    return seg


@pytest.fixture
def stay(db_session: Session) -> IcuStay:
    patient = make_patient(db_session, display_identifier="SYN-REPLAY")
    stay = make_stay(
        db_session,
        patient,
        admission_time=T0,
        discharge_time=at(DURATION),
        unit_name="Synthetic Replay Unit",
    )

    def obs(
        kind: ObservationType,
        charted: float,
        recorded: float | None,
        value: float,
        method: MeasurementMethod = MeasurementMethod.UNKNOWN,
    ) -> Observation:
        return make_observation(
            db_session,
            stay,
            kind,
            value=value,
            charted_at=at(charted),
            recorded_at=None if recorded is None else at(recorded),
            measurement_method=method,
        )

    obs(HR, -30 * 60, -20 * 60, 70)
    obs(HR, H, H + 300, 80)
    obs(SBP, H, H, 120, MeasurementMethod.NON_INVASIVE)
    obs(SBP, H, H, 118, MeasurementMethod.ARTERIAL)
    obs(HR, 2 * H, 2 * H - 300, 90)
    obs(RR, 3 * H, None, 18)
    obs(RR, 4 * H, 4 * H, 20)
    obs(RR, 4 * H, 4 * H, 21)
    obs(HR, 10 * H - 60, 10 * H + 1800, 95)
    obs(HR, 11 * H, 11 * H, 99)
    _segment(db_session, stay, "1", "Norepinephrine", "L1", 2 * H, 3 * H, 2 * H + 300, 0.05)
    _segment(db_session, stay, "2", "Norepinephrine", "L1", 3 * H, 5 * H, 3 * H - 120, 0.10)
    _segment(db_session, stay, "3", "Phenylephrine", "L2", 4 * H, None, None, 0.5)
    return stay


def snap(client: TestClient, stay: IcuStay, t: int, **params: Any) -> dict[str, Any]:
    r = client.get(f"/api/v1/replay/stays/{stay.id}/snapshot", params={"t": t, **params})
    assert r.status_code == 200, r.text
    return dict(r.json())


def latest(s: dict[str, Any]) -> dict[tuple[str, str], float]:
    return {
        (v["observation_type"], v["measurement_method"]): v["observation"]["value"]
        for v in s["latest"]
    }


# --- Metadata & stays ------------------------------------------------------------------


def test_metadata_boundaries_and_out_of_stay_counts(db_client: TestClient, stay: IcuStay) -> None:
    meta = db_client.get(f"/api/v1/replay/stays/{stay.id}").json()
    assert meta["duration_seconds"] == DURATION
    assert meta["observation_count"] == 10 and meta["treatment_segment_count"] == 3
    assert meta["out_of_stay"] == {
        "observations_charted_before_admission": 1,
        "observations_charted_after_discharge": 1,
        "observations_available_after_discharge": 2,
        "treatments_started_before_admission": 0,
        "treatments_available_after_discharge": 0,
    }
    assert meta["medications"] == ["Norepinephrine", "Phenylephrine"]
    assert len(meta["availability_density"]) == DURATION // H + 1
    density_total = sum(b["observations"] for b in meta["availability_density"])
    assert density_total == 8  # all except the two available after discharge
    series = {(s["observation_type"], s["measurement_method"]) for s in meta["series"]}
    assert ("SYSTOLIC_BLOOD_PRESSURE", "ARTERIAL") in series
    assert ("SYSTOLIC_BLOOD_PRESSURE", "NON_INVASIVE") in series


def test_list_stays_only_completed_with_filters(
    db_client: TestClient, db_session: Session, stay: IcuStay
) -> None:
    make_stay(db_session, make_patient(db_session, display_identifier="SYN-ACTIVE"))  # active
    body = db_client.get("/api/v1/replay/stays", params={"page_size": 1}).json()
    assert body["total"] == 1 and body["items"][0]["stay_label"] == stay.admission_identifier
    assert body["items"][0]["observation_count"] == 10
    mimic = db_client.get("/api/v1/replay/stays", params={"source_dataset": "MIMIC_IV_DEMO"})
    assert mimic.json()["total"] == 0
    assert db_client.get("/api/v1/replay/stays", params={"page_size": 101}).status_code == 422


# --- Availability ----------------------------------------------------------------------


def test_snapshot_at_admission_includes_only_pre_admission_available(
    db_client: TestClient, stay: IcuStay
) -> None:
    s = snap(db_client, stay, 0)
    assert s["available_observation_count"] == 1
    pre = s["latest"][0]["observation"]
    assert pre["stay_position"] == "BEFORE_ADMISSION"
    assert pre["charted_elapsed_seconds"] == -1800  # original time preserved (negative)
    assert pre["available_elapsed_seconds"] == 0  # visible from the start, never before
    assert s["treatments"]["active"] == [] and s["treatments"]["segments"] == []


def test_observation_availability_boundaries(db_client: TestClient, stay: IcuStay) -> None:
    assert latest(snap(db_client, stay, 3899))[("HEART_RATE", "UNKNOWN")] == 70
    assert latest(snap(db_client, stay, 3900))[("HEART_RATE", "UNKNOWN")] == 80
    # Inverted: recorded 1 h 55 but charted 2 h -> available at 2 h, not earlier.
    assert latest(snap(db_client, stay, 7199))[("HEART_RATE", "UNKNOWN")] == 80
    s = snap(db_client, stay, 7200)
    hr = next(v["observation"] for v in s["latest"] if v["observation_type"] == "HEART_RATE")
    assert hr["value"] == 90
    assert hr["recorded_elapsed_seconds"] == 7200 - 300  # original recorded time unchanged
    assert hr["available_elapsed_seconds"] == 7200
    # Missing recorded time falls back to charted time.
    assert ("RESPIRATORY_RATE", "UNKNOWN") not in latest(snap(db_client, stay, 10799))
    assert latest(snap(db_client, stay, 10800))[("RESPIRATORY_RATE", "UNKNOWN")] == 18


def test_measurement_methods_are_not_merged(db_client: TestClient, stay: IcuStay) -> None:
    values = latest(snap(db_client, stay, 3600))
    assert values[("SYSTOLIC_BLOOD_PRESSURE", "NON_INVASIVE")] == 120
    assert values[("SYSTOLIC_BLOOD_PRESSURE", "ARTERIAL")] == 118


def test_future_data_never_leaks(db_client: TestClient, stay: IcuStay) -> None:
    previous = -1
    for t in range(0, DURATION + 1, 1800):
        s = snap(db_client, stay, t, since=max(0, t - 1800))
        assert s["available_observation_count"] >= previous
        previous = s["available_observation_count"]
        for v in s["latest"]:
            assert v["observation"]["available_elapsed_seconds"] <= t
        for o in s["new_observations"]:
            assert max(0, t - 1800) < o["available_elapsed_seconds"] <= t or t == 0
        for seg in s["treatments"]["segments"]:
            assert seg["available_elapsed_seconds"] <= t
            if seg["end_elapsed_seconds"] is not None:
                assert seg["end_elapsed_seconds"] <= t
    # At discharge: everything except the two records available after discharge.
    end = snap(db_client, stay, DURATION)
    assert end["is_end"] and end["available_observation_count"] == 8


def test_new_observations_window(db_client: TestClient, stay: IcuStay) -> None:
    s = snap(db_client, stay, 3900, since=3599)
    assert s["new_observation_count"] == 3  # two SBP at 3600 + HR at 3900
    assert [o["available_elapsed_seconds"] for o in s["new_observations"]] == [3600, 3600, 3900]
    assert snap(db_client, stay, 3900)["new_observations"] == []  # no 'since' -> no delta


# --- Treatments ------------------------------------------------------------------------


def test_treatment_availability_and_masking(db_client: TestClient, stay: IcuStay) -> None:
    # Segment 1 starts at 2 h but is recorded at 2 h 05.
    assert snap(db_client, stay, 2 * H + 299)["treatments"]["segments"] == []
    s = snap(db_client, stay, 2 * H + 300)
    (active,) = s["treatments"]["active"]
    assert active["rate"] == 0.05 and active["ongoing"] is True
    # Future knowledge (end time, final status, total amount) is hidden while running.
    assert active["end_elapsed_seconds"] is None and active["status"] is None
    assert active["amount"] is None
    # Segment 2 recorded before its start (inverted) -> available at its start (3 h).
    assert len(snap(db_client, stay, 3 * H - 1)["treatments"]["segments"]) == 1
    s3 = snap(db_client, stay, 3 * H)
    by_rate = {seg["rate"]: seg for seg in s3["treatments"]["segments"]}
    assert by_rate[0.05]["ongoing"] is False and by_rate[0.05]["end_elapsed_seconds"] == 3 * H
    assert by_rate[0.10]["ongoing"] is True
    # Rate change: same order group, not a new course.
    assert by_rate[0.05]["order_group"] == by_rate[0.10]["order_group"] == 1


def test_open_segment_without_recorded_time(db_client: TestClient, stay: IcuStay) -> None:
    assert all(
        a["medication_name"] != "Phenylephrine"
        for a in snap(db_client, stay, 4 * H - 1)["treatments"]["active"]
    )
    s = snap(db_client, stay, 4 * H)
    phenyl = next(a for a in s["treatments"]["active"] if a["medication_name"] == "Phenylephrine")
    assert phenyl["order_group"] == 2 and phenyl["end_elapsed_seconds"] is None
    end = snap(db_client, stay, DURATION)
    assert [a["medication_name"] for a in end["treatments"]["active"]] == ["Phenylephrine"]


# --- Determinism & events -------------------------------------------------------------


def test_snapshots_and_events_are_deterministic(db_client: TestClient, stay: IcuStay) -> None:
    assert snap(db_client, stay, 20000, since=0) == snap(db_client, stay, 20000, since=0)
    url = f"/api/v1/replay/stays/{stay.id}/events"
    first = db_client.get(url, params={"page_size": 100}).json()
    assert first == db_client.get(url, params={"page_size": 100}).json()
    times = [e["available_elapsed_seconds"] for e in first["items"]]
    assert times == sorted(times)
    tie = [
        e["observation"]["value"]
        for e in first["items"]
        if e["kind"] == "observation"
        and e["available_elapsed_seconds"] == 4 * H
        and e["observation"]["observation_type"] == "RESPIRATORY_RATE"
    ]
    assert len(tie) == 2  # same timestamp: stable, id-based order across calls
    # Latest for a tie is also stable.
    assert latest(snap(db_client, stay, 4 * H)) == latest(snap(db_client, stay, 4 * H))


def test_events_pagination_scopes_and_kinds(db_client: TestClient, stay: IcuStay) -> None:
    url = f"/api/v1/replay/stays/{stay.id}/events"
    page1 = db_client.get(url, params={"page_size": 4}).json()
    page2 = db_client.get(url, params={"page_size": 4, "page": 2}).json()
    assert page1["total"] == 11 and page1["total_pages"] == 3  # 8 obs + 3 segments
    ids = {
        (e["observation"] or e["treatment_segment"])["id"] for e in page1["items"] + page2["items"]
    }
    assert len(ids) == 8
    only_trt = db_client.get(url, params={"kind": "treatment_segment"}).json()
    assert only_trt["total"] == 3
    window = db_client.get(url, params={"from_t": 3600, "to_t": 3600}).json()
    assert window["total"] == 2
    after = db_client.get(url, params={"scope": "after_discharge"}).json()
    assert after["total"] == 2
    positions = sorted(e["observation"]["stay_position"] for e in after["items"])
    assert positions == ["AFTER_DISCHARGE", "WITHIN_STAY"]
    # A segment running at the window end is masked relative to to_t.
    masked = db_client.get(url, params={"kind": "treatment_segment", "to_t": 3 * H}).json()
    seg2 = next(
        e["treatment_segment"] for e in masked["items"] if e["treatment_segment"]["rate"] == 0.10
    )
    assert seg2["ongoing"] and seg2["end_elapsed_seconds"] is None


# --- Validation ------------------------------------------------------------------------


def test_validation_errors(db_client: TestClient, db_session: Session, stay: IcuStay) -> None:
    base = f"/api/v1/replay/stays/{stay.id}"
    cases: list[tuple[str, dict[str, Any], int]] = [
        (f"{base}/snapshot", {"t": -1}, 422),
        (f"{base}/snapshot", {"t": DURATION + 1}, 422),
        (f"{base}/snapshot", {"t": 100, "since": 200}, 422),
        (f"{base}/snapshot", {}, 422),  # t is required
        (f"{base}/snapshot", {"t": "abc"}, 422),
        (f"{base}/events", {"from_t": 500, "to_t": 100}, 422),
        (f"{base}/events", {"scope": "everything"}, 422),
        (base, {"patient_id": "00000000-0000-0000-0000-000000000000"}, 404),
        ("/api/v1/replay/stays/00000000-0000-0000-0000-000000000000", {}, 404),
        ("/api/v1/replay/stays/not-a-uuid", {}, 422),
    ]
    for url, params, code in cases:
        response = db_client.get(url, params=params)
        assert response.status_code == code, (url, params, response.text)
        assert "error" in response.json()
    assert db_client.get(base, params={"patient_id": str(stay.patient_id)}).status_code == 200
    active = make_stay(db_session, db_session.get(Patient, stay.patient_id))  # type: ignore[arg-type]
    assert db_client.get(f"/api/v1/replay/stays/{active.id}").status_code == 409


def test_responses_contain_no_calendar_dates_or_source_ids(
    db_client: TestClient, stay: IcuStay
) -> None:
    texts = [
        db_client.get(f"/api/v1/replay/stays/{stay.id}").text,
        db_client.get(
            f"/api/v1/replay/stays/{stay.id}/snapshot", params={"t": DURATION, "since": 0}
        ).text,
        db_client.get(
            f"/api/v1/replay/stays/{stay.id}/events", params={"scope": "after_discharge"}
        ).text,
    ]
    for text in texts:
        assert str(T0.year) not in text  # no (shifted) calendar dates
        assert "source_row_identifier" not in text and "L1" not in text  # no raw source keys


def test_snapshot_query_count_is_constant(db_session: Session, stay: IcuStay) -> None:
    from app.replay.service import get_snapshot
    from tests.test_dashboard import count_queries

    with count_queries(db_session) as small:
        get_snapshot(db_session, stay.id, DURATION, since=0)
    for i in range(200):  # many more observations and segments in the same stay
        make_observation(db_session, stay, HR, value=60 + i % 40, charted_at=at(60 * i))
    for i in range(30):
        _segment(
            db_session,
            stay,
            f"x{i}",
            "Norepinephrine",
            f"G{i}",
            600 * i,
            600 * i + 300,
            600 * i,
            0.01,
        )
    with count_queries(db_session) as large:
        get_snapshot(db_session, stay.id, DURATION, since=0)
    # Constant regardless of stay size (includes the two data-quality loader queries).
    assert len(small) == len(large) <= 14
