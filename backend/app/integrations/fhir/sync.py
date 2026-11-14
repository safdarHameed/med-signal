"""Idempotent, restart-safe FHIR polling into the normalized model.

One sync run:
  1. records a ``fhir_sync_runs`` row (RUNNING);
  2. for Patient, then Encounter, then Observation (dependency order) searches
     ``_lastUpdated >= cursor - overlap`` sorted by ``_lastUpdated``; the cursor is the
     newest ``meta.lastUpdated`` already in the ledger (earlier if a DEFERRED version is
     waiting for a dependency);
  3. processes every page in its own transaction (ledger rows + normalized rows commit
     together), so an interruption keeps all completed pages and the next run resumes;
  4. marks the run SUCCEEDED or FAILED with a sanitized error.

Idempotency: a resource version is identified by (source system, type, id, versionId)
(``uq_fhir_resource_receipts_version``); a version already in the ledger is skipped
unless it was DEFERRED. Normalized observations additionally use the existing
``uq_observations_source_record`` constraint (inserts are ON CONFLICT DO NOTHING).

Version policy: Patient and Encounter versions update the normalized record (e.g. a
discharge). For Observations only the *first applicable* version is stored; later
versions (amendments, corrections, entered-in-error) are recorded as NOT_APPLIED and
never rewrite a value that may already have been seen (no retrospective change of
what was knowable). See docs/VIRTUAL_HOSPITAL_FHIR_GUIDE.md.

Concurrency: page transactions take a transaction-level advisory lock per source
system, so concurrent pollers serialize and the second sees the first one's ledger.
"""

import hashlib
import logging
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.fhir.client import FhirClient, Page
from app.integrations.fhir.errors import FhirError
from app.integrations.fhir.mapping import (
    EncounterRecord,
    ObservationRecord,
    PatientRecord,
    Rejected,
    map_encounter,
    map_observation,
    map_patient,
    read_meta,
)
from app.integrations.fhir.timestamps import format_fhir_instant
from app.models import FhirResourceReceipt, FhirSyncRun, IcuStay, Observation, Patient
from app.models.enums import FhirReceiptOutcome, FhirSyncStatus, SourceDataset

logger = logging.getLogger(__name__)

RESOURCE_ORDER = ("Patient", "Encounter", "Observation")
VH = SourceDataset.VIRTUAL_HOSPITAL
SKIPPED_ALREADY_RECEIVED = "ALREADY_RECEIVED"
INVALID_IDENTITY = "INVALID_IDENTITY"
MAX_ID_LENGTH = 64


@dataclass(frozen=True)
class SyncConfig:
    source_system: str
    source_key: str
    page_size: int = 100
    max_pages: int = 200
    cursor_overlap: timedelta = timedelta(seconds=60)
    future_tolerance: timedelta = timedelta(minutes=5)

    @classmethod
    def from_settings(cls, s: Settings) -> "SyncConfig":
        return cls(
            source_system=s.fhir_source_system,
            source_key=s.fhir_source_key,
            page_size=s.fhir_page_size,
            max_pages=s.fhir_max_pages_per_sync,
            cursor_overlap=timedelta(seconds=s.fhir_cursor_overlap_seconds),
            future_tolerance=timedelta(seconds=s.fhir_future_tolerance_seconds),
        )


@dataclass
class SyncResult:
    run_id: Any
    status: FhirSyncStatus
    resources_received: int = 0
    pages: int = 0
    outcomes: Counter[str] = field(default_factory=Counter)
    error: str | None = None


@dataclass(frozen=True)
class _Outcome:
    outcome: FhirReceiptOutcome
    reason: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    target_ids: tuple[str, ...] = ()


def _hash(*parts: str, length: int = 10) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:length].upper()


class FhirSync:
    def __init__(
        self,
        session: Session,
        client: FhirClient,
        config: SyncConfig,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.session = session
        self.client = client
        self.cfg = config
        self.clock = clock

    # --- identities ---------------------------------------------------------------------

    def source_id(self, resource_type: str, resource_id: str) -> str:
        return f"{self.cfg.source_key}/{resource_type}/{resource_id}"

    @property
    def observation_table(self) -> str:
        return f"fhir/{self.cfg.source_key}/Observation"

    # --- run ----------------------------------------------------------------------------

    def run(self, resource_types: Iterable[str] = RESOURCE_ORDER) -> SyncResult:
        run = FhirSyncRun(
            source_system=self.cfg.source_system,
            started_at=self.clock(),
            status=FhirSyncStatus.RUNNING,
            resources_received=0,
            outcome_counts={},
        )
        self.session.add(run)
        self.session.commit()
        result = SyncResult(run_id=run.id, status=FhirSyncStatus.RUNNING)
        try:
            for rtype in resource_types:
                self._sync_type(rtype, result)
            result.status = FhirSyncStatus.SUCCEEDED
        except FhirError as exc:
            self.session.rollback()
            result.status, result.error = FhirSyncStatus.FAILED, str(exc)[:256]
        except Exception as exc:
            self.session.rollback()
            logger.exception("FHIR sync failed")
            result.status, result.error = (
                FhirSyncStatus.FAILED,
                f"internal error ({type(exc).__name__})",
            )
        run.status = result.status
        run.finished_at = self.clock()
        run.resources_received = result.resources_received
        run.outcome_counts = dict(sorted(result.outcomes.items()))
        run.error = result.error
        self.session.add(run)
        self.session.commit()
        return result

    def cursor(self, resource_type: str) -> datetime | None:
        """Search lower bound: newest lastUpdated seen, minus overlap; earlier if deferred."""
        base = select(func.max(FhirResourceReceipt.source_last_updated)).where(
            FhirResourceReceipt.source_system == self.cfg.source_system,
            FhirResourceReceipt.resource_type == resource_type,
            FhirResourceReceipt.outcome != FhirReceiptOutcome.DEFERRED,
        )
        newest = self.session.scalar(base)
        deferred = self.session.scalar(
            select(func.min(FhirResourceReceipt.source_last_updated)).where(
                FhirResourceReceipt.source_system == self.cfg.source_system,
                FhirResourceReceipt.resource_type == resource_type,
                FhirResourceReceipt.outcome == FhirReceiptOutcome.DEFERRED,
            )
        )
        candidates = [t for t in (newest and newest - self.cfg.cursor_overlap, deferred) if t]
        return min(candidates) if candidates else None

    def _sync_type(self, rtype: str, result: SyncResult) -> None:
        params = {"_count": str(self.cfg.page_size), "_sort": "_lastUpdated"}
        since = self.cursor(rtype)
        if since is not None:
            params["_lastUpdated"] = "ge" + format_fhir_instant(since)
        self.session.commit()  # end the read transaction before network I/O
        for page in self.client.search(rtype, params, max_pages=self.cfg.max_pages):
            result.pages += 1
            self._process_page(rtype, page, result)

    # --- page ---------------------------------------------------------------------------

    def _process_page(self, rtype: str, page: Page, result: SyncResult) -> None:
        s = self.session
        try:
            s.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
                {"k": f"fhir-sync:{self.cfg.source_system}"},
            )
            resources = [r for r in page.resources if r.get("resourceType") == rtype]
            metas = []
            for r in resources:
                try:
                    meta = read_meta(r)
                except Rejected:
                    result.outcomes[INVALID_IDENTITY] += 1
                    continue
                if len(self.source_id(rtype, meta.resource_id)) > MAX_ID_LENGTH - 8:
                    result.outcomes[INVALID_IDENTITY] += 1
                    continue
                metas.append((r, meta))
            result.resources_received += len(resources)
            keys = list({(m.resource_id, m.version_id) for _, m in metas})
            existing = (
                {
                    (row.resource_id, row.version_id): row
                    for row in s.scalars(
                        select(FhirResourceReceipt).where(
                            FhirResourceReceipt.source_system == self.cfg.source_system,
                            FhirResourceReceipt.resource_type == rtype,
                            tuple_(
                                FhirResourceReceipt.resource_id, FhirResourceReceipt.version_id
                            ).in_(keys),
                        )
                    )
                }
                if keys
                else {}
            )
            seen: set[tuple[str, str]] = set()
            for resource, meta in metas:
                key = (meta.resource_id, meta.version_id)
                prior = existing.get(key)
                if key in seen or (
                    prior is not None and prior.outcome != FhirReceiptOutcome.DEFERRED
                ):
                    result.outcomes[SKIPPED_ALREADY_RECEIVED] += 1
                    continue
                seen.add(key)
                with s.begin_nested():
                    outcome = self._handle(rtype, resource, page.received_at)
                    self._record(prior, rtype, meta, page.received_at, outcome)
                result.outcomes[outcome.outcome.value] += 1
            s.commit()
        except Exception:
            s.rollback()
            raise

    def _record(
        self,
        prior: FhirResourceReceipt | None,
        rtype: str,
        meta: Any,
        received_at: datetime,
        o: _Outcome,
    ) -> None:
        row = prior or FhirResourceReceipt(
            source_system=self.cfg.source_system,
            resource_type=rtype,
            resource_id=meta.resource_id,
            version_id=meta.version_id,
            received_at=received_at,  # first receipt of this version
        )
        row.source_last_updated = meta.last_updated
        row.outcome = o.outcome
        row.reason = o.reason
        row.details = o.details
        row.target_ids = list(o.target_ids)
        self.session.add(row)
        self.session.flush()

    def _handle(self, rtype: str, resource: dict[str, Any], received_at: datetime) -> _Outcome:
        try:
            if rtype == "Patient":
                return self._apply_patient(map_patient(resource))
            if rtype == "Encounter":
                return self._apply_encounter(map_encounter(resource))
            if rtype == "Observation":
                record = map_observation(
                    resource, received_at=received_at, future_tolerance=self.cfg.future_tolerance
                )
                return self._apply_observation(record, received_at)
            return _Outcome(FhirReceiptOutcome.UNMAPPED, "unsupported_resource_type")
        except Rejected as r:
            return _Outcome(r.outcome, r.reason, r.details)

    # --- Patient ------------------------------------------------------------------------

    def _patient(self, resource_id: str) -> Patient | None:
        return self.session.scalar(
            select(Patient).where(
                Patient.source_dataset == VH,
                Patient.source_patient_identifier == self.source_id("Patient", resource_id),
            )
        )

    def _apply_patient(self, rec: PatientRecord) -> _Outcome:
        details: dict[str, Any] = {}
        if rec.ignored_fields:
            details["identifying_fields_ignored"] = list(rec.ignored_fields)
        display = rec.pseudonym or f"VH-{_hash(self.cfg.source_system, rec.resource_id, length=6)}"
        clash = self.session.scalar(
            select(Patient.id).where(
                Patient.display_identifier == display,
                Patient.source_patient_identifier != self.source_id("Patient", rec.resource_id),
            )
        )
        if clash is not None:
            return _Outcome(FhirReceiptOutcome.QUARANTINED, "pseudonym_conflict", details)
        patient = self._patient(rec.resource_id)
        if patient is None:
            internal = _hash(self.cfg.source_system, rec.resource_id, length=12)
            patient = Patient(
                patient_identifier=f"VH-P-{internal}",
                display_identifier=display,
                source_dataset=VH,
                source_patient_identifier=self.source_id("Patient", rec.resource_id),
            )
            self.session.add(patient)
            self.session.flush()
            return _Outcome(FhirReceiptOutcome.INGESTED, None, details, (str(patient.id),))
        details["display_changed"] = patient.display_identifier != display
        patient.display_identifier = display
        self.session.flush()
        return _Outcome(FhirReceiptOutcome.UPDATED, None, details, (str(patient.id),))

    # --- Encounter ----------------------------------------------------------------------

    def _stay(self, resource_id: str) -> IcuStay | None:
        return self.session.scalar(
            select(IcuStay).where(
                IcuStay.source_dataset == VH,
                IcuStay.source_stay_identifier == self.source_id("Encounter", resource_id),
            )
        )

    def _apply_encounter(self, rec: EncounterRecord) -> _Outcome:
        patient = self._patient(rec.patient_resource_id)
        if patient is None:
            return _Outcome(FhirReceiptOutcome.DEFERRED, "patient_not_received")
        stay = self._stay(rec.resource_id)
        if stay is None:
            n = (
                self.session.scalar(
                    select(func.count())
                    .select_from(IcuStay)
                    .where(IcuStay.patient_id == patient.id)
                )
                or 0
            )
            stay = IcuStay(
                patient_id=patient.id,
                admission_identifier=f"{patient.display_identifier}-S{n + 1}",
                unit_name=rec.unit_name,
                admission_time=rec.admission_time,
                discharge_time=rec.discharge_time,
                source_dataset=VH,
                source_stay_identifier=self.source_id("Encounter", rec.resource_id),
            )
            self.session.add(stay)
            self.session.flush()
            return _Outcome(
                FhirReceiptOutcome.INGESTED, None, {"status": rec.status}, (str(stay.id),)
            )
        if stay.patient_id != patient.id:
            return _Outcome(FhirReceiptOutcome.QUARANTINED, "encounter_subject_changed")
        if stay.admission_time != rec.admission_time:
            # Moving admission would shift every elapsed time already shown; not applied.
            return _Outcome(FhirReceiptOutcome.QUARANTINED, "admission_time_changed")
        changed = stay.discharge_time != rec.discharge_time
        stay.discharge_time = rec.discharge_time
        stay.unit_name = rec.unit_name
        self.session.flush()
        return _Outcome(
            FhirReceiptOutcome.UPDATED,
            None,
            {"status": rec.status, "discharge_changed": changed},
            (str(stay.id),),
        )

    # --- Observation --------------------------------------------------------------------

    def _apply_observation(self, rec: ObservationRecord, received_at: datetime) -> _Outcome:
        details = dict(rec.context)
        already = self.session.scalar(
            select(FhirResourceReceipt.id)
            .where(
                FhirResourceReceipt.source_system == self.cfg.source_system,
                FhirResourceReceipt.resource_type == "Observation",
                FhirResourceReceipt.resource_id == rec.resource_id,
                FhirResourceReceipt.outcome == FhirReceiptOutcome.INGESTED,
            )
            .limit(1)
        )
        if already is not None:
            return _Outcome(FhirReceiptOutcome.NOT_APPLIED, "later_version_not_applied", details)
        patient = self._patient(rec.patient_resource_id)
        if patient is None:
            return _Outcome(FhirReceiptOutcome.DEFERRED, "patient_not_received", details)
        stay = self._stay(rec.encounter_resource_id)
        if stay is None:
            return _Outcome(FhirReceiptOutcome.DEFERRED, "encounter_not_received", details)
        if stay.patient_id != patient.id:
            return _Outcome(FhirReceiptOutcome.QUARANTINED, "subject_encounter_mismatch", details)
        single = len(rec.values) == 1 and not rec.values[0].is_component
        rows = [
            {
                "patient_id": patient.id,
                "icu_stay_id": stay.id,
                "observation_type": v.observation_type,
                "numeric_value": v.value,
                "unit": v.ucum,
                "charted_at": rec.charted_at,
                "recorded_at": rec.recorded_at,
                "received_at": received_at,
                "recorded_at_is_fallback": False,
                "source": "fhir:virtual-hospital",
                "source_reference": f"Observation/{rec.resource_id}",
                "source_dataset": VH,
                "source_table": self.observation_table,
                "source_row_identifier": rec.resource_id
                if single
                else f"{rec.resource_id}#{v.loinc}",
                "source_item_identifier": v.loinc,
                "measurement_method": rec.method,
                "original_value": repr(v.value) if not v.value.is_integer() else str(int(v.value)),
                "original_unit": v.unit_text,
                "normalized_value": v.normalized_value,
                "normalized_unit": v.rule.canonical_unit,
                "normalization_rule": v.rule.rule,
            }
            for v in rec.values
        ]
        inserted = self.session.scalars(
            pg_insert(Observation)
            .values(rows)
            .on_conflict_do_nothing(constraint="uq_observations_source_record")
            .returning(Observation.id)
        ).all()
        details["values"] = len(rows)
        if len(inserted) != len(rows):
            details["already_stored"] = len(rows) - len(inserted)
        return _Outcome(FhirReceiptOutcome.INGESTED, None, details, tuple(str(i) for i in inserted))


def build_client(settings: Settings, **overrides: Any) -> FhirClient:
    token = settings.fhir_auth_token.get_secret_value() if settings.fhir_auth_token else None
    return FhirClient(
        settings.fhir_base_url,
        timeout=settings.fhir_timeout_seconds,
        max_retries=settings.fhir_max_retries,
        backoff_seconds=settings.fhir_retry_backoff_seconds,
        auth_token=token,
        **overrides,
    )
