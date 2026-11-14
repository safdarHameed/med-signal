"""Seed the development database with SYNTHETIC demonstration data.

Usage (from backend/, venv active):

    python -m app.devtools.seed            # create demo records if absent (idempotent)
    python -m app.devtools.seed --reset    # delete ONLY seed-owned records, then re-create
    python -m app.devtools.seed --clear    # delete ONLY seed-owned records (empty-state demo)

Docker:

    docker compose exec backend python -m app.devtools.seed

Everything created here is fictional:
  * patient identifiers start with ``SYN-DEMO-`` (display ``DEMO-NNN``),
  * observation ``source`` is ``synthetic-demo``,
  * assessment ``method_name`` / ``model_name`` is ``synthetic-demo-seed``.

Values are illustrative, hand-written examples. They are not derived from MIMIC-IV or
any clinical dataset, and the risk/quality labels are assigned by hand, not computed.
Timestamps are relative to the moment of seeding; use ``--reset`` to refresh them.
"""

import argparse
import logging
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_sessionmaker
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
    AlertCategory,
    AlertEventType,
    AlertPriority,
    AlertStatus,
    AlertType,
    ObservationType,
    QualityStatus,
    RiskLevel,
    SourceDataset,
)

logger = logging.getLogger("medsignal.seed")

SEED_PREFIX = "SYN-DEMO-"
SOURCE = "synthetic-demo"
METHOD = "synthetic-demo-seed"
METHOD_VERSION = "illustrative-v0"
NOTE = "Synthetic demonstration record. Illustrative only; not clinically validated."

OT = ObservationType
UNITS = {
    OT.HEART_RATE: "bpm",
    OT.RESPIRATORY_RATE: "breaths/min",
    OT.OXYGEN_SATURATION: "%",
    OT.SYSTOLIC_BLOOD_PRESSURE: "mmHg",
    OT.DIASTOLIC_BLOOD_PRESSURE: "mmHg",
    OT.MEAN_ARTERIAL_PRESSURE: "mmHg",
    OT.TEMPERATURE: "°C",
}


class SeedError(RuntimeError):
    pass


@dataclass
class SeedResult:
    created: bool
    reset_patients: int = 0
    counts: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class PatientSpec:
    """Hand-written illustrative scenario for one synthetic patient."""

    number: int
    unit: str
    admitted_hours_ago: float
    # Illustrative starting values and per-step drift (per 30-minute step).
    vitals: dict[ObservationType, tuple[float, float]]
    # Minutes before "now" of the most recent observation set.
    last_set_minutes_ago: int
    steps: int = 8
    # Types that stop being recorded after this many steps (incomplete data examples).
    stop_after: dict[ObservationType, int] = field(default_factory=dict)
    risk: tuple[RiskLevel, RiskLevel] | None = None  # (earlier, latest)
    dq_latest: dict[str, QualityStatus] | None = None  # None = no assessments
    dq_findings: tuple[str, ...] = ()
    discharged: bool = False

    @property
    def display(self) -> str:
        return f"DEMO-{self.number:03d}"

    @property
    def identifier(self) -> str:
        return f"{SEED_PREFIX}SUBJ-{self.number:03d}"


def legacy_category(alert_type: AlertType) -> AlertCategory | None:
    """Same mapping as the Phase 11 migration backfill (INFORMATIONAL: uncategorised)."""
    return {
        AlertType.URGENT_CLINICAL_REVIEW: AlertCategory.CLINICAL_OBSERVATION,
        AlertType.MEASUREMENT_VERIFICATION: AlertCategory.DATA_VERIFICATION,
        AlertType.OBSERVATION_UPDATE_REQUIRED: AlertCategory.DATA_VERIFICATION,
    }.get(alert_type)


def _vitals(
    hr: tuple[float, float],
    rr: tuple[float, float],
    spo2: tuple[float, float] | None,
    sbp: tuple[float, float],
    dbp: tuple[float, float],
    temp: tuple[float, float],
) -> dict[ObservationType, tuple[float, float]]:
    v = {
        OT.HEART_RATE: hr,
        OT.RESPIRATORY_RATE: rr,
        OT.SYSTOLIC_BLOOD_PRESSURE: sbp,
        OT.DIASTOLIC_BLOOD_PRESSURE: dbp,
        OT.TEMPERATURE: temp,
    }
    if spo2 is not None:
        v[OT.OXYGEN_SATURATION] = spo2
    return v


PASS = QualityStatus.PASS
WARN = QualityStatus.WARNING
FAIL = QualityStatus.FAIL


def _dq(fresh: QualityStatus, complete: QualityStatus) -> dict[str, QualityStatus]:
    return {
        "freshness_status": fresh,
        "completeness_status": complete,
        "plausibility_status": PASS,
        "consistency_status": PASS,
    }


SCENARIOS: tuple[PatientSpec, ...] = (
    PatientSpec(  # Elevated (illustrative), reliable data, worsening trend.
        1,
        "Demo Ward A",
        30,
        _vitals((96, 3), (18, 0.6), (96, -0.7), (118, -3), (72, -2), (37.4, 0.08)),
        last_set_minutes_ago=4,
        risk=(RiskLevel.MODERATE, RiskLevel.HIGH),
        dq_latest=_dq(PASS, PASS),
    ),
    PatientSpec(  # Moderate, respiratory rate missing from recent sets -> incomplete.
        2,
        "Demo Ward A",
        52,
        _vitals((98, 0.5), (20, 0.2), (94, 0), (126, 0.3), (81, 0.1), (37.6, 0.02)),
        last_set_minutes_ago=12,
        stop_after={OT.RESPIRATORY_RATE: 5},
        risk=(RiskLevel.LOW, RiskLevel.MODERATE),
        dq_latest=_dq(PASS, WARN),
        dq_findings=("Respiratory rate not recorded in the latest observation sets.",),
    ),
    PatientSpec(  # Low, stable, reliable.
        3,
        "Demo Ward B",
        20,
        _vitals((76, 0), (14, 0), (98, 0), (118, 0), (74, 0), (36.8, 0)),
        last_set_minutes_ago=9,
        risk=(RiskLevel.LOW, RiskLevel.LOW),
        dq_latest=_dq(PASS, PASS),
    ),
    PatientSpec(  # Elevated, SpO2 never recorded -> incomplete.
        4,
        "Demo Ward B",
        8,
        _vitals((110, 2), (24, 0.5), None, (100, -2), (60, -1), (38.1, 0.05)),
        last_set_minutes_ago=6,
        risk=(RiskLevel.MODERATE, RiskLevel.HIGH),
        dq_latest=_dq(PASS, FAIL),
        dq_findings=("SpO₂ missing from all recent observation sets.",),
    ),
    PatientSpec(  # Low, but no observations for > 3 hours -> stale.
        5,
        "Demo Ward C",
        70,
        _vitals((68, 0), (13, 0), (97, 0), (124, 0), (80, 0), (36.7, 0)),
        last_set_minutes_ago=185,
        risk=(RiskLevel.LOW, RiskLevel.LOW),
        dq_latest=_dq(FAIL, PASS),
        dq_findings=("No new observations for over three hours.",),
    ),
    PatientSpec(  # No assessments at all (empty-state example).
        6,
        "Demo Ward C",
        3,
        _vitals((92, 0.4), (17, 0), (95, 0), (140, 0.5), (88, 0.2), (37.1, 0)),
        last_set_minutes_ago=15,
        steps=4,
    ),
    PatientSpec(  # Discharged yesterday: not part of the monitored population.
        7,
        "Demo Ward A",
        72,
        _vitals((80, 0), (15, 0), (97, 0), (122, 0), (76, 0), (36.9, 0)),
        last_set_minutes_ago=24 * 60,
        risk=(RiskLevel.LOW, RiskLevel.LOW),
        dq_latest=_dq(PASS, PASS),
        discharged=True,
    ),
)


# --- Builders ---------------------------------------------------------------------------


def _wobble(i: int) -> float:
    """Small deterministic variation so series do not look perfectly linear."""
    return (0.0, 0.6, -0.4, 0.3, -0.2, 0.5, -0.5, 0.1)[i % 8]


def _observations(
    spec: PatientSpec, patient: Patient, stay: IcuStay, now: datetime
) -> list[Observation]:
    last = now - timedelta(minutes=spec.last_set_minutes_ago)
    rows: list[Observation] = []
    for step in range(spec.steps):
        charted = last - timedelta(minutes=30 * (spec.steps - 1 - step))
        recorded = min(charted + timedelta(minutes=2 + step % 4), now)
        for obs_type, (start, drift) in spec.vitals.items():
            if obs_type in spec.stop_after and step >= spec.stop_after[obs_type]:
                continue
            if obs_type == OT.TEMPERATURE and step % 2:  # temperature hourly only
                continue
            value = start + drift * step
            if obs_type not in (OT.TEMPERATURE, OT.OXYGEN_SATURATION):
                value += _wobble(step + spec.number)
            if obs_type == OT.OXYGEN_SATURATION:
                value = min(value, 100.0)
            rows.append(_obs(patient, stay, obs_type, value, charted, recorded, step))
        sbp = spec.vitals[OT.SYSTOLIC_BLOOD_PRESSURE]
        dbp = spec.vitals[OT.DIASTOLIC_BLOOD_PRESSURE]
        mean = ((sbp[0] + sbp[1] * step) + 2 * (dbp[0] + dbp[1] * step)) / 3
        rows.append(_obs(patient, stay, OT.MEAN_ARTERIAL_PRESSURE, mean, charted, recorded, step))
    return rows


def _obs(
    patient: Patient,
    stay: IcuStay,
    obs_type: ObservationType,
    value: float,
    charted: datetime,
    recorded: datetime,
    step: int,
) -> Observation:
    decimals = 1 if obs_type == OT.TEMPERATURE else 0
    return Observation(
        patient_id=patient.id,
        icu_stay_id=stay.id,
        observation_type=obs_type,
        numeric_value=round(value, decimals),
        unit=UNITS[obs_type],
        charted_at=charted,
        recorded_at=recorded,
        source=SOURCE,
        source_dataset=SourceDataset.SYNTHETIC_DEMO,
        source_reference=f"{patient.display_identifier}:{obs_type.value}:{step}",
    )


@dataclass(frozen=True)
class AlertSpec:
    patient: int
    alert_type: AlertType
    priority: AlertPriority
    status: AlertStatus
    minutes_ago: int
    title: str
    description: str
    link: str | None = None  # "risk" | "dq"


OPEN_ALERTS: tuple[AlertSpec, ...] = (
    AlertSpec(
        4,
        AlertType.URGENT_CLINICAL_REVIEW,
        AlertPriority.CRITICAL,
        AlertStatus.NEW,
        6,
        "Synthetic urgent review example",
        "Heart rate and blood pressure trends changed together in this synthetic "
        "record. Flagged for clinician review (illustrative).",
        "risk",
    ),
    AlertSpec(
        4,
        AlertType.MEASUREMENT_VERIFICATION,
        AlertPriority.HIGH,
        AlertStatus.NEW,
        7,
        "SpO₂ not recorded",
        "SpO₂ is missing from the recent synthetic observation sets. Confirm sensor "
        "placement and re-measure (illustrative).",
        "dq",
    ),
    AlertSpec(
        1,
        AlertType.URGENT_CLINICAL_REVIEW,
        AlertPriority.HIGH,
        AlertStatus.ACKNOWLEDGED,
        14,
        "Synthetic deterioration-trend example",
        "Rising heart rate with falling SpO₂ across recent synthetic observations (illustrative).",
        "risk",
    ),
    AlertSpec(
        2,
        AlertType.MEASUREMENT_VERIFICATION,
        AlertPriority.MEDIUM,
        AlertStatus.NEW,
        22,
        "Respiratory rate not recorded",
        "Respiratory rate is missing from the latest synthetic observation sets (illustrative).",
        "dq",
    ),
    AlertSpec(
        5,
        AlertType.OBSERVATION_UPDATE_REQUIRED,
        AlertPriority.MEDIUM,
        AlertStatus.NEW,
        41,
        "Observation update due",
        "No new synthetic observations for over three hours (illustrative).",
        "dq",
    ),
)

# Closed alerts per day (days ago -> (urgent, verification, update, informational)).
HISTORY: dict[int, tuple[int, int, int, int]] = {
    1: (1, 2, 1, 0),
    2: (2, 1, 1, 1),
    3: (1, 3, 2, 0),
    4: (0, 2, 1, 0),
    5: (2, 2, 0, 1),
    6: (1, 1, 2, 0),
}
HISTORY_TYPES = (
    (AlertType.URGENT_CLINICAL_REVIEW, AlertPriority.HIGH, "Synthetic historical review alert"),
    (AlertType.MEASUREMENT_VERIFICATION, AlertPriority.MEDIUM, "Synthetic verification alert"),
    (AlertType.OBSERVATION_UPDATE_REQUIRED, AlertPriority.MEDIUM, "Synthetic update alert"),
    (AlertType.INFORMATIONAL, AlertPriority.LOW, "Synthetic informational alert"),
)


def _event(alert: Alert, event_type: AlertEventType, at: datetime, text: str) -> AlertEvent:
    return AlertEvent(
        alert=alert,
        event_type=event_type,
        description=text,
        occurred_at=at,
        event_metadata={"synthetic": True, "actor": "synthetic-demo-seed"},
    )


# --- Public API -------------------------------------------------------------------------


def seed_patients_exist(session: Session) -> int:
    stmt = (
        select(func.count())
        .select_from(Patient)
        .where(Patient.patient_identifier.like(f"{SEED_PREFIX}%"))
    )
    return session.scalar(stmt) or 0


def reset_seed_data(session: Session) -> int:
    """Delete only seed-owned patients (and, via cascades, their records)."""
    result = session.execute(
        delete(Patient).where(Patient.patient_identifier.like(f"{SEED_PREFIX}%"))
    )
    return int(getattr(result, "rowcount", 0) or 0)


def seed_demo_data(
    session: Session, *, now: datetime | None = None, reset: bool = False
) -> SeedResult:
    """Create the synthetic demo dataset. Caller owns the transaction (commit/rollback)."""
    now = (now or datetime.now(UTC)).replace(second=0, microsecond=0)
    removed = reset_seed_data(session) if reset else 0

    existing = seed_patients_exist(session)
    if existing == len(SCENARIOS):
        return SeedResult(created=False, reset_patients=removed)
    if existing:
        raise SeedError(
            f"Found {existing}/{len(SCENARIOS)} seed patients (partial seed). "
            "Run with --reset to recreate the synthetic demo data."
        )

    patients: dict[int, Patient] = {}
    risks: dict[int, RiskAssessment] = {}
    dqs: dict[int, DataQualityAssessment] = {}
    counts = {"patients": 0, "stays": 0, "observations": 0, "risk": 0, "dq": 0, "alerts": 0}

    for spec in SCENARIOS:
        patient = Patient(
            patient_identifier=spec.identifier,
            display_identifier=spec.display,
            source_dataset=SourceDataset.SYNTHETIC_DEMO,
        )
        session.add(patient)
        session.flush()
        patients[spec.number] = patient

        admitted = now - timedelta(hours=spec.admitted_hours_ago)
        stay = IcuStay(
            source_dataset=SourceDataset.SYNTHETIC_DEMO,
            patient_id=patient.id,
            admission_identifier=f"{SEED_PREFIX}STAY-{spec.number:03d}",
            unit_name=spec.unit,
            admission_time=admitted,
            discharge_time=now - timedelta(hours=20) if spec.discharged else None,
        )
        session.add(stay)
        session.flush()

        observations = _observations(spec, patient, stay, now)
        session.add_all(observations)
        session.flush()
        latest_set_time = max(o.charted_at for o in observations)
        assess_at = latest_set_time + timedelta(minutes=2)

        if spec.risk:
            earlier, latest = spec.risk
            for level, at in ((earlier, assess_at - timedelta(hours=2)), (latest, assess_at)):
                risk = RiskAssessment(
                    patient_id=patient.id,
                    icu_stay_id=stay.id,
                    assessment_time=at,
                    risk_level=level,
                    risk_score=None,
                    model_name=METHOD,
                    model_version=METHOD_VERSION,
                    contributing_factors=[
                        {
                            "factor": "synthetic_label",
                            "detail": "Hand-assigned illustrative "
                            "label for UI demonstration; not produced by a model.",
                        }
                    ],
                )
                session.add(risk)
                counts["risk"] += 1
            risks[spec.number] = risk

        if spec.dq_latest is not None:
            earlier_dq = DataQualityAssessment(
                patient_id=patient.id,
                icu_stay_id=stay.id,
                assessment_time=assess_at - timedelta(hours=2),
                freshness_status=PASS,
                completeness_status=PASS,
                plausibility_status=PASS,
                consistency_status=PASS,
                method_name=METHOD,
                method_version=METHOD_VERSION,
                findings=[],
            )
            latest_dq = DataQualityAssessment(
                patient_id=patient.id,
                icu_stay_id=stay.id,
                assessment_time=assess_at,
                method_name=METHOD,
                method_version=METHOD_VERSION,
                findings=[
                    {"code": "SYNTHETIC_FINDING", "message": msg, "note": NOTE}
                    for msg in spec.dq_findings
                ],
                **spec.dq_latest,
            )
            latest_dq.observations.extend(
                o for o in observations if o.charted_at == latest_set_time
            )
            session.add_all([earlier_dq, latest_dq])
            dqs[spec.number] = latest_dq
            counts["dq"] += 2

        counts["patients"] += 1
        counts["stays"] += 1
        counts["observations"] += len(observations)

    session.flush()

    for a in OPEN_ALERTS:
        triggered = now - timedelta(minutes=a.minutes_ago)
        alert = Alert(
            patient_id=patients[a.patient].id,
            alert_type=a.alert_type,
            priority=a.priority,
            status=a.status,
            title=a.title,
            description=a.description,
            explanation=NOTE,
            triggered_at=triggered,
            acknowledged_at=triggered + timedelta(minutes=4)
            if a.status == AlertStatus.ACKNOWLEDGED
            else None,
            risk_assessment_id=risks[a.patient].id if a.link == "risk" else None,
            data_quality_assessment_id=dqs[a.patient].id if a.link == "dq" else None,
            category=legacy_category(a.alert_type),
            source_dataset=SourceDataset.SYNTHETIC_DEMO,
        )
        session.add(alert)
        session.add(_event(alert, AlertEventType.CREATED, triggered, "Synthetic alert created."))
        if alert.acknowledged_at:
            session.add(
                _event(
                    alert,
                    AlertEventType.ACKNOWLEDGED,
                    alert.acknowledged_at,
                    "Acknowledged in synthetic demo history.",
                )
            )
        counts["alerts"] += 1

    today_start = now.astimezone(UTC).replace(hour=0, minute=0)
    patient_cycle = [1, 2, 3, 4, 5]
    n = 0
    for days_ago, per_type in HISTORY.items():
        day_start = today_start - timedelta(days=days_ago)
        slot = 0
        for (alert_type, priority, title), count in zip(HISTORY_TYPES, per_type, strict=True):
            for _ in range(count):
                triggered = day_start + timedelta(hours=7 + 2 * slot, minutes=13 * slot % 60)
                closed = triggered + timedelta(minutes=45)
                dismissed = alert_type == AlertType.INFORMATIONAL
                alert = Alert(
                    patient_id=patients[patient_cycle[n % len(patient_cycle)]].id,
                    alert_type=alert_type,
                    priority=priority,
                    status=AlertStatus.DISMISSED if dismissed else AlertStatus.RESOLVED,
                    title=title,
                    description="Closed synthetic alert used to populate trend history.",
                    explanation=NOTE,
                    triggered_at=triggered,
                    acknowledged_at=triggered + timedelta(minutes=10),
                    resolved_at=closed,
                    category=legacy_category(alert_type),
                    source_dataset=SourceDataset.SYNTHETIC_DEMO,
                )
                session.add(alert)
                session.add_all(
                    [
                        _event(
                            alert, AlertEventType.CREATED, triggered, "Synthetic alert created."
                        ),
                        _event(
                            alert,
                            AlertEventType.ACKNOWLEDGED,
                            triggered + timedelta(minutes=10),
                            "Acknowledged in synthetic demo history.",
                        ),
                        _event(
                            alert,
                            AlertEventType.DISMISSED if dismissed else AlertEventType.RESOLVED,
                            closed,
                            "Closed in synthetic demo history.",
                        ),
                    ]
                )
                slot += 1
                n += 1
                counts["alerts"] += 1

    session.flush()
    return SeedResult(created=True, reset_patients=removed, counts=counts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.devtools.seed",
        description="Seed SYNTHETIC demonstration data (never use in production).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help=(
            f"Delete only seed-owned records ({SEED_PREFIX}*) before seeding "
            "(refreshes timestamps)."
        ),
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help=f"Delete only seed-owned records ({SEED_PREFIX}*) and do not re-seed.",
    )
    args = parser.parse_args(argv)
    if args.reset and args.clear:
        parser.error("--reset and --clear are mutually exclusive")
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    settings = get_settings()
    if settings.is_production:
        logger.error("Refusing to seed synthetic data: ENVIRONMENT=production.")
        return 2

    if args.clear:
        with get_sessionmaker()() as session, session.begin():
            removed = reset_seed_data(session)
        logger.info("Removed %d synthetic seed patients (and their records).", removed)
        return 0

    with get_sessionmaker()() as session, session.begin():
        try:
            result = seed_demo_data(session, reset=args.reset)
        except SeedError as exc:
            logger.error(str(exc))
            return 1

    if result.reset_patients:
        logger.info("Removed %d existing synthetic seed patients.", result.reset_patients)
    if result.created:
        logger.info("Created synthetic demo data: %s", result.counts)
    else:
        logger.info("Synthetic demo data already present; nothing to do (use --reset to refresh).")
    logger.info(NOTE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
