"""Virtual Hospital FHIR adapter tests (no external FHIR server needed).

Pure tests cover timestamps, terminology mapping, the HTTP client and the scenario;
database tests run full syncs against an in-memory fake FHIR server.
"""

import copy
import json
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.data_quality.types import ObsView
from app.integrations.fhir import codes
from app.integrations.fhir.client import FhirClient
from app.integrations.fhir.errors import FhirHTTPError, FhirProtocolError, FhirTransportError
from app.integrations.fhir.mapping import (
    Rejected,
    map_encounter,
    map_observation,
    map_patient,
)
from app.integrations.fhir.sync import FhirSync, SyncConfig
from app.integrations.fhir.timestamps import TimestampError, parse_fhir_datetime
from app.models import FhirResourceReceipt, FhirSyncRun, IcuStay, Observation, Patient
from app.models.enums import (
    FhirReceiptOutcome as Out,
)
from app.models.enums import (
    FhirSyncStatus,
    MeasurementMethod,
    ObservationType,
    SourceDataset,
)
from app.services.dashboard import build_overview
from app.virtual_hospital import scenario
from app.virtual_hospital.publisher import Publisher
from app.virtual_hospital.service import get_live_snapshot, list_stays
from tests.factories import make_patient, make_stay
from tests.fhir_fake import BASE, T0, FakeClock, FakeFhirServer, fail_times, make_client

VH = SourceDataset.VIRTUAL_HOSPITAL
TOL = timedelta(minutes=5)
TAG = {"system": codes.SYNTHETIC_TAG_SYSTEM, "code": codes.SYNTHETIC_TAG_CODE}


def obs_resource(**overrides: Any) -> dict[str, Any]:
    r: dict[str, Any] = {
        "resourceType": "Observation",
        "id": "o1",
        "meta": {"versionId": "1", "lastUpdated": "2026-11-14T12:00:30Z", "tag": [TAG]},
        "status": "final",
        "code": {"coding": [{"system": codes.LOINC_SYSTEM, "code": "8867-4"}]},
        "subject": {"reference": "Patient/p1"},
        "encounter": {"reference": "Encounter/e1"},
        "effectiveDateTime": "2026-11-14T17:00:00+05:00",
        "valueQuantity": {
            "value": 88,
            "unit": "beats/min",
            "system": codes.UCUM_SYSTEM,
            "code": "/min",
        },
    }
    r.update(overrides)
    return r


def rejected(resource: dict[str, Any]) -> Rejected:
    with pytest.raises(Rejected) as exc:
        map_observation(resource, received_at=T0 + timedelta(minutes=1), future_tolerance=TOL)
    return exc.value


# --- timestamps ----------------------------------------------------------------------


def test_fhir_timestamps_require_timezone_and_time() -> None:
    assert parse_fhir_datetime("2026-11-14T17:00:00+05:00") == T0
    assert parse_fhir_datetime("2026-11-14T12:00:00.123456789Z").tzinfo is not None
    for value, reason in [
        ("2026-11-14T12:00:00", "missing_timezone"),
        ("2026-11-14", "imprecise_or_invalid_timestamp"),
        ("2026-11", "imprecise_or_invalid_timestamp"),
        (None, "missing_timestamp"),
    ]:
        with pytest.raises(TimestampError) as exc:
            parse_fhir_datetime(value)
        assert exc.value.reason == reason


# --- mapping -------------------------------------------------------------------------


def test_heart_rate_mapping_and_timestamp_semantics() -> None:
    received = T0 + timedelta(minutes=2)
    rec = map_observation(
        obs_resource(issued="2026-11-14T12:00:20Z"), received_at=received, future_tolerance=TOL
    )
    (v,) = rec.values
    assert v.observation_type == ObservationType.HEART_RATE
    assert (v.value, v.ucum, v.rule.canonical_unit, v.normalized_value) == (
        88.0,
        "/min",
        "bpm",
        88.0,
    )
    assert rec.charted_at == T0  # effectiveDateTime, converted to UTC
    assert rec.recorded_at == T0 + timedelta(seconds=30)  # meta.lastUpdated
    assert rec.issued == T0 + timedelta(seconds=20)  # context only
    assert rec.context["received_after_effective_seconds"] == 120
    assert rec.method == MeasurementMethod.UNKNOWN


def test_blood_pressure_panel_split_into_components_with_method() -> None:
    def comp(code: str, val: float) -> dict[str, Any]:
        return {
            "code": {"coding": [{"system": codes.LOINC_SYSTEM, "code": code}]},
            "valueQuantity": {"value": val, "system": codes.UCUM_SYSTEM, "code": "mm[Hg]"},
        }

    r = obs_resource(
        code={"coding": [{"system": codes.LOINC_SYSTEM, "code": "85354-9"}]},
        method={"coding": [{"system": codes.METHOD_SYSTEM, "code": "ARTERIAL"}]},
        component=[comp("8480-6", 120), comp("8462-4", 70), comp("8478-0", 87)],
    )
    del r["valueQuantity"]
    rec = map_observation(r, received_at=T0 + timedelta(minutes=1), future_tolerance=TOL)
    assert [v.observation_type for v in rec.values] == [
        ObservationType.SYSTOLIC_BLOOD_PRESSURE,
        ObservationType.DIASTOLIC_BLOOD_PRESSURE,
        ObservationType.MEAN_ARTERIAL_PRESSURE,
    ]
    assert {v.rule.canonical_unit for v in rec.values} == {"mmHg"}
    assert rec.method == MeasurementMethod.ARTERIAL


def test_fahrenheit_is_normalized_but_original_preserved() -> None:
    r = obs_resource(
        code={"coding": [{"system": codes.LOINC_SYSTEM, "code": "8310-5"}]},
        valueQuantity={
            "value": 100.4,
            "unit": "degF",
            "system": codes.UCUM_SYSTEM,
            "code": "[degF]",
        },
    )
    (v,) = map_observation(r, received_at=T0 + timedelta(minutes=1), future_tolerance=TOL).values
    assert (v.value, v.ucum, v.normalized_value, v.rule.canonical_unit) == (
        100.4,
        "[degF]",
        38.0,
        "°C",
    )


def test_unmapped_codes_and_units_are_preserved_not_guessed() -> None:
    sao2 = rejected(
        obs_resource(code={"coding": [{"system": codes.LOINC_SYSTEM, "code": "2708-6"}]})
    )
    assert (sao2.outcome, sao2.reason) == (Out.UNMAPPED, "unmapped_code")
    assert sao2.details["codings"] == [{"system": codes.LOINC_SYSTEM, "code": "2708-6"}]
    local = rejected(obs_resource(code={"coding": [{"system": "urn:local", "code": "HR"}]}))
    assert local.outcome == Out.UNMAPPED
    unit = rejected(obs_resource(valueQuantity={"value": 88, "unit": "bpm"}))  # no UCUM code
    assert (unit.outcome, unit.reason) == (Out.UNMAPPED, "unsupported_unit")
    wrong = rejected(
        obs_resource(valueQuantity={"value": 88, "system": codes.UCUM_SYSTEM, "code": "%"})
    )
    assert wrong.reason == "unsupported_unit"


@pytest.mark.parametrize(
    ("overrides", "outcome", "reason"),
    [
        ({"effectiveDateTime": "2026-11-14T12:00:00"}, Out.QUARANTINED, "missing_timezone"),
        ({"effectiveDateTime": "2026-11-14"}, Out.QUARANTINED, "imprecise_or_invalid_timestamp"),
        (
            {"effectiveDateTime": "2026-11-14T13:00:00Z"},
            Out.QUARANTINED,
            "effective_time_in_future",
        ),
        (
            {"meta": {"versionId": "1", "lastUpdated": "2026-11-14T12:00:30Z"}},
            Out.QUARANTINED,
            "not_tagged_as_synthetic_test_data",
        ),
        ({"status": "preliminary"}, Out.NOT_APPLIED, "status_preliminary"),
        ({"status": "bogus"}, Out.QUARANTINED, "invalid_observation_status"),
        (
            {"valueQuantity": {"value": "88", "system": codes.UCUM_SYSTEM, "code": "/min"}},
            Out.QUARANTINED,
            "invalid_numeric_value",
        ),
        (
            {"subject": {"reference": "http://other.example/fhir/Patient/p1"}},
            Out.QUARANTINED,
            "unsupported_reference",
        ),
        ({"encounter": None}, Out.QUARANTINED, "missing_encounter_reference"),
    ],
)
def test_invalid_observations_are_rejected_with_reason(
    overrides: dict[str, Any], outcome: Out, reason: str
) -> None:
    r = rejected(obs_resource(**overrides))
    assert (r.outcome, r.reason) == (outcome, reason)


def test_missing_effective_time_is_never_replaced_by_now() -> None:
    r = obs_resource()
    del r["effectiveDateTime"]
    assert rejected(r).reason == "missing_effective_time"


def test_patient_mapping_ignores_identifying_fields() -> None:
    rec = map_patient(
        {
            "resourceType": "Patient",
            "id": "p1",
            "meta": {"versionId": "1", "tag": [TAG]},
            "identifier": [{"system": codes.PSEUDONYM_SYSTEM, "value": "VH-BED-09"}],
            "name": [{"family": "Example"}],
            "birthDate": "1970-01-01",
        }
    )
    assert rec.pseudonym == "VH-BED-09"
    assert rec.ignored_fields == ("name", "birthDate")


def test_encounter_mapping() -> None:
    enc = scenario.encounter(T0, "bed04", T0 + timedelta(days=1))
    enc["meta"] = {**enc["meta"], "versionId": "2"}
    rec = map_encounter(enc)
    assert rec.status == "finished" and rec.discharge_time is not None
    bad = copy.deepcopy(enc)
    bad["period"]["end"] = "2026-11-13T00:00:00Z"
    with pytest.raises(Rejected) as exc:
        map_encounter(bad)
    assert exc.value.reason == "discharge_before_admission"


def test_obsview_availability_includes_receipt_time() -> None:
    o = Observation(
        charted_at=T0,
        recorded_at=T0 + timedelta(seconds=5),
        received_at=T0 + timedelta(seconds=90),
        observation_type=ObservationType.HEART_RATE,
        numeric_value=80,
        unit="/min",
        recorded_at_is_fallback=False,
        source_dataset=VH,
        measurement_method=MeasurementMethod.UNKNOWN,
    )
    assert ObsView.from_model(o).available_at == T0 + timedelta(seconds=90)


# --- client --------------------------------------------------------------------------


def test_client_retries_transient_errors_with_backoff() -> None:
    server = FakeFhirServer(FakeClock(T0))
    server.failures.append(fail_times(2, status=503))
    client = make_client(server, max_retries=3, backoff_seconds=0.5)
    assert client.metadata()["fhirVersion"] == "4.0.1"
    assert client.sleeps == [0.5, 1.0]  # type: ignore[attr-defined]


def test_client_gives_up_and_does_not_retry_client_errors() -> None:
    server = FakeFhirServer(FakeClock(T0))
    server.failures.append(fail_times(10, status=None))
    with pytest.raises(FhirTransportError):
        make_client(server, max_retries=2).metadata()
    assert len(server.requests) == 3
    server2 = FakeFhirServer(FakeClock(T0))
    server2.failures.append(fail_times(1, status=400))
    with pytest.raises(FhirHTTPError) as exc:
        make_client(server2, max_retries=3).metadata()
    assert exc.value.status == 400 and len(server2.requests) == 1
    assert "transient" in str(exc.value) or "error" in str(exc.value)


def test_client_pagination_stays_on_configured_server() -> None:
    server = FakeFhirServer(FakeClock(T0))
    for i in range(5):
        server.store({"resourceType": "Patient", "id": f"p{i}"})
    client = make_client(server)
    pages = list(client.search("Patient", {"_count": "2"}, max_pages=10))
    assert [len(p.resources) for p in pages] == [2, 2, 1]
    with pytest.raises(FhirProtocolError):
        list(client.search("Patient", {"_count": "2"}, max_pages=2))
    server.next_link_base = "http://elsewhere.example/fhir"
    with pytest.raises(FhirProtocolError, match="outside"):
        list(client.search("Patient", {"_count": "2"}, max_pages=10))


def test_client_rejects_non_http_base_urls() -> None:
    with pytest.raises(ValueError):
        FhirClient("file:///etc/passwd")


# --- scenario ------------------------------------------------------------------------


def test_scenario_is_deterministic_synthetic_and_never_early() -> None:
    anchor = scenario.anchor_for_new_run(T0)
    now = scenario.round_time(anchor, scenario.HISTORY_ROUNDS + 20)
    a, b = scenario.due_resources(anchor, now), scenario.due_resources(anchor, now)
    assert json.dumps([p.resource for p in a]) == json.dumps([p.resource for p in b])
    assert len({p.key for p in a}) == len(a)
    for p in a:
        r = p.resource
        assert TAG | {"display": "test health data"} in r["meta"]["tag"]
        assert not {"name", "birthDate", "telecom", "address"} & set(r)
        assert p.publish_at <= now
        if r["resourceType"] == "Observation":
            assert parse_fhir_datetime(r["effectiveDateTime"]) < p.publish_at
    assert scenario.severity("bed02", 30) > scenario.severity("bed02", 5) > 0
    assert scenario.severity("bed01", 30) == 0


# --- database: sync ------------------------------------------------------------------


class Harness:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.clock = FakeClock(T0)
        self.server = FakeFhirServer(self.clock)
        self.client = make_client(self.server)
        self.config = SyncConfig(source_system="urn:test:fhir", source_key="vh-test")
        self.anchor = scenario.anchor_for_new_run(T0)

    def sync(self, types: tuple[str, ...] = ("Patient", "Encounter", "Observation")) -> Any:
        return FhirSync(self.session, self.client, self.config, clock=self.clock).run(types)

    def publish(self) -> None:
        Publisher(self.client, clock=self.clock).publish_due(self.anchor)

    def count(self, model: Any, *where: Any) -> int:
        return self.session.scalar(select(func.count()).select_from(model).where(*where)) or 0

    def vh_obs(self) -> int:
        return self.count(Observation, Observation.source_dataset == VH)


@pytest.fixture
def h(db_session: Session) -> Harness:
    return Harness(db_session)


def test_sync_ingests_scenario_and_is_idempotent(h: Harness) -> None:
    h.publish()
    first = h.sync()
    assert first.status == FhirSyncStatus.SUCCEEDED
    assert first.outcomes["INGESTED"] == first.resources_received
    assert h.count(Patient, Patient.source_dataset == VH) == 4
    assert h.count(IcuStay, IcuStay.source_dataset == VH) == 4
    n_obs = h.vh_obs()
    assert n_obs > first.outcomes["INGESTED"] - 8  # BP panels expand into components
    o = h.session.scalars(select(Observation).where(Observation.source_dataset == VH)).first()
    assert o is not None and o.received_at == T0 and o.recorded_at is not None
    assert o.source_table == "fhir/vh-test/Observation" and not o.recorded_at_is_fallback

    receipts = h.count(FhirResourceReceipt)
    second = h.sync()
    assert second.outcomes["ALREADY_RECEIVED"] == second.resources_received
    assert (h.vh_obs(), h.count(FhirResourceReceipt)) == (n_obs, receipts)
    # Restarted publisher: identical content is a server-side no-op (no new versions).
    versions = sum(len(v) for v in h.server.history.values())
    h.publish()
    assert sum(len(v) for v in h.server.history.values()) == versions


def test_live_rounds_receipt_time_and_no_early_visibility(h: Harness) -> None:
    h.publish()
    h.sync()
    before = h.vh_obs()
    h.clock.now = scenario.round_time(h.anchor, scenario.HISTORY_ROUNDS + 2) + timedelta(seconds=40)
    h.publish()
    publish_time = h.clock.now
    h.clock.advance(seconds=30)  # MedSignal polls 30 s later
    h.sync()
    new = h.session.scalars(
        select(Observation).where(
            Observation.source_dataset == VH, Observation.received_at == h.clock.now
        )
    ).all()
    assert len(new) == h.vh_obs() - before > 0
    stay_id = new[0].icu_stay_id
    assert stay_id is not None
    # Stored in the source before MedSignal received it: invisible until receipt.
    assert all(
        o.recorded_at is not None and o.recorded_at <= publish_time + timedelta(seconds=1)
        for o in new
    )
    at_publish = get_live_snapshot(h.session, stay_id, now=publish_time + timedelta(seconds=1))
    at_receipt = get_live_snapshot(h.session, stay_id, now=h.clock.now)
    ids_early = {lv.observation.id for lv in at_publish.latest}
    assert not ids_early & {o.id for o in new}
    assert at_receipt.available_observation_count > at_publish.available_observation_count


def test_versions_amendment_not_applied_and_discharge_applied(h: Harness) -> None:
    h.publish()
    h.sync()
    h.clock.now = scenario.round_time(h.anchor, scenario.AMEND_ROUND) + timedelta(minutes=1)
    h.publish()
    h.sync()
    original = h.session.scalars(
        select(Observation).where(
            Observation.source_reference == f"Observation/vh-bed01-r{scenario.AMEND_ROUND:03d}-hr"
        )
    ).one()
    h.clock.now = scenario.round_time(h.anchor, scenario.DISCHARGE_ROUND) + timedelta(minutes=1)
    h.publish()
    result = h.sync()
    assert result.outcomes["NOT_APPLIED"] == 1 and result.outcomes["UPDATED"] == 1
    h.session.refresh(original)
    assert original.numeric_value == scenario.vitals("bed01", scenario.AMEND_ROUND)["hr"]
    reasons: dict[str, str | None] = dict(
        h.session.execute(
            select(FhirResourceReceipt.resource_id, FhirResourceReceipt.reason).where(
                FhirResourceReceipt.version_id == "2"
            )
        )
        .tuples()
        .all()
    )
    assert reasons[f"vh-bed01-r{scenario.AMEND_ROUND:03d}-hr"] == "later_version_not_applied"
    stay = h.session.scalars(
        select(IcuStay).where(IcuStay.source_stay_identifier == "vh-test/Encounter/vh-enc-bed04")
    ).one()
    assert stay.discharge_time == scenario.round_time(h.anchor, scenario.DISCHARGE_ROUND)
    assert any(
        s.stay_id == stay.id and not s.is_active for s in list_stays(h.session, now=h.clock.now)
    )


def test_out_of_order_resources_are_deferred_then_ingested(h: Harness) -> None:
    h.publish()
    early = h.sync(("Observation",))  # observations before their patients/encounters
    assert early.outcomes["DEFERRED"] == early.resources_received > 0
    assert h.vh_obs() == 0
    later = h.sync()
    assert later.outcomes["INGESTED"] >= early.resources_received
    assert h.count(FhirResourceReceipt, FhirResourceReceipt.outcome == Out.DEFERRED) == 0


def test_failure_mid_pagination_recovers_without_duplicates(h: Harness) -> None:
    h.config = SyncConfig(source_system="urn:test:fhir", source_key="vh-test", page_size=20)
    h.client = make_client(h.server, max_retries=1)
    h.publish()
    # One retry, so two transport failures exhaust it for this run only.
    h.server.failures.append(fail_times(2, status=None, match="_getpagesoffset=40"))
    failed = h.sync()
    assert failed.status == FhirSyncStatus.FAILED
    assert failed.error and "unreachable" in failed.error
    partial = h.vh_obs()
    assert partial > 0  # completed pages were committed
    ok = h.sync()
    assert ok.status == FhirSyncStatus.SUCCEEDED
    clean = Harness(h.session)  # reference: what a clean run produces
    assert h.count(FhirResourceReceipt, FhirResourceReceipt.outcome == Out.INGESTED) == len(
        scenario.due_resources(clean.anchor, T0)
    )
    runs = h.session.scalars(select(FhirSyncRun).order_by(FhirSyncRun.started_at)).all()
    assert [r.status for r in runs][-2:] == [FhirSyncStatus.FAILED, FhirSyncStatus.SUCCEEDED]


def test_invalid_resources_are_quarantined_not_stored(h: Harness) -> None:
    h.publish()
    h.sync()
    before = h.vh_obs()
    bad = obs_resource(id="bad-tz", effectiveDateTime="2026-11-14T11:00:00")
    bad["subject"] = {"reference": "Patient/vh-pt-bed01"}
    bad["encounter"] = {"reference": "Encounter/vh-enc-bed01"}
    h.server.store(bad)
    untagged = {**bad, "id": "untagged", "effectiveDateTime": "2026-11-14T11:00:00Z", "meta": {}}
    h.server.store(untagged)
    unmapped = {
        **bad,
        "id": "sao2",
        "effectiveDateTime": "2026-11-14T11:00:00Z",
        "code": {"coding": [{"system": codes.LOINC_SYSTEM, "code": "2708-6"}]},
    }
    h.server.store(unmapped)
    h.sync()
    assert h.vh_obs() == before
    rows: dict[str, str | None] = dict(
        h.session.execute(
            select(FhirResourceReceipt.resource_id, FhirResourceReceipt.reason).where(
                FhirResourceReceipt.resource_id.in_(["bad-tz", "untagged", "sao2"])
            )
        )
        .tuples()
        .all()
    )
    assert rows == {
        "bad-tz": "missing_timezone",
        "untagged": "not_tagged_as_synthetic_test_data",
        "sao2": "unmapped_code",
    }


def test_virtual_hospital_is_excluded_from_dashboard_population(
    h: Harness, settings: Settings
) -> None:
    patient = make_patient(h.session)
    make_stay(h.session, patient, discharge_time=None)
    before = build_overview(h.session, settings).metrics.monitored_patients
    assert before >= 1
    h.publish()
    h.sync()
    assert build_overview(h.session, settings).metrics.monitored_patients == before


def test_api_live_view_and_feed_hide_raw_identifiers(h: Harness, db_client: Any) -> None:
    h.publish()
    h.sync()
    stays = db_client.get("/api/v1/virtual-hospital/stays").json()
    assert {s["patient_display_identifier"] for s in stays} == set(scenario.PSEUDONYM.values())
    live = db_client.get(f"/api/v1/virtual-hospital/stays/{stays[0]['stay_id']}/live")
    assert live.status_code == 200
    body = live.json()
    assert body["is_active"] is True and body["data_quality"]["overall_status"]
    feed = db_client.get("/api/v1/virtual-hospital/feed")
    assert feed.status_code == 200 and feed.json()["simulated"] is True
    for text in (json.dumps(stays), live.text, feed.text):
        assert "vh-pt-" not in text and "vh-enc-" not in text and "vh-bed" not in text
        assert "urn:test:fhir" not in text and BASE not in text
    # Historical (non-virtual) stays are never served as live.
    other = make_stay(h.session, make_patient(h.session))
    h.session.flush()
    assert db_client.get(f"/api/v1/virtual-hospital/stays/{other.id}/live").status_code == 404
