"""Dashboard overview aggregation tests (real PostgreSQL)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import DataQualityAssessment
from app.models.enums import (
    AlertPriority,
    AlertStatus,
    AlertType,
    DataReliability,
    ObservationType,
    QualityStatus,
    RiskLevel,
)
from app.services.dashboard import ALERT_TREND_DAYS, build_overview, derive_reliability
from tests.factories import (
    T0,
    make_alert,
    make_dq,
    make_observation,
    make_patient,
    make_risk,
    make_stay,
    minutes,
)

NOW = T0 + minutes(600)
HR = ObservationType.HEART_RATE
SPO2 = ObservationType.OXYGEN_SATURATION
SBP = ObservationType.SYSTOLIC_BLOOD_PRESSURE
DBP = ObservationType.DIASTOLIC_BLOOD_PRESSURE


def overview(session: Session, settings: Settings, now: datetime = NOW) -> dict[str, Any]:
    return build_overview(session, settings, now=now).model_dump(mode="json")


def active_patient(session: Session, name: str, **stay: Any) -> Any:
    patient = make_patient(session, display_identifier=name)
    make_stay(session, patient, **stay)
    return patient


# --- Structure & empty state ---------------------------------------------------------


def test_empty_dashboard(db_client: TestClient) -> None:
    response = db_client.get("/api/v1/dashboard/overview")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "environment",
        "generated_at",
        "data_sources",
        "metrics",
        "risk_distribution",
        "patients",
        "recent_alerts",
        "alert_trends",
        "alert_trend_days",
    }
    assert body["metrics"] == {
        "monitored_patients": 0,
        "elevated_risk": 0,
        "alerts_requiring_review": 0,
        "data_verification_needed": 0,
    }
    assert body["risk_distribution"] == {
        "low": 0,
        "moderate": 0,
        "high": 0,
        "unknown": 0,
        "not_assessed": 0,
    }
    assert body["patients"] == [] and body["recent_alerts"] == [] and body["data_sources"] == []
    # Trend window is always fully populated with zeroes (never fabricated counts).
    assert len(body["alert_trends"]) == body["alert_trend_days"] == ALERT_TREND_DAYS
    assert all(p["total"] == 0 for p in body["alert_trends"])
    assert set(body["alert_trends"][0]["by_type"]) == {t.value for t in AlertType}
    assert datetime.fromisoformat(body["generated_at"]).tzinfo is not None


# --- Metrics & distribution -------------------------------------------------------------


def test_metrics_population_and_distribution_are_consistent(
    db_session: Session, settings: Settings
) -> None:
    high = active_patient(db_session, "SYN-HIGH")
    make_risk(db_session, high, RiskLevel.LOW, assessment_time=T0)
    make_risk(db_session, high, RiskLevel.HIGH, assessment_time=T0 + minutes(5))

    was_high = active_patient(db_session, "SYN-WAS-HIGH")
    make_risk(db_session, was_high, RiskLevel.HIGH, assessment_time=T0)
    make_risk(db_session, was_high, RiskLevel.UNKNOWN, assessment_time=T0 + minutes(5))

    active_patient(db_session, "SYN-NO-RISK")

    moderate = active_patient(db_session, "SYN-MOD")
    make_risk(db_session, moderate, RiskLevel.MODERATE)

    # Discharged patients are not monitored, even with HIGH risk.
    discharged = make_patient(db_session, display_identifier="SYN-DISCHARGED")
    make_stay(db_session, discharged, discharge_time=T0 + minutes(60))
    make_risk(db_session, discharged, RiskLevel.HIGH)

    # Two active stays still count as one monitored patient (latest stay is used).
    double = make_patient(db_session, display_identifier="SYN-DOUBLE")
    make_stay(db_session, double, unit_name="Old", admission_time=T0)
    make_stay(db_session, double, unit_name="New", admission_time=T0 + minutes(100))
    make_risk(db_session, double, RiskLevel.LOW)

    body = overview(db_session, settings)
    metrics, dist = body["metrics"], body["risk_distribution"]
    assert metrics["monitored_patients"] == 5
    assert metrics["elevated_risk"] == 1 == dist["high"]
    assert dist == {"low": 1, "moderate": 1, "high": 1, "unknown": 1, "not_assessed": 1}
    assert sum(dist.values()) == metrics["monitored_patients"] == len(body["patients"])
    row = next(p for p in body["patients"] if p["display_identifier"] == "SYN-DOUBLE")
    assert row["unit_name"] == "New"
    assert "SYN-DISCHARGED" not in {p["display_identifier"] for p in body["patients"]}


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (None, DataReliability.NOT_ASSESSED),
        ({}, DataReliability.NOT_ASSESSED),
        ({"freshness_status": "PASS", "completeness_status": "PASS"}, DataReliability.RELIABLE),
        ({"freshness_status": "FAIL", "completeness_status": "FAIL"}, DataReliability.STALE),
        (
            {"freshness_status": "PASS", "completeness_status": "WARNING"},
            DataReliability.INCOMPLETE,
        ),
        ({"consistency_status": "FAIL"}, DataReliability.UNVERIFIED),
        ({"plausibility_status": "WARNING"}, DataReliability.UNVERIFIED),
    ],
)
def test_derive_reliability_rule(
    statuses: dict[str, str] | None, expected: DataReliability
) -> None:
    if statuses is None:
        assert derive_reliability(None) == expected
        return
    values = {
        "freshness_status": QualityStatus.NOT_ASSESSED,
        "completeness_status": QualityStatus.NOT_ASSESSED,
        "plausibility_status": QualityStatus.NOT_ASSESSED,
        "consistency_status": QualityStatus.NOT_ASSESSED,
        **{k: QualityStatus(v) for k, v in statuses.items()},
    }
    assert derive_reliability(DataQualityAssessment(**values)) == expected


def test_data_verification_uses_latest_assessment(db_session: Session, settings: Settings) -> None:
    fixed = active_patient(db_session, "SYN-FIXED")
    make_dq(db_session, fixed, assessment_time=T0, completeness_status=QualityStatus.FAIL)
    make_dq(
        db_session,
        fixed,
        assessment_time=T0 + minutes(5),
        freshness_status=QualityStatus.PASS,
        completeness_status=QualityStatus.PASS,
    )
    stale = active_patient(db_session, "SYN-STALE")
    make_dq(db_session, stale, freshness_status=QualityStatus.WARNING)
    active_patient(db_session, "SYN-UNASSESSED")

    body = overview(db_session, settings)
    by_name = {p["display_identifier"]: p for p in body["patients"]}
    assert by_name["SYN-FIXED"]["data_reliability"] == "RELIABLE"
    assert by_name["SYN-STALE"]["data_reliability"] == "STALE"
    assert by_name["SYN-UNASSESSED"]["data_reliability"] == "NOT_ASSESSED"
    assert by_name["SYN-UNASSESSED"]["data_quality_assessed_at"] is None
    assert body["metrics"]["data_verification_needed"] == 1


# --- Patient table ----------------------------------------------------------------------


def test_patient_row_latest_vitals_and_missing_values(
    db_session: Session, settings: Settings
) -> None:
    patient = make_patient(db_session, display_identifier="SYN-VITALS")
    stay = make_stay(db_session, patient, unit_name="Synthetic Unit")
    make_observation(db_session, stay, HR, value=70, charted_at=T0)
    make_observation(db_session, stay, HR, value=88, charted_at=T0 + minutes(30))
    make_observation(db_session, stay, SBP, value=120, charted_at=T0 + minutes(20))
    # Recorded after "now": not yet available, must be ignored.
    make_observation(
        db_session, stay, HR, value=150, charted_at=NOW - minutes(1), recorded_at=NOW + minutes(5)
    )
    make_observation(
        db_session, stay, ObservationType.TEMPERATURE, value=37, charted_at=T0 + minutes(40)
    )

    row = overview(db_session, settings)["patients"][0]
    vitals = row["vitals"]
    assert row["unit_name"] == "Synthetic Unit"
    assert vitals["heart_rate"]["value"] == 88
    assert vitals["heart_rate"]["unit"] == "bpm"
    assert vitals["systolic_blood_pressure"]["value"] == 120
    assert vitals["diastolic_blood_pressure"] is None
    assert vitals["oxygen_saturation"] is None
    assert row["risk_level"] is None and row["risk_assessed_at"] is None
    # Latest observation of any available type (temperature at +40 min).
    assert datetime.fromisoformat(row["last_updated_at"]) == T0 + minutes(40)


def test_patient_without_observations(db_session: Session, settings: Settings) -> None:
    active_patient(db_session, "SYN-EMPTY")
    row = overview(db_session, settings)["patients"][0]
    assert row["last_updated_at"] is None
    assert all(v is None for v in row["vitals"].values())


def test_patient_rows_sorted_by_risk(db_session: Session, settings: Settings) -> None:
    for name, level in [
        ("SYN-L", RiskLevel.LOW),
        ("SYN-H", RiskLevel.HIGH),
        ("SYN-M", RiskLevel.MODERATE),
    ]:
        make_risk(db_session, active_patient(db_session, name), level)
    active_patient(db_session, "SYN-N")
    order = [p["display_identifier"] for p in overview(db_session, settings)["patients"]]
    assert order == ["SYN-H", "SYN-M", "SYN-L", "SYN-N"]


# --- Alerts ----------------------------------------------------------------------------


def test_recent_alerts_priority_then_time_and_counts(
    db_session: Session, settings: Settings
) -> None:
    patient = active_patient(db_session, "SYN-ALERTS")
    make_alert(db_session, patient, priority=AlertPriority.LOW, triggered_at=NOW - minutes(1))
    make_alert(db_session, patient, priority=AlertPriority.CRITICAL, triggered_at=NOW - minutes(50))
    make_alert(db_session, patient, priority=AlertPriority.HIGH, triggered_at=NOW - minutes(30))
    make_alert(db_session, patient, priority=AlertPriority.HIGH, triggered_at=NOW - minutes(10))
    make_alert(
        db_session,
        patient,
        priority=AlertPriority.MEDIUM,
        status=AlertStatus.ACKNOWLEDGED,
        triggered_at=NOW - minutes(5),
        acknowledged_at=NOW - minutes(4),
    )
    make_alert(
        db_session,
        patient,
        priority=AlertPriority.CRITICAL,
        status=AlertStatus.RESOLVED,
        triggered_at=NOW - minutes(3),
        resolved_at=NOW - minutes(2),
    )

    body = overview(db_session, settings)
    alerts = body["recent_alerts"]
    assert [(a["priority"], a["status"]) for a in alerts] == [
        ("CRITICAL", "NEW"),
        ("HIGH", "NEW"),
        ("HIGH", "NEW"),
        ("MEDIUM", "ACKNOWLEDGED"),
        ("LOW", "NEW"),
    ]
    # Within a priority, newest first.
    assert alerts[1]["triggered_at"] > alerts[2]["triggered_at"]
    assert alerts[0]["patient_display_identifier"] == "SYN-ALERTS"
    # Only NEW alerts count as "requiring review".
    assert body["metrics"]["alerts_requiring_review"] == 4


def test_alert_trends_bucket_by_utc_day(db_session: Session, settings: Settings) -> None:
    patient = active_patient(db_session, "SYN-TREND")
    now = datetime(2030, 3, 10, 12, 0, tzinfo=UTC)
    make_alert(
        db_session,
        patient,
        alert_type=AlertType.URGENT_CLINICAL_REVIEW,
        triggered_at=now - timedelta(hours=1),
    )
    make_alert(
        db_session,
        patient,
        alert_type=AlertType.INFORMATIONAL,
        triggered_at=now - timedelta(hours=2),
    )
    make_alert(
        db_session,
        patient,
        alert_type=AlertType.MEASUREMENT_VERIFICATION,
        triggered_at=now - timedelta(days=2),
    )
    make_alert(db_session, patient, triggered_at=now - timedelta(days=30))  # outside window
    make_alert(db_session, patient, triggered_at=now + timedelta(hours=1))  # future: excluded

    trends = overview(db_session, settings, now=now)["alert_trends"]
    assert [p["day"] for p in trends][-1] == "2030-03-10"
    assert trends[0]["day"] == "2030-03-04"
    today, two_days_ago = trends[-1], trends[-3]
    assert today["total"] == 2
    assert today["by_type"]["URGENT_CLINICAL_REVIEW"] == 1
    assert today["by_type"]["INFORMATIONAL"] == 1
    assert two_days_ago["by_type"]["MEASUREMENT_VERIFICATION"] == 1
    assert sum(p["total"] for p in trends) == 3


# --- Efficiency ------------------------------------------------------------------------


@contextmanager
def count_queries(session: Session) -> Iterator[list[str]]:
    statements: list[str] = []
    engine = session.get_bind()

    def _before(*args: Any) -> None:
        statements.append(args[2])

    event.listen(engine, "before_cursor_execute", _before)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", _before)


def _add_full_patient(session: Session, name: str) -> None:
    patient = make_patient(session, display_identifier=name)
    stay = make_stay(session, patient)
    for obs_type in (HR, SPO2, SBP, DBP):
        make_observation(session, stay, obs_type, value=1, charted_at=T0)
    make_risk(session, patient, RiskLevel.LOW)
    make_dq(session, patient)
    make_alert(session, patient, triggered_at=T0)


def test_query_count_does_not_grow_with_patients(db_session: Session, settings: Settings) -> None:
    for i in range(2):
        _add_full_patient(db_session, f"SYN-Q{i}")
    with count_queries(db_session) as small:
        build_overview(db_session, settings, now=NOW)
    for i in range(2, 8):
        _add_full_patient(db_session, f"SYN-Q{i}")
    with count_queries(db_session) as large:
        build_overview(db_session, settings, now=NOW)
    assert len(small) == len(large) <= 10


def test_simulated_alerts_never_enter_overview_statistics(
    db_session: Session, settings: Settings
) -> None:
    """Virtual Hospital alerts have their own labelled views (Task 14 fix: also the trend)."""
    from app.models.enums import SourceDataset

    seed = active_patient(db_session, "SYN-A")
    sim = make_patient(db_session, source_dataset=SourceDataset.VIRTUAL_HOSPITAL)
    make_alert(db_session, seed, triggered_at=NOW - minutes(30))
    for _ in range(3):
        make_alert(
            db_session,
            sim,
            triggered_at=NOW - minutes(30),
            source_dataset=SourceDataset.VIRTUAL_HOSPITAL,
        )
    body = overview(db_session, settings)
    assert sum(p["total"] for p in body["alert_trends"]) == 1
    assert body["metrics"]["alerts_requiring_review"] == 1
    assert len(body["recent_alerts"]) == 1
