"""Publishes the synthetic scenario to the local FHIR server (idempotent PUTs).

* Resource ids are deterministic and content is a pure function of the scenario, so a
  restarted publisher re-sends identical resources (HAPI treats them as no-ops) and
  continues the same schedule.
* The scenario anchor is recovered from BED-01's Encounter on the server, so no local
  state file is needed.
* A publisher never writes a resource before its publish time and never to a server
  other than the configured one.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.integrations.fhir.client import FhirClient
from app.integrations.fhir.mapping import is_synthetic
from app.integrations.fhir.timestamps import TimestampError, parse_fhir_datetime
from app.virtual_hospital import scenario


@dataclass
class PublishResult:
    anchor: datetime
    published: Counter[str] = field(default_factory=Counter)
    unchanged_in_process: int = 0


def _digest(resource: dict[str, object]) -> str:
    return hashlib.sha256(json.dumps(resource, sort_keys=True).encode()).hexdigest()


class Publisher:
    def __init__(
        self, client: FhirClient, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self.client = client
        self.clock = clock
        self._sent: dict[str, str] = {}  # key -> digest sent by this process

    def recover_anchor(self) -> datetime | None:
        """Anchor of an existing scenario on the server, if any."""
        enc = self.client.read("Encounter", scenario.encounter_id("bed01"))
        if enc is None or not is_synthetic(enc):
            return None
        try:
            start = parse_fhir_datetime((enc.get("period") or {}).get("start"))
        except TimestampError:
            return None
        # BED-01's admission is the anchor minus its (fixed) admission offset.
        return start + timedelta(minutes=scenario.ADMISSION_OFFSET_MINUTES["bed01"])

    def anchor(self) -> datetime:
        return self.recover_anchor() or scenario.anchor_for_new_run(self.clock())

    def publish_due(self, anchor: datetime) -> PublishResult:
        result = PublishResult(anchor=anchor)
        for planned in scenario.due_resources(anchor, self.clock()):
            digest = _digest(planned.resource)
            if self._sent.get(planned.key) == digest:
                result.unchanged_in_process += 1
                continue
            self.client.update(planned.resource)
            self._sent[planned.key] = digest
            result.published[planned.resource["resourceType"]] += 1
        return result
