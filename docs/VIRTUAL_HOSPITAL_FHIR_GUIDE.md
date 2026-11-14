# Virtual Hospital: FHIR R4 Integration Guide

> **Simulated data only.** The Virtual Hospital is a local test setup: fictional patients
> are published to a HAPI FHIR server running on your machine and MedSignal polls them.
>
> - It never connects to a real hospital or EHR.
> - It uses no real credentials and contains no real patient data.
> - It sends no FHIR resources to any external service or LLM.
> - It is not real-time hospital monitoring and has no clinical validation.
>
> Every screen shows the label **VIRTUAL HOSPITAL · SIMULATED DATA**.

| Area | Location |
| --- | --- |
| FHIR server | Compose service `fhir`, profile `virtual-hospital` (`hapiproject/hapi:v8.10.0-3-tomcat`) |
| Adapter | `backend/app/integrations/fhir/` |
| Simulator and publisher | `backend/app/virtual_hospital/` |
| API | `/api/v1/virtual-hospital/*` (see [API_CONTRACTS.md](API_CONTRACTS.md#virtual-hospital)) |
| UI | `/virtual-hospital` |
| Tests | `backend/tests/test_fhir_integration.py`; optional `backend/tests/test_fhir_hapi_live.py` |

## 1. Architecture

```
  ┌──────────────────────────┐   PUT (fixed ids)   ┌───────────────────────────┐
  │ virtual_hospital         │ ──────────────────▶ │ HAPI FHIR JPA server (R4) │
  │  scenario  (pure)        │                     │  own H2 DB, volume        │
  │  publisher (idempotent)  │                     │  fhir_data, 127.0.0.1:8090│
  └──────────────────────────┘                     └─────────────┬─────────────┘
                                                                 │ GET search
                                     _lastUpdated=ge<cursor>, _sort, paged, no-cache
                                                                 ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ integrations/fhir                                                            │
  │  client   ─ retries · same-server pagination · injectable transport          │
  │  mapping  ─ LOINC / UCUM / method · strict timestamps · outcome + reason     │
  │  sync     ─ ledger (server+type+id+version) · page transactions · cursor     │
  └───────────┬──────────────────────────────────────────┬───────────────────────┘
              │ normalized rows                          │ ledger / runs
              ▼                                          ▼
  patients · icu_stays · observations           fhir_resource_receipts
  (source_dataset = VIRTUAL_HOSPITAL,           fhir_sync_runs
   observations.received_at)
              │
              ▼  same availability rule, snapshot builder and data-quality engine
  replay snapshot builder ──▶ /virtual-hospital/stays/{id}/live ──▶ /virtual-hospital UI
                         └──▶ /replay (completed virtual stays)
```

**Isolation.** HAPI stores its data in its own embedded H2 database on the volume
`fhir_data`. It never connects to MedSignal's PostgreSQL. HAPI and MedSignal share
nothing except HTTP.

## 2. Running it

```bash
# 1. Start the FHIR server (opt-in compose profile; first start ≈ 20–60 s, ~0.9 GB RAM)
docker compose --profile virtual-hospital up -d fhir
docker compose ps fhir                                   # wait for "healthy"

# 2. From backend/ (venv active; outside Docker set POSTGRES_HOST=localhost POSTGRES_PORT=5434)
python -m app.integrations.fhir.cli check                # server reachable?
python -m app.virtual_hospital.cli demo --minutes 10 --tick 15
#    finite: every tick publishes what is due, then runs one sync

# 3. Open http://localhost:3000/virtual-hospital
```

Other commands:

| Command | Purpose |
| --- | --- |
| `python -m app.virtual_hospital.cli publish` | Publish everything due now (no sync) |
| `python -m app.virtual_hospital.cli info` | Scenario schedule (anchor, live phase, end) |
| `demo` (each tick) | Also materializes alerts with `sync_live_alerts` ([ALERT_ENGINE_GUIDE.md](ALERT_ENGINE_GUIDE.md)) |
| `python -m app.virtual_hospital.cli reset --yes` | Delete the HTEST-tagged resources from the FHIR server, plus the Virtual Hospital patients, alerts and feed ledger from MedSignal. Other datasets are untouched. Deletion is done in chunks of 100 ids: a single conditional delete of thousands of resources makes HAPI's embedded H2 database close itself. |
| `python -m app.integrations.fhir.cli sync` | One polling run |
| `python -m app.integrations.fhir.cli poll --interval 15 --runs 20` | Finite poller |
| `python -m app.integrations.fhir.cli status` | Feed status as JSON (aggregates only) |

Inside Docker, prefix commands with `docker compose exec backend`. The backend reaches the
server at `http://fhir:8080/fhir` (`FHIR_INTERNAL_BASE_URL`).

**Configuration.** All values come from environment variables (see `.env.example`):

| Variable | Purpose |
| --- | --- |
| `FHIR_BASE_URL` | Server URL used by the backend and CLIs |
| `FHIR_SOURCE_SYSTEM` | Logical server identity (see §5) |
| `FHIR_SOURCE_KEY` | Short slug used in provenance columns |
| `FHIR_HOST_PORT` | Host port (default 8090) |
| `FHIR_AUTH_TOKEN` | Optional bearer token; empty for the local server and never logged |

The local server has no authentication, so it is published on `127.0.0.1` only.

**HAPI container notes.** The pinned `-tomcat` image runs as a non-root user (uid 65532).
- **Writable CATALINA_BASE.** The image cannot unpack its WAR in place, so the compose
  entrypoint builds a writable `CATALINA_BASE` under `/tmp`.
- **Volume ownership.** A one-shot `fhir-volume-init` service gives that user ownership
  of the volume.
- **Environment variables.** Spring settings are passed as upper-case variables such as
  `SPRING_DATASOURCE_URL`, because dotted names do not survive the shell wrapper.
- **Search cache.** Polling sends `Cache-Control: no-cache`, and the server sets
  `HAPI_FHIR_REUSE_CACHED_SEARCH_RESULTS_MILLIS=0`. Without these, HAPI reuses identical
  searches for 60 s and new data is missed.

## 3. Synthetic scenario

The scenario is fully deterministic: each value is a pure function of bed and round.
- **No identifying fields.** No names, birth dates, contact details or addresses; patients
  have pseudonyms only.
- **Synthetic tag.** Every resource carries `meta.tag` = HL7 v3 ActReason `HTEST`
  ("test health data").

| Bed | Purpose |
| --- | --- |
| VH-BED-01 | Stable. One heart rate is **amended** 3 rounds later (new version). Two transient SpO2 dips to 89 % demonstrate an alert clearing and recurring (Phase 11). |
| VH-BED-02 | **Scripted deterioration**: HR, RR and temperature rise; SpO2 and BP fall. Has an arterial line besides the cuff, plus one SaO2 blood-gas value (LOINC 2708-6, **intentionally unmapped**). |
| VH-BED-03 | **Data gaps**: temperature charted once, in °F (`[degF]`); SpO2 missing every third round; one BP set **entered 4 rounds late**; two HR = 0 readings (probe artefacts). |
| VH-BED-04 | Stable, **discharged** during the live phase (Encounter version 2). It then appears in `/replay`. |

**Timeline.**
- Rounds 0–5 are hourly history. They are published together when a new scenario starts,
  so they reach MedSignal late, and their availability honestly reflects that.
- Then come up to 120 live rounds, one every 30 s, each at real wall-clock time.
- The deterioration curve is a demonstration script, not a physiological model.

**Restart safety.**
- **Anchor.** The scenario's anchor is recovered from VH-BED-01's Encounter on the server.
- **Idempotent republishing.** Resource ids are fixed and content is deterministic, so a
  restarted publisher re-sends identical resources. HAPI treats these as no-op updates
  that create no new version.
- **Late rounds.** Rounds missed while the publisher was stopped are published late, and
  are therefore received late.

## 4. FHIR → MedSignal mapping

### Resources

| FHIR | MedSignal | Notes |
| --- | --- | --- |
| `Patient` | `patients` | Uses `display_identifier` = the pseudonym (`urn:medsignal:virtual-hospital:pseudonym`), or `VH-<hash>`. Identifying fields (name, birthDate, telecom, address, …) are **never stored**; only their presence is noted in the ledger. |
| `Encounter` | `icu_stays` | Sets `period.start/end` → admission/discharge, `location.display` → unit, and stay label `<pseudonym>-S<n>`. Later versions update discharge and unit. A changed admission time is quarantined, because it would shift every elapsed time already shown. |
| `Observation` | `observations` | Sets `source_dataset = VIRTUAL_HOSPITAL`, `source_table = fhir/<key>/Observation`, row id = resource id (`#<LOINC>` per panel component), `source_item_identifier` = LOINC. |

### Codes and units

Explicit allow-lists in `integrations/fhir/codes.py`. Nothing is guessed: an unlisted code
or unit is recorded as UNMAPPED, keeping its original system and code.

| LOINC | Type | Accepted UCUM → canonical |
| --- | --- | --- |
| 8867-4 | HEART_RATE | `/min` → bpm |
| 9279-1 | RESPIRATORY_RATE | `/min` → /min |
| 59408-5 | OXYGEN_SATURATION (SpO2) | `%` |
| 8480-6 / 8462-4 / 8478-0 | SYSTOLIC / DIASTOLIC / MEAN_ARTERIAL_PRESSURE | `mm[Hg]` → mmHg |
| 85354-9 | BP panel: split into its 8480-6, 8462-4 and 8478-0 components | — |
| 8310-5 | TEMPERATURE | `Cel` → °C; `[degF]` → °C via `fahrenheit_to_celsius` |

- **Not mapped:** 2708-6 (SaO2, a blood gas, not pulse oximetry), other saturation codes,
  and units without the UCUM system.
- **Original values preserved:** `unit` keeps the UCUM code and `original_unit` the
  display unit. The value is never modified.
- **Method:** `Observation.method` with system
  `urn:medsignal:virtual-hospital:measurement-method` (codes `NON_INVASIVE`, `ARTERIAL`,
  …). Any other or missing method is `UNKNOWN`; no standard code is guessed. Cuff and
  arterial pressures stay separate rows.

### Outcomes (ledger `fhir_resource_receipts.outcome`)

| Outcome | Meaning | Examples (`reason`) |
| --- | --- | --- |
| INGESTED | First applicable version stored | — |
| UPDATED | Patient or Encounter version applied | discharge |
| NOT_APPLIED | Valid but not stored or changed | `later_version_not_applied`, `status_preliminary`, `data_absent` |
| UNMAPPED | No safe code or unit mapping | `unmapped_code`, `unsupported_unit` |
| QUARANTINED | Failed validation | `missing_timezone`, `imprecise_or_invalid_timestamp`, `missing_effective_time`, `effective_time_in_future`, `not_tagged_as_synthetic_test_data`, `unsupported_reference`, `subject_encounter_mismatch`, `invalid_numeric_value` |
| DEFERRED | References a Patient or Encounter not received yet; retried by the next sync | `patient_not_received`, `encounter_not_received` |

`details` holds only non-identifying context (codes, units, statuses, delays in seconds).
The resource body is never stored or logged.

## 5. Identity, idempotency and versions

- **Source identity** = (`FHIR_SOURCE_SYSTEM`, resource type, logical id, `meta.versionId`),
  enforced by `uq_fhir_resource_receipts_version`. The source system is a configured
  logical name rather than the URL, so the same server reached as `localhost:8090` or
  `fhir:8080` is not duplicated.
- **Skipping.** A version already in the ledger is skipped (`ALREADY_RECEIVED` in run
  counts), except DEFERRED versions, which are retried.
- **Unique observations.** Observation rows additionally use the existing unique
  constraint `uq_observations_source_record`, unchanged; inserts use ON CONFLICT DO
  NOTHING.
- **Version policy:**
  - **Patient and Encounter:** later versions are applied.
  - **Observation:** only the first applicable version is stored. Later versions
    (amended, corrected, entered-in-error) are recorded as NOT_APPLIED and never rewrite a
    value that may already have been seen. This keeps replay and live views free of
    retrospective changes (see §9).
- **Cursor:**
  - Each type is searched with `_lastUpdated=ge(cursor − 60 s)` and `_sort=_lastUpdated`.
  - The cursor is the newest `meta.lastUpdated` in the ledger, or the oldest DEFERRED
    version if that is earlier.
  - The 60 s overlap catches late-committed writes; re-reads are skipped through the
    ledger.
- **Transactions.** Each page is one transaction (ledger plus normalized rows) under a
  per-source advisory lock, so concurrent pollers serialize.
- **Failure recovery.** A failure keeps every completed page. The run is marked FAILED
  with a sanitized error, and the next run resumes from the cursor. A test covers a
  failure in the middle of pagination.

## 6. Timestamp semantics

| Field | Source | Meaning |
| --- | --- | --- |
| `charted_at` | `effectiveDateTime` (or `effectiveInstant`) | Clinically relevant time of the measurement |
| `recorded_at` | `meta.lastUpdated` of the applied version | When that version became retrievable from the source system |
| — (ledger context only) | `issued` | When the result was released. A version cannot be read before it is stored, so `issued` never sets availability. |
| `received_at` | MedSignal clock when the page arrived | When MedSignal actually received the value |

- **Availability:**
  `Observation.available_at_expression()` = `GREATEST(charted_at, COALESCE(recorded_at,
  charted_at), COALESCE(received_at, charted_at))`. A value is **never visible before
  MedSignal could have received it**. MIMIC and synthetic rows have `received_at = NULL`,
  so their availability is unchanged (verified: 0 of 87,110 rows differ).
- **Timezones:**
  - Timestamps must carry a timezone offset and be at least second-precise.
  - Missing offset → QUARANTINED `missing_timezone`. No timezone is assumed.
  - Date-only or other imprecise values → QUARANTINED.
  - A missing effective time is **never** replaced with the current time.
- **Future times:** an effective time more than `FHIR_FUTURE_TOLERANCE_SECONDS` (300)
  after receipt is quarantined.
- **Real instants:** unlike MIMIC, these are real UTC instants (simulated, but on the real
  clock).

## 7. Live view and data quality

- **Endpoint.** `GET /virtual-hospital/stays/{id}/live` builds the replay snapshot of a
  Virtual Hospital stay with a window that ends **now**, or at discharge.
- **Shared engine.** It reuses `replay.service.build_snapshot`, so the availability rule,
  running-segment masking and data-quality assessment are exactly those of historical
  replay.
- **Live only.** Only `VIRTUAL_HOSPITAL` stays are served live (404 otherwise).
  Historical data can never be presented as live.
- **Dashboard.** Virtual Hospital stays are **excluded from the dashboard's monitored
  population**: they have their own clearly labelled view.
- **Replay.** Completed virtual stays are replayable in `/replay` with the new
  **Virtual** source filter.

The UI polls every 10 s and passes the previous elapsed time as `since`. It shows:
- the banner;
- a bed list;
- feed health (last poll, failures, and what was not stored and why);
- data reliability;
- latest received values, with NEW badges and one row per method;
- what arrived since the last refresh.

## 8. Tests

- **Default suite: 31 tests, no network.**
  - `test_fhir_integration.py` uses an in-memory fake FHIR server (`tests/fhir_fake.py`).
    It is versioning- and pagination-aware and supports fault injection.
  - **Pure tests:** timestamps; LOINC, UCUM and method mapping; panel splitting; °F
    normalization; unmapped codes and units; quarantine reasons; ignored identifying
    fields; client retries, backoff and no retry on 4xx; same-server pagination; scenario
    determinism.
  - **Database tests:**
    - full sync, idempotent re-sync and no-op republish;
    - receipt time and no early visibility;
    - amendment NOT_APPLIED and discharge UPDATED;
    - DEFERRED then INGESTED;
    - failure in the middle of pagination, then recovery without duplicates;
    - quarantine;
    - exclusion from the dashboard;
    - the API hides raw identifiers, and non-virtual stays return 404 live.
- **Optional live test:** `pytest -m fhir_integration` (needs the compose `fhir` service).
  It is excluded by default. It uses unique resource ids and a unique source system,
  writes inside a rolled-back test transaction, and deletes its resources afterwards, so
  a running demo is not disturbed.

## 9. Limitations

- **Polling only:** no FHIR Subscriptions or webhooks. Latency is at least the polling
  interval.
- **Fixed scope:** Observations of the seven vital types only. No medications,
  procedures, labs or treatments yet.
- **Later Observation versions are not applied.** A corrected or entered-in-error value
  stays as first received and the correction is visible only in the ledger and feed
  status. A future phase could model corrections explicitly with their own availability
  time.
- **Search returns current versions only:** an intermediate version updated and
  superseded between two polls is never seen.
- **Deletions are not propagated:** deleting a resource on the server does not remove
  normalized data.
- **The cursor relies on server clock ordering of `meta.lastUpdated`.** The overlap
  window mitigates late commits but cannot rule them out for very long transactions.
- **The local HAPI server is a development tool:** no authentication, no TLS, embedded
  H2. It must not be exposed beyond `127.0.0.1`.
- **No risk scores:** the Virtual Hospital produces no risk scores (no clinical
  prediction model exists). Its alerts come from the experimental alert engine (Phase 11)
  and are persisted with their lifecycle; they are labelled as simulated everywhere.
