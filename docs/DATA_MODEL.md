# MedSignal Data Model

> **Scope.** This schema stores clinical data and the *outputs* of future data-quality,
> risk and alerting services. No clinical logic is implemented: no thresholds, no
> scoring formulas, no automatic alert generation. MedSignal is a research prototype,
> not a clinically validated medical device.

Source of truth: `backend/app/models/` (SQLAlchemy 2.x) and the Alembic migration in
`backend/alembic/versions/`.

## Entity overview

```
patients 1───* icu_stays
   │              │
   │ 1            │ 0..1 (optional link, same patient enforced)
   ├───────* observations ─────────┐
   ├───────* data_quality_assessments *───* observations
   │              (via data_quality_assessment_observations)
   ├───────* risk_assessments
   └───────* alerts ──0..1→ risk_assessments
                │   ──0..1→ data_quality_assessments
                └──1───* alert_events  (audit history)
```

Every clinical row carries `patient_id`. `icu_stay_id` is optional on observations,
assessments and alerts, because data may exist outside an ICU stay or apply to a patient
as a whole.

## Conventions

| Topic | Convention |
| --- | --- |
| Primary keys | `UUID`, generated in Python (`uuid4`) with a database default (`gen_random_uuid()`) for bulk loads. |
| Timestamps | Always `TIMESTAMP WITH TIME ZONE`. The API accepts and returns ISO 8601 with offsets. Naive datetimes are rejected in query parameters. |
| `created_at` / `updated_at` | Server-managed system times (`now()`). `updated_at` exists only on mutable entities (patients, stays, alerts). |
| Enumerations | `VARCHAR(40)` plus a named `CHECK` constraint instead of native PostgreSQL enums. Adding a value is a simple constraint migration rather than `ALTER TYPE`, and values stay readable in SQL. |
| JSON | `JSONB` with non-null defaults (`[]` or `{}`) so consumers never need to handle `NULL` versus empty. |
| Constraint names | Deterministic naming convention (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`), so migrations are stable across environments. |
| Personal data | None. Patients are identified only by pseudonymous identifiers. There are no names, addresses, contact details or dates of birth. |

## Timestamp semantics

| Column | Meaning |
| --- | --- |
| `observations.charted_at` | **Observation time**: when the measurement was clinically taken. |
| `observations.recorded_at` | **Availability time**: when the value was entered into, or became available in, the source system. It can be later than `charted_at` (delayed charting) and is `NULL` when the source does not provide it. For FHIR it is the applied version's `meta.lastUpdated`. |
| `observations.received_at` | **Receipt time** (Phase 9): when MedSignal itself received the value from a live feed (FHIR polling). `NULL` for file-based datasets (MIMIC, synthetic seed). |
| `*.assessment_time` | The point in (possibly simulated) time an assessment describes. This is not when the row was written. |
| `alerts.triggered_at` | When the alert condition was raised (possibly simulated time). |
| `alerts.acknowledged_at` / `resolved_at` | Lifecycle times, set by the future audited workflow. |
| `alert_events.occurred_at` | When the lifecycle event happened. |
| `created_at` | When MedSignal stored the row (wall-clock system time). |

**Availability matters for replay.** "Latest" queries accept an optional `as_of`. An
observation counts as available at `GREATEST(charted_at, COALESCE(recorded_at,
charted_at), COALESCE(received_at, charted_at))`, so historical replay never shows a value
before it would really have been visible to clinicians, and a feed value is never shown
before MedSignal received it. The `GREATEST` guards against source rows stored *before*
their charttime, which happens in MIMIC-IV; see `Observation.available_at_expression`.
Without `received_at` (MIMIC, synthetic) the expression is identical to the Phase 6–8 rule.

**Source timestamps.** MIMIC-IV times are naive and date-shifted per patient. They are
stored unchanged, labelled UTC, and their calendar dates are not real (see
[INGESTION_GUIDE.md](INGESTION_GUIDE.md) §6).

## Entities

### `patients`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `patient_identifier` | VARCHAR(64), **unique** | Pseudonymous source identifier (for example a dataset subject ID). Stable across loads. |
| `display_identifier` | VARCHAR(64), **unique** | Short human-readable label for the UI. |
| `created_at`, `updated_at` | timestamptz | |

### `icu_stays`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `patient_id` | UUID FK → `patients.id` (CASCADE) | A patient may have many stays. |
| `admission_identifier` | VARCHAR(64), **unique** | Source stay or admission ID. |
| `unit_name` | VARCHAR(128), indexed | |
| `admission_time` | timestamptz | |
| `discharge_time` | timestamptz, nullable | `NULL` means the stay is active. The API exposes this as the computed `is_active` field, which is not stored. |
| `created_at`, `updated_at` | timestamptz | |

Constraints:
- `ck_icu_stays_discharge_after_admission`: `discharge_time IS NULL OR discharge_time >= admission_time`.
- `uq_icu_stays_id_patient_id`: `UNIQUE (id, patient_id)`. This is the target of the composite
  foreign keys described below.

Indexes: `(patient_id, admission_time)` serves both "stays for patient" and "latest stay
per patient". `unit_name` is also indexed.

### `observations`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `patient_id` | UUID FK → `patients.id` (CASCADE) | |
| `icu_stay_id` | UUID, nullable | Composite FK with `patient_id` (see below). |
| `observation_type` | enum | `HEART_RATE`, `RESPIRATORY_RATE`, `OXYGEN_SATURATION`, `SYSTOLIC_BLOOD_PRESSURE`, `DIASTOLIC_BLOOD_PRESSURE`, `MEAN_ARTERIAL_PRESSURE`, `TEMPERATURE` |
| `numeric_value` | DOUBLE PRECISION | Stored exactly as received. No plausibility limits. |
| `unit` | VARCHAR(32) | Unit as provided by the source. **Never converted silently.** |
| `charted_at` | timestamptz | Observation time. |
| `recorded_at` | timestamptz, nullable | Availability time. |
| `received_at` | timestamptz, nullable | MedSignal receipt time for live feeds (Phase 9); `NULL` otherwise. |
| `source` | VARCHAR(64) | Provenance, for example `synthetic`, or `mimic-iv:chartevents` in future. |
| `source_reference` | VARCHAR(128), nullable | Source-specific reference (item ID or row ID) for traceability. |
| `created_at` | timestamptz | Storage time. Not exposed by the API. |

Many observations of the same type per stay are expected; there is deliberately no
uniqueness on `(stay, type, charted_at)`, since real data contains legitimate duplicates
and corrections. Idempotent loading will be handled by the ingestion phase, for example
using `source` + `source_reference`.

Indexes:
- `(patient_id, observation_type, charted_at)` for latest-per-type lookups (`DISTINCT ON`).
- `(icu_stay_id, observation_type, charted_at)` for typed time series within a stay.
- `(icu_stay_id, charted_at)` for untyped time series within a stay.

Observations are append-only and always queried directly, so no ORM relationships are
declared on them. Integrity comes from the foreign keys.

### `data_quality_assessments`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `patient_id` | UUID FK (CASCADE) | |
| `icu_stay_id` | UUID, nullable | Composite FK. |
| `assessment_time` | timestamptz | |
| `freshness_status`, `completeness_status`, `plausibility_status`, `consistency_status` | enum | `PASS`, `WARNING`, `FAIL`, `NOT_ASSESSED` (default). |
| `reliability_score` | DOUBLE, nullable | `CHECK 0 ≤ score ≤ 1` when present. |
| `findings` | JSONB, default `[]` | Structured findings, for example `{"dimension", "code", "message", ...}`. |
| `method_name`, `method_version` | nullable | Provenance of the method that produced the assessment. |
| `created_at` | timestamptz | |

**`data_quality_assessment_observations`** (association table, PK `(assessment_id,
observation_id)`, both CASCADE) records exactly which observations an assessment
evaluated. This supports assessing many observations together without copying values.

Indexes: `(patient_id, assessment_time)`, `icu_stay_id`, and `observation_id` on the
association table.

**Phase 8 note:** the data-quality engine computes assessments on demand and does **not**
write to this table. Replay is read-only and deterministic. To persist engine results
later, add `INSUFFICIENT_DATA` to the status constraint and a `provenance_status` column
(see [DATA_QUALITY_GUIDE.md](DATA_QUALITY_GUIDE.md) §7).

### `risk_assessments`

> Phase 10: no prediction model exists (feasibility gate not passed; see
> [CLINICAL_RISK_FEASIBILITY.md](CLINICAL_RISK_FEASIBILITY.md)). Only the synthetic seed
> writes illustrative rows here. Outcome labels are computed in memory by
> `app/risk_prediction` and are not stored.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `patient_id`, `icu_stay_id` | as above | |
| `assessment_time` | timestamptz | |
| `risk_level` | enum | `LOW`, `MODERATE`, `HIGH`, `UNKNOWN`. |
| `risk_score` | DOUBLE, nullable | Scale depends on the producing model, so it is deliberately unconstrained. |
| `prediction_horizon_minutes` | INTEGER, nullable | `CHECK > 0` when present. |
| `model_name`, `model_version` | nullable | Model provenance. |
| `contributing_factors` | JSONB, default `[]` | Structured explanation, for example `{"factor", "contribution", "detail"}`. |
| `created_at` | timestamptz | |

Indexes: `(patient_id, assessment_time)` and `icu_stay_id`.

### `alerts`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `patient_id`, `icu_stay_id` | as above | |
| `alert_type` | enum | `URGENT_CLINICAL_REVIEW`, `MEASUREMENT_VERIFICATION`, `OBSERVATION_UPDATE_REQUIRED`, `INFORMATIONAL`. |
| `priority` | enum | `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`. |
| `status` | enum, default `NEW` | `NEW`, `ACKNOWLEDGED`, `RESOLVED`, `DISMISSED`. |
| `title` | VARCHAR(200) | |
| `description` | TEXT | |
| `explanation` | TEXT, nullable | Reserved for explainability output. |
| `risk_assessment_id` | UUID FK, nullable (**SET NULL**) | Evidence link. |
| `data_quality_assessment_id` | UUID FK, nullable (**SET NULL**) | Evidence link. |
| `triggered_at` | timestamptz | |
| `acknowledged_at`, `resolved_at` | timestamptz, nullable | |
| `created_at`, `updated_at` | timestamptz | |

Constraints:
- `acknowledged_at` and `resolved_at` must not precede `triggered_at`.
- `NEW` alerts carry no `acknowledged_at` or `resolved_at`.
- `RESOLVED` alerts must have `resolved_at`.

Indexes: `triggered_at`, `(patient_id, triggered_at)`, `(status, priority,
triggered_at)` for review queues, plus `icu_stay_id`, `risk_assessment_id` and
`data_quality_assessment_id`.

#### Alert-engine columns (Phase 11, migration `512719199a6e`)

| Column | Notes |
| --- | --- |
| `category` | `CLINICAL_OBSERVATION` / `DATA_VERIFICATION`. Seeded alerts are backfilled from `alert_type` (INFORMATIONAL stays NULL). |
| `source_dataset` | Backfilled from the patient. Virtual Hospital alerts are excluded from Overview statistics. |
| `rule_id`, `rule_version` | Engine rule and ruleset version. NULL for legacy/seeded alerts. |
| `episode_key` | Rule, scope and condition onset. Unique per stay (`uq_alerts_stay_episode`); NULL for legacy alerts. |
| `evidence_state` | `CLINICAL_CONCERN`, `MEASUREMENT_NEEDS_VERIFICATION`, `INSUFFICIENT_INFORMATION` or `DATA_PROBLEM` |
| `evidence` | JSONB with onset and latest evidence: observations (internal ids, values, all times) and quality findings, plus an update history. No source identifiers. |
| `condition_last_met_at`, `condition_cleared_at` | Clearing does not change `status` |

- **New alert type:** `OBSERVATION_REVIEW` (engine clinical alerts).
- **New event type:** `CONDITION_CLEARED`.
- **Downgrade safety:** the migration refuses to downgrade while engine alerts exist.
- **Persistence scope:** only live Virtual Hospital alerts are persisted. MIMIC replay
  alerts are reconstructed on demand. See [ALERT_ENGINE_GUIDE.md](ALERT_ENGINE_GUIDE.md).

### `alert_events`

Append-only audit history of alert lifecycle events.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `alert_id` | UUID FK → `alerts.id` (CASCADE) | |
| `event_type` | enum | `CREATED`, `ACKNOWLEDGED`, `RESOLVED`, `DISMISSED`, `REOPENED`, `NOTE_ADDED`. |
| `description` | TEXT | |
| `metadata` | JSONB, default `{}` | Mapped to the ORM attribute `event_metadata`, because `metadata` is reserved by SQLAlchemy. |
| `occurred_at` | timestamptz | |
| `created_at` | timestamptz | |

Index: `(alert_id, occurred_at)`.

## Provenance (added in Phase 6)

Every patient, ICU stay, observation and treatment event carries a `source_dataset`:
`SYNTHETIC_DEMO`, `MIMIC_IV_DEMO`, `VIRTUAL_HOSPITAL` (Phase 9: simulated FHIR feed), or
`UNSPECIFIED` (the default, so a code path that
forgets to set it can never mislabel real data as synthetic). The migration backfilled
existing seed rows as `SYNTHETIC_DEMO`.

| Table | Added columns | Unique key for idempotent ingestion |
| --- | --- | --- |
| `patients` | `source_dataset`, `source_patient_identifier` (raw `subject_id`, backend-only) | `(source_dataset, source_patient_identifier)` |
| `icu_stays` | `source_dataset`, `source_stay_identifier` (`stay_id`), `source_admission_identifier` (`hadm_id`) | `(source_dataset, source_stay_identifier)` |
| `observations` | `source_dataset`, `source_table`, `source_row_identifier`, `source_item_identifier`, `measurement_method`, `original_value`, `original_unit`, `normalized_value`, `normalized_unit`, `normalization_rule`, `recorded_at_is_fallback` | `(source_dataset, source_table, source_row_identifier)` |

- **Why `icu_stays` also has `source_dataset`:** it namespaces the uniqueness of
  `source_stay_identifier`, so stay IDs from different datasets can never collide.
- **Why the extra observation columns:** `normalization_rule` records how each
  normalised value was derived, and `recorded_at_is_fallback` flags rows whose
  availability time was missing in the source.

`measurement_method` takes one of: `NON_INVASIVE`, `ARTERIAL`, `MANUAL`, `VENTILATOR`,
`OTHER`, `UNKNOWN`. Clinically different sources, such as non-invasive and arterial blood
pressure, share an `observation_type` but stay distinguishable through this column and
`source_item_identifier`.

Raw source identifiers exist only in `source_*` columns. **No API schema includes them**;
exposed identifiers are pseudonyms (`MIMIC-DEMO-###`).

## FHIR integration ledger (added in Phase 9)

Bookkeeping for the Virtual Hospital FHIR feed. These tables hold no clinical values. See
[VIRTUAL_HOSPITAL_FHIR_GUIDE.md](VIRTUAL_HOSPITAL_FHIR_GUIDE.md).

| Table | Purpose | Key columns |
| --- | --- | --- |
| `fhir_resource_receipts` | One row per received resource **version**, making polling idempotent and restart-safe. | Identity: `source_system`, `resource_type`, `resource_id`, `version_id` (unique `uq_fhir_resource_receipts_version`). Timing: `source_last_updated` (cursor), `received_at`. Result: `outcome` (INGESTED, UPDATED, NOT_APPLIED, UNMAPPED, QUARANTINED, DEFERRED), `reason`, `details` (JSONB, non-identifying context), `target_ids` (JSONB, normalized rows produced). |
| `fhir_sync_runs` | One row per polling run, used for feed status. | `source_system`, `started_at`, `finished_at`, `status` (RUNNING, SUCCEEDED, FAILED), `resources_received`, `outcome_counts` (JSONB), `error` (sanitized) |

**Virtual Hospital normalized rows:**
- **Source dataset:** `source_dataset = VIRTUAL_HOSPITAL`.
- **Observation provenance:**
  - `source_table` = `fhir/<source key>/Observation`;
  - `source_row_identifier` = resource id (plus `#<LOINC>` for panel components);
  - `source_item_identifier` = LOINC;
  - `unit` = UCUM code.
- **Patients and stays:** `source_patient_identifier` and `source_stay_identifier` are
  `<source key>/<Type>/<id>`.
- **Exposure:** like all `source_*` columns, these never appear in API responses.
- **Unchanged constraint:** the existing `uq_observations_source_record` constraint is
  unchanged.

### `treatment_events`

One row per source record. For MIMIC `inputevents`, a row is one rate *segment* of an
order; rate changes, pauses and stops create new rows.

| Column | Notes |
| --- | --- |
| `patient_id`, `icu_stay_id` | Composite FK (stay must belong to patient), CASCADE |
| `source_dataset`, `source_table`, `source_row_identifier` | **Unique together** |
| `source_item_identifier` | e.g. `221906` |
| `source_order_identifier`, `source_link_order_identifier` | `orderid` / `linkorderid` (not unique on their own) |
| `medication_name` | From the verified mapping |
| `administration_category` | Source representation, e.g. `Continuous Med` |
| `status` | e.g. `ChangeDose/Rate`, `Paused`, `Stopped`, `FinishedRunning` |
| `start_time`, `end_time`, `recorded_at` | `CHECK end_time >= start_time` |
| `original_rate`, `original_unit`, `original_amount`, `original_amount_unit` | Never converted |

Indexes: `(patient_id, start_time)` and `(icu_stay_id, start_time)`. No courses,
initiation labels or outcomes are stored. Those are later research steps.

**Availability:** `GREATEST(start_time, COALESCE(recorded_at, start_time))`, via
`TreatmentEvent.available_at_expression()`. It is computed at query time, and the stored
`start_time` and `recorded_at` remain the original source values. In demo v2.2, 172 rows
have `recorded_at` before `start_time`.

## Key design decisions

1. **Composite foreign keys for patient/stay consistency.** Observations, assessments and
   alerts store both `patient_id` and `icu_stay_id`. A composite FK `(icu_stay_id,
   patient_id) → icu_stays(id, patient_id)` guarantees that a referenced stay belongs to
   the same patient. When `icu_stay_id` is `NULL`, PostgreSQL's MATCH SIMPLE semantics
   skip the check. Keeping `patient_id` on every row is a deliberate, integrity-checked
   denormalization: the most common query ("everything for this patient") needs no join
   through stays, and stay-less data stays possible.
2. **Cascade rules.** Deleting a patient removes all of their clinical data, for example
   when a dataset is withdrawn. Deleting an assessment keeps any alert that referenced
   it, with the link set to `NULL`, so the alert and its audit trail survive.
   Alert deletion is not exposed by the API; events cascade only so the data stays
   consistent.
3. **Nothing calculated is stored redundantly.** Values such as "latest stay", "latest
   risk level", "is active" and "available at" are computed at query time from indexed
   columns.
4. **Separate tables for assessments, not columns on patients.** Every assessment is
   kept as history, with provenance (`method_*`, `model_*`), so earlier outputs stay
   explainable and auditable after models change.
5. **No clinical validation in the schema.** Value ranges for vital signs are not
   enforced, because judging plausibility is the job of the future data-quality module and
   its findings must stay visible rather than having data silently rejected.
6. **Lifecycle integrity in the database.** Check constraints prevent impossible alert
   states, even from future code paths or manual SQL.

## Future work (not implemented)

- Idempotent MIMIC-IV ingestion (`source` + `source_reference`) and unit normalisation
  that keeps the original values.
- An audited alert lifecycle workflow that writes `alert_events` for every transition,
  with an actor once authentication exists.
- Possible table partitioning of `observations` by time if the volume requires it.
