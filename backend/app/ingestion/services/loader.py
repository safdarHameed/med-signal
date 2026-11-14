"""Idempotent database writes (PostgreSQL ``INSERT ... ON CONFLICT DO NOTHING``).

Conflicts are resolved only on the source-identity constraints, so any *other*
uniqueness violation (e.g. a pseudonym colliding with an unrelated patient) raises and
rolls the run back instead of being silently ignored.
"""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ingestion.config import SOURCE_DATASET
from app.models import IcuStay, Observation, Patient, TreatmentEvent


class IngestionError(RuntimeError):
    """Fatal condition: the run stops and nothing is committed."""


# PostgreSQL allows at most 65,535 bind parameters per statement.
MAX_BIND_PARAMETERS = 65_535


def _insert(session: Session, model: Any, constraint: str, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    # Bound by the table's full column count: SQLAlchemy also binds Python-side defaults
    # (e.g. the UUID primary key) that are not keys of the record dicts.
    per_statement = max(1, (MAX_BIND_PARAMETERS - 1) // len(model.__table__.columns))
    inserted = 0
    for start in range(0, len(rows), per_statement):
        stmt = (
            insert(model)
            .values(list(rows[start : start + per_statement]))
            .on_conflict_do_nothing(constraint=constraint)
            .returning(model.id)
        )
        inserted += len(session.execute(stmt).all())
    return inserted


def existing_patients(session: Session) -> dict[str, tuple[uuid.UUID, str, str]]:
    """source subject -> (patient id, patient_identifier, display_identifier)."""
    rows = session.execute(
        select(
            Patient.source_patient_identifier,
            Patient.id,
            Patient.patient_identifier,
            Patient.display_identifier,
        ).where(Patient.source_dataset == SOURCE_DATASET)
    )
    return {str(s): (pid, ident, disp) for s, pid, ident, disp in rows}


def existing_stays(session: Session) -> dict[str, tuple[uuid.UUID, uuid.UUID]]:
    """source stay -> (stay id, patient id)."""
    rows = session.execute(
        select(IcuStay.source_stay_identifier, IcuStay.id, IcuStay.patient_id).where(
            IcuStay.source_dataset == SOURCE_DATASET
        )
    )
    return {str(s): (sid, pid) for s, sid, pid in rows}


def existing_source_rows(session: Session, model: Any, table: str) -> set[str]:
    return set(
        session.scalars(
            select(model.source_row_identifier).where(
                model.source_dataset == SOURCE_DATASET, model.source_table == table
            )
        )
    )


def check_pseudonym_consistency(session: Session, patients: Sequence[dict[str, Any]]) -> None:
    """Previously ingested patients must keep exactly the same pseudonyms."""
    current = existing_patients(session)
    for p in patients:
        prior = current.get(p["source_patient_identifier"])
        if prior and (prior[1], prior[2]) != (p["patient_identifier"], p["display_identifier"]):
            raise IngestionError(
                "Pseudonym mapping changed for an already ingested patient; the source "
                "files differ from the original ingestion. Aborting without changes."
            )


def load_patients(session: Session, patients: Sequence[dict[str, Any]]) -> int:
    check_pseudonym_consistency(session, patients)
    return _insert(
        session, Patient, "uq_patients_source_dataset_source_patient_identifier", patients
    )


def load_stays(session: Session, stays: Sequence[dict[str, Any]]) -> int:
    patient_ids = {s: v[0] for s, v in existing_patients(session).items()}
    prior = existing_stays(session)
    rows = []
    for stay in stays:
        patient_id = patient_ids[stay["source_patient_identifier"]]
        if stay["source_stay_identifier"] in prior and (
            prior[stay["source_stay_identifier"]][1] != patient_id
        ):
            raise IngestionError("An already ingested ICU stay belongs to a different patient.")
        row = {k: v for k, v in stay.items() if k != "source_patient_identifier"}
        rows.append({**row, "patient_id": patient_id})
    return _insert(session, IcuStay, "uq_icu_stays_source_dataset_source_stay_identifier", rows)


def _resolve(
    records: Sequence[dict[str, Any]], stays: dict[str, tuple[uuid.UUID, uuid.UUID]]
) -> list[dict[str, Any]]:
    out = []
    for rec in records:
        stay_uuid, patient_uuid = stays[rec["source_stay_identifier"]]
        row = {k: v for k, v in rec.items() if k != "source_stay_identifier"}
        out.append({**row, "icu_stay_id": stay_uuid, "patient_id": patient_uuid})
    return out


def load_observations(
    session: Session,
    records: Sequence[dict[str, Any]],
    stays: dict[str, tuple[uuid.UUID, uuid.UUID]],
) -> int:
    return _insert(session, Observation, "uq_observations_source_record", _resolve(records, stays))


def load_treatments(
    session: Session,
    records: Sequence[dict[str, Any]],
    stays: dict[str, tuple[uuid.UUID, uuid.UUID]],
) -> int:
    return _insert(
        session, TreatmentEvent, "uq_treatment_events_source_record", _resolve(records, stays)
    )
