"""Aggregate feed status (safe for the public API: counts and reasons only)."""

from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import FhirResourceReceipt, FhirSyncRun, IcuStay, Observation, Patient
from app.models.enums import FhirReceiptOutcome, FhirSyncStatus, SourceDataset

VH = SourceDataset.VIRTUAL_HOSPITAL


class SyncRunSummary(BaseModel):
    status: FhirSyncStatus
    started_at: datetime
    finished_at: datetime | None
    resources_received: int
    outcome_counts: dict[str, int]
    error: str | None


class ReasonCount(BaseModel):
    resource_type: str
    outcome: FhirReceiptOutcome
    reason: str
    count: int


class FeedStatus(BaseModel):
    source_label: str = "Virtual Hospital · local HAPI FHIR R4 server · simulated data"
    simulated: bool = True
    last_run: SyncRunSummary | None
    last_successful_sync_at: datetime | None
    runs_total: int
    runs_failed: int
    resource_versions_by_outcome: dict[str, int]
    issues: list[ReasonCount] = Field(
        description="Resource versions not stored as-is (quarantined, unmapped, not applied, "
        "deferred), grouped by reason."
    )
    patients: int
    active_stays: int
    completed_stays: int
    observations: int
    latest_observation_received_at: datetime | None


def feed_status(session: Session, source_system: str) -> FeedStatus:
    runs = select(FhirSyncRun).where(FhirSyncRun.source_system == source_system)
    last = session.scalars(runs.order_by(FhirSyncRun.started_at.desc()).limit(1)).first()
    last_ok = session.scalar(
        select(func.max(FhirSyncRun.finished_at)).where(
            FhirSyncRun.source_system == source_system,
            FhirSyncRun.status == FhirSyncStatus.SUCCEEDED,
        )
    )
    run_counts = session.execute(
        select(
            func.count(), func.count().filter(FhirSyncRun.status == FhirSyncStatus.FAILED)
        ).where(FhirSyncRun.source_system == source_system)
    ).one()
    by_outcome: dict[str, int] = {
        str(o): int(n)
        for o, n in session.execute(
            select(FhirResourceReceipt.outcome, func.count())
            .where(FhirResourceReceipt.source_system == source_system)
            .group_by(FhirResourceReceipt.outcome)
        ).all()
    }
    issues = session.execute(
        select(
            FhirResourceReceipt.resource_type,
            FhirResourceReceipt.outcome,
            FhirResourceReceipt.reason,
            func.count(),
        )
        .where(
            FhirResourceReceipt.source_system == source_system,
            FhirResourceReceipt.reason.is_not(None),
        )
        .group_by(
            FhirResourceReceipt.resource_type,
            FhirResourceReceipt.outcome,
            FhirResourceReceipt.reason,
        )
        .order_by(func.count().desc(), FhirResourceReceipt.reason)
    ).all()
    stays = session.execute(
        select(
            func.count().filter(IcuStay.discharge_time.is_(None)),
            func.count().filter(IcuStay.discharge_time.is_not(None)),
        ).where(IcuStay.source_dataset == VH)
    ).one()
    obs = session.execute(
        select(func.count(), func.max(Observation.received_at)).where(
            Observation.source_dataset == VH
        )
    ).one()
    return FeedStatus(
        last_run=None
        if last is None
        else SyncRunSummary(
            status=last.status,
            started_at=last.started_at,
            finished_at=last.finished_at,
            resources_received=last.resources_received,
            outcome_counts=last.outcome_counts,
            error=last.error,
        ),
        last_successful_sync_at=last_ok,
        runs_total=int(run_counts[0]),
        runs_failed=int(run_counts[1]),
        resource_versions_by_outcome=by_outcome,
        issues=[
            ReasonCount(resource_type=t, outcome=o, reason=r, count=int(n)) for t, o, r, n in issues
        ],
        patients=session.scalar(
            select(func.count()).select_from(Patient).where(Patient.source_dataset == VH)
        )
        or 0,
        active_stays=int(stays[0]),
        completed_stays=int(stays[1]),
        observations=int(obs[0]),
        latest_observation_received_at=obs[1],
    )
