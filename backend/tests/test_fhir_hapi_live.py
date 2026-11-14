"""Optional end-to-end test against the real local HAPI FHIR server.

Opt-in (excluded from the default run):

    docker compose --profile virtual-hospital up -d fhir
    pytest -m fhir_integration

Uses its own unique resource ids and a unique source system, writes to the test
database inside a rolled-back transaction and deletes its FHIR resources afterwards,
so it does not disturb a running Virtual Hospital demo.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations.fhir import codes
from app.integrations.fhir.client import FhirClient
from app.integrations.fhir.errors import FhirError
from app.integrations.fhir.sync import FhirSync, SyncConfig
from app.integrations.fhir.timestamps import format_fhir_instant
from app.models import FhirResourceReceipt, Observation
from app.models.enums import FhirSyncStatus

pytestmark = pytest.mark.fhir_integration

URL = os.environ.get("MEDSIGNAL_FHIR_TEST_URL", "http://localhost:8090/fhir")
TAG = {"system": codes.SYNTHETIC_TAG_SYSTEM, "code": codes.SYNTHETIC_TAG_CODE}


@pytest.fixture
def hapi() -> Iterator[FhirClient]:
    client = FhirClient(URL, timeout=30, max_retries=1)
    try:
        client.metadata()
    except FhirError:
        pytest.fail(f"HAPI FHIR server not reachable at {URL} (start the compose 'fhir' service)")
    yield client


def test_publish_and_sync_against_real_hapi(hapi: FhirClient, db_session: Session) -> None:
    run = uuid.uuid4().hex[:8]
    pid, eid = f"it-{run}-pt", f"it-{run}-enc"
    now = datetime.now(UTC).replace(microsecond=0)
    resources: list[dict[str, Any]] = [
        {"resourceType": "Patient", "id": pid, "meta": {"tag": [TAG]}},
        {
            "resourceType": "Encounter",
            "id": eid,
            "meta": {"tag": [TAG]},
            "status": "in-progress",
            "class": {
                "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
                "code": "ACUTE",
            },
            "subject": {"reference": f"Patient/{pid}"},
            "period": {"start": format_fhir_instant(now - timedelta(hours=1))},
        },
        {
            "resourceType": "Observation",
            "id": f"it-{run}-hr",
            "meta": {"tag": [TAG]},
            "status": "final",
            "code": {"coding": [{"system": codes.LOINC_SYSTEM, "code": "8867-4"}]},
            "subject": {"reference": f"Patient/{pid}"},
            "encounter": {"reference": f"Encounter/{eid}"},
            "effectiveDateTime": format_fhir_instant(now - timedelta(minutes=5)),
            "valueQuantity": {"value": 72, "system": codes.UCUM_SYSTEM, "code": "/min"},
        },
    ]
    try:
        for r in resources:
            hapi.update(r)
        config = SyncConfig(source_system=f"urn:test:hapi:{run}", source_key=f"it-{run}")
        first = FhirSync(db_session, hapi, config).run()
        assert first.status == FhirSyncStatus.SUCCEEDED, first.error
        stored = db_session.scalars(
            select(Observation).where(Observation.source_reference == f"Observation/it-{run}-hr")
        ).one()
        assert stored.numeric_value == 72 and stored.received_at is not None
        assert stored.recorded_at is not None and stored.charted_at < stored.recorded_at
        receipts = db_session.scalar(select(func.count()).select_from(FhirResourceReceipt))
        second = FhirSync(db_session, hapi, config).run()
        assert second.status == FhirSyncStatus.SUCCEEDED
        assert db_session.scalar(select(func.count()).select_from(FhirResourceReceipt)) == receipts
    finally:
        for r in reversed(resources):
            hapi.delete_matching(r["resourceType"], {"_id": r["id"]})
