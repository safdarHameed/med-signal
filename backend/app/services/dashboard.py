"""Dashboard overview aggregation.

All Overview numbers are computed here from stored records, in a fixed number of
queries regardless of patient count (no N+1). This module aggregates; it does not
assess clinical risk or data quality.

Population: the **monitored population** is every patient with an active ICU stay
(``discharge_time IS NULL``). Patient-level metrics, the risk distribution and the
patient table all use this same population so their numbers agree.

Virtual Hospital stays (``source_dataset = VIRTUAL_HOSPITAL``) are excluded: they are a
simulated FHIR feed with its own clearly labelled view (/virtual-hospital) and must not
be counted as monitored patients.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Date, case, cast, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Alert, DataQualityAssessment, IcuStay, Observation, Patient, RiskAssessment
from app.models.enums import (
    AlertPriority,
    AlertStatus,
    AlertType,
    DataReliability,
    ObservationType,
    QualityStatus,
    RiskLevel,
    SourceDataset,
)
from app.schemas.dashboard import (
    AlertTrendPoint,
    DashboardAlert,
    DashboardMetrics,
    DashboardOverview,
    MonitoredPatientRow,
    PatientVitals,
    RiskDistribution,
    VitalReading,
)

ALERT_TREND_DAYS = 7
RECENT_ALERT_LIMIT = 10
OPEN_ALERT_STATUSES = (AlertStatus.NEW, AlertStatus.ACKNOWLEDGED)
DASHBOARD_VITALS = (
    ObservationType.HEART_RATE,
    ObservationType.OXYGEN_SATURATION,
    ObservationType.SYSTOLIC_BLOOD_PRESSURE,
    ObservationType.DIASTOLIC_BLOOD_PRESSURE,
)
NEEDS_VERIFICATION = frozenset(
    {DataReliability.STALE, DataReliability.INCOMPLETE, DataReliability.UNVERIFIED}
)
_RISK_ORDER = {RiskLevel.HIGH: 0, RiskLevel.MODERATE: 1, RiskLevel.LOW: 2, RiskLevel.UNKNOWN: 3}
_NOT_PASSING = (QualityStatus.WARNING, QualityStatus.FAIL)


def derive_reliability(assessment: DataQualityAssessment | None) -> DataReliability:
    """Map the latest stored data-quality assessment to one dashboard label.

    Rule (first match wins):
      1. No assessment, or every dimension NOT_ASSESSED -> NOT_ASSESSED
      2. freshness WARNING/FAIL                         -> STALE
      3. completeness WARNING/FAIL                      -> INCOMPLETE
      4. plausibility or consistency WARNING/FAIL       -> UNVERIFIED
      5. otherwise (assessed dimensions all PASS)       -> RELIABLE

    The statuses themselves come from the (future) data-quality module; no
    thresholds are applied here.
    """
    if assessment is None:
        return DataReliability.NOT_ASSESSED
    dims = (
        assessment.freshness_status,
        assessment.completeness_status,
        assessment.plausibility_status,
        assessment.consistency_status,
    )
    if all(d == QualityStatus.NOT_ASSESSED for d in dims):
        return DataReliability.NOT_ASSESSED
    if assessment.freshness_status in _NOT_PASSING:
        return DataReliability.STALE
    if assessment.completeness_status in _NOT_PASSING:
        return DataReliability.INCOMPLETE
    if (
        assessment.plausibility_status in _NOT_PASSING
        or assessment.consistency_status in _NOT_PASSING
    ):
        return DataReliability.UNVERIFIED
    return DataReliability.RELIABLE


# --- Queries (each runs once per request) ----------------------------------------------


# Virtual Hospital alerts live in their own labelled views, never in Overview statistics.
SIMULATED_FEED = SourceDataset.VIRTUAL_HOSPITAL


def _monitored_stays(session: Session) -> Sequence[tuple[IcuStay, Patient]]:
    """Most recent active stay per patient (one row per monitored patient)."""
    stmt = (
        select(IcuStay, Patient)
        .join(Patient, Patient.id == IcuStay.patient_id)
        .where(
            IcuStay.discharge_time.is_(None),
            IcuStay.source_dataset != SourceDataset.VIRTUAL_HOSPITAL,
        )
        .distinct(IcuStay.patient_id)
        .order_by(IcuStay.patient_id, IcuStay.admission_time.desc(), IcuStay.id)
    )
    return [(stay, patient) for stay, patient in session.execute(stmt).tuples()]


def _latest_risk(session: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, RiskAssessment]:
    stmt = (
        select(RiskAssessment)
        .where(RiskAssessment.patient_id.in_(ids))
        .distinct(RiskAssessment.patient_id)
        .order_by(
            RiskAssessment.patient_id,
            RiskAssessment.assessment_time.desc(),
            RiskAssessment.created_at.desc(),
        )
    )
    return {r.patient_id: r for r in session.scalars(stmt)}


def _latest_dq(session: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, DataQualityAssessment]:
    stmt = (
        select(DataQualityAssessment)
        .where(DataQualityAssessment.patient_id.in_(ids))
        .distinct(DataQualityAssessment.patient_id)
        .order_by(
            DataQualityAssessment.patient_id,
            DataQualityAssessment.assessment_time.desc(),
            DataQualityAssessment.created_at.desc(),
        )
    )
    return {a.patient_id: a for a in session.scalars(stmt)}


def _latest_observations(
    session: Session, ids: list[uuid.UUID], as_of: datetime
) -> dict[uuid.UUID, dict[ObservationType, Observation]]:
    """Latest available observation per (patient, type), any type."""
    available_at = Observation.available_at_expression()
    stmt = (
        select(Observation)
        .where(Observation.patient_id.in_(ids), available_at <= as_of)
        .distinct(Observation.patient_id, Observation.observation_type)
        .order_by(
            Observation.patient_id,
            Observation.observation_type,
            Observation.charted_at.desc(),
            Observation.recorded_at.desc().nulls_last(),
            Observation.id,
        )
    )
    result: dict[uuid.UUID, dict[ObservationType, Observation]] = defaultdict(dict)
    for obs in session.scalars(stmt):
        result[obs.patient_id][obs.observation_type] = obs
    return result


def _data_sources(session: Session, ids: list[uuid.UUID]) -> list[str]:
    stmt = (
        select(Observation.source)
        .where(Observation.patient_id.in_(ids))
        .distinct()
        .order_by(Observation.source)
    )
    return list(session.scalars(stmt))


def _count_new_alerts(session: Session) -> int:
    stmt = (
        select(func.count())
        .select_from(Alert)
        .where(Alert.status == AlertStatus.NEW, Alert.source_dataset != SIMULATED_FEED)
    )
    return session.scalar(stmt) or 0


def _recent_alerts(session: Session) -> Sequence[tuple[Alert, str]]:
    priority_rank = case(
        {
            AlertPriority.CRITICAL.value: 0,
            AlertPriority.HIGH.value: 1,
            AlertPriority.MEDIUM.value: 2,
            AlertPriority.LOW.value: 3,
        },
        value=Alert.priority,
        else_=4,
    )
    stmt = (
        select(Alert, Patient.display_identifier)
        .join(Patient, Patient.id == Alert.patient_id)
        .where(Alert.status.in_(OPEN_ALERT_STATUSES), Alert.source_dataset != SIMULATED_FEED)
        .order_by(priority_rank, Alert.triggered_at.desc(), Alert.id)
        .limit(RECENT_ALERT_LIMIT)
    )
    return [(alert, display) for alert, display in session.execute(stmt).tuples()]


def _alert_trends(session: Session, now: datetime) -> list[AlertTrendPoint]:
    """Alerts triggered per UTC day over the last ALERT_TREND_DAYS days (incl. today)."""
    today = now.astimezone(UTC).date()
    days = [today - timedelta(days=offset) for offset in range(ALERT_TREND_DAYS - 1, -1, -1)]
    window_start = datetime.combine(days[0], datetime.min.time(), tzinfo=UTC)

    utc_day = cast(func.timezone("UTC", Alert.triggered_at), Date)
    stmt = (
        select(utc_day, Alert.alert_type, func.count())
        .where(
            Alert.triggered_at >= window_start,
            Alert.triggered_at <= now,
            Alert.source_dataset != SIMULATED_FEED,
        )
        .group_by(utc_day, Alert.alert_type)
    )
    counts: dict[date, dict[AlertType, int]] = defaultdict(dict)
    for day, alert_type, n in session.execute(stmt).tuples():
        counts[day][AlertType(alert_type)] = n

    points = []
    for day in days:
        by_type = {t: counts[day].get(t, 0) for t in AlertType}
        points.append(AlertTrendPoint(day=day, total=sum(by_type.values()), by_type=by_type))
    return points


# --- Assembly --------------------------------------------------------------------------


def _reading(obs: Observation | None) -> VitalReading | None:
    if obs is None:
        return None
    return VitalReading(value=obs.numeric_value, unit=obs.unit, charted_at=obs.charted_at)


def _last_updated(observations: Iterable[Observation]) -> datetime | None:
    return max((o.charted_at for o in observations), default=None)


def build_overview(
    session: Session, settings: Settings, *, now: datetime | None = None
) -> DashboardOverview:
    now = now or datetime.now(UTC)
    stays = _monitored_stays(session)
    ids = [patient.id for _, patient in stays]

    risks = _latest_risk(session, ids) if ids else {}
    dqs = _latest_dq(session, ids) if ids else {}
    observations = _latest_observations(session, ids, now) if ids else {}

    rows: list[MonitoredPatientRow] = []
    for stay, patient in stays:
        risk = risks.get(patient.id)
        dq = dqs.get(patient.id)
        latest = observations.get(patient.id, {})
        rows.append(
            MonitoredPatientRow(
                patient_id=patient.id,
                display_identifier=patient.display_identifier,
                icu_stay_id=stay.id,
                unit_name=stay.unit_name,
                risk_level=risk.risk_level if risk else None,
                risk_assessed_at=risk.assessment_time if risk else None,
                vitals=PatientVitals(
                    heart_rate=_reading(latest.get(ObservationType.HEART_RATE)),
                    oxygen_saturation=_reading(latest.get(ObservationType.OXYGEN_SATURATION)),
                    systolic_blood_pressure=_reading(
                        latest.get(ObservationType.SYSTOLIC_BLOOD_PRESSURE)
                    ),
                    diastolic_blood_pressure=_reading(
                        latest.get(ObservationType.DIASTOLIC_BLOOD_PRESSURE)
                    ),
                ),
                data_reliability=derive_reliability(dq),
                data_quality_assessed_at=dq.assessment_time if dq else None,
                last_updated_at=_last_updated(latest.values()),
            )
        )

    # Highest risk first (not assessed last), then most recently updated, then identifier.
    rows.sort(
        key=lambda r: (
            _RISK_ORDER.get(r.risk_level, 4) if r.risk_level else 5,
            -(r.last_updated_at.timestamp() if r.last_updated_at else float("-inf")),
            r.display_identifier,
        )
    )

    levels = [r.risk_level for r in rows]
    distribution = RiskDistribution(
        low=levels.count(RiskLevel.LOW),
        moderate=levels.count(RiskLevel.MODERATE),
        high=levels.count(RiskLevel.HIGH),
        unknown=levels.count(RiskLevel.UNKNOWN),
        not_assessed=levels.count(None),
    )
    metrics = DashboardMetrics(
        monitored_patients=len(rows),
        elevated_risk=distribution.high,
        alerts_requiring_review=_count_new_alerts(session),
        data_verification_needed=sum(r.data_reliability in NEEDS_VERIFICATION for r in rows),
    )
    recent = [
        DashboardAlert(
            id=alert.id,
            patient_id=alert.patient_id,
            patient_display_identifier=display,
            alert_type=alert.alert_type,
            priority=alert.priority,
            status=alert.status,
            title=alert.title,
            description=alert.description,
            triggered_at=alert.triggered_at,
        )
        for alert, display in _recent_alerts(session)
    ]

    return DashboardOverview(
        environment=settings.environment,
        generated_at=now,
        data_sources=_data_sources(session, ids) if ids else [],
        metrics=metrics,
        risk_distribution=distribution,
        patients=rows,
        recent_alerts=recent,
        alert_trends=_alert_trends(session, now),
        alert_trend_days=ALERT_TREND_DAYS,
    )
