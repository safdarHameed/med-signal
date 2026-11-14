# MedSignal API Contracts (v1)

Base URL: `http://localhost:8000/api/v1`. Interactive docs: `/docs` (Swagger) and
`/redoc`. Machine-readable schema: `/api/v1/openapi.json`.

> Most endpoints are read-only. The only writes are alert lifecycle actions
> (acknowledge / resolve, persisted Virtual Hospital alerts) and AI-assistant
> conversations (in memory). Data quality and alerts are computed by MedSignal's engines;
> **no clinical risk is computed** (no validated model exists; see `GET /risk-model/status`).
> Stored risk assessments exist only as hand-assigned labels in the seeded demo data.
> Authentication is not implemented.

## Conventions

| Topic | Rule |
| --- | --- |
| IDs | UUID strings. |
| Timestamps | ISO 8601 with timezone, for example `2030-01-01T08:00:00Z`. Timestamp query parameters **must include a timezone**; naive values return `422`. |
| Enums | Upper-case strings (see [DATA_MODEL.md](DATA_MODEL.md)). Unknown values return `422`. |
| Multi-value filters | Repeat the parameter, for example `?status=NEW&status=ACKNOWLEDGED`. |
| Missing data | Fields are always present; missing values are `null`. "Latest" endpoints return `200` with `assessment: null` when nothing exists. |
| Internal fields | Storage-only fields (for example `observations.created_at`) are not exposed. |

### Pagination

List endpoints accept `page` (≥ 1, default 1) and `page_size` (1 to 100, default 20) and
return:

```json
{ "items": [], "total": 0, "page": 1, "page_size": 20, "total_pages": 0 }
```

`total` counts all matching items. Requesting a page past the end returns `items: []`
with the correct `total`, not an error.

### Errors

Every error uses one envelope. The response also carries an `X-Request-ID` header.

```json
{
  "error": {
    "code": "not_found",
    "message": "Patient 7d1c… was not found.",
    "details": null,
    "request_id": "3f2a…"
  }
}
```

| Status | `code` | When |
| --- | --- | --- |
| 404 | `not_found` | Resource does not exist (or unknown route) |
| 405 | `http_error` | Method not allowed (for example `PATCH /alerts/{id}`) |
| 422 | `validation_error` | Invalid UUID, enum, pagination, naive datetime, or `start >= end` (`details` lists the problems) |
| 500 | `internal_error` | Unexpected error (details are logged, never returned) |

---

## Patients

### `GET /patients`

List patients with their latest ICU stay and latest risk assessment.

| Query param | Type | Description |
| --- | --- | --- |
| `page`, `page_size` | int | Pagination |
| `search` | string (≤ 64) | Case-insensitive substring of `patient_identifier` or `display_identifier`. Wildcards are matched literally. |
| `risk_level` | enum, repeatable | Matches the patient's **latest** risk assessment. Patients without assessments are excluded when this is set. |
| `unit` | string (≤ 128) | Case-insensitive exact match on the unit of the patient's **latest** stay |

Sorted by `display_identifier`.

```http
GET /api/v1/patients?risk_level=HIGH&page_size=1
```

```json
{
  "items": [
    {
      "id": "0b6f6f0e-2a7e-4a52-9a43-3c3f0f8f4a10",
      "patient_identifier": "SYN-SUBJ-00042",
      "display_identifier": "SYN-042",
      "created_at": "2030-01-01T07:00:00Z",
      "updated_at": "2030-01-01T07:00:00Z",
      "latest_stay": {
        "id": "5e0c…",
        "patient_id": "0b6f…",
        "admission_identifier": "SYN-STAY-00042",
        "unit_name": "Synthetic ICU",
        "admission_time": "2030-01-01T08:00:00Z",
        "discharge_time": null,
        "is_active": true
      },
      "latest_risk": {
        "id": "a1d2…",
        "risk_level": "HIGH",
        "risk_score": null,
        "assessment_time": "2030-01-01T09:10:00Z"
      }
    }
  ],
  "total": 1, "page": 1, "page_size": 1, "total_pages": 1
}
```

**Provenance field (Phase 6):** every patient object includes `source_dataset`
(`SYNTHETIC_DEMO` | `MIMIC_IV_DEMO` | `UNSPECIFIED`). Identifiers in responses are always
MedSignal pseudonyms; raw source identifiers (`subject_id`, `hadm_id`, `stay_id`) are
never returned.

### `GET /patients/{patient_id}`

Patient details plus all ICU stays (most recent admission first) and `latest_stay`.
Returns `404` if the patient doesn't exist.

```json
{
  "id": "0b6f…", "patient_identifier": "SYN-SUBJ-00042", "display_identifier": "SYN-042",
  "created_at": "…", "updated_at": "…",
  "latest_stay": { "...": "IcuStay" },
  "stays": [ { "...": "IcuStay" } ]
}
```

### `GET /patients/{patient_id}/stays`

Array of `IcuStay`, most recent admission first. Returns `404` for an unknown patient.

### `GET /patients/{patient_id}/observations/latest`

The latest observation (by `charted_at`) for **every** supported type. Types with no
observation are `null`.

| Query param | Type | Description |
| --- | --- | --- |
| `as_of` | datetime (tz) | Optional. Only observations **available** at or before this time. Availability is `Observation.available_at_expression()`: `GREATEST(charted_at, COALESCE(recorded_at, charted_at), COALESCE(received_at, charted_at))` (`received_at` is set only for live feeds). Supports historical replay. |

The observation type is the key. When several measurement methods exist (for example
non-invasive and arterial systolic BP), the latest of **any** method is returned, and its
`measurement_method` field says which one it is.

```json
{
  "patient_id": "0b6f…",
  "as_of": null,
  "observations": {
    "HEART_RATE": {
      "id": "c9a1…", "patient_id": "0b6f…", "icu_stay_id": "5e0c…",
      "observation_type": "HEART_RATE", "numeric_value": 80.0, "unit": "bpm",
      "charted_at": "2030-01-01T09:00:00Z", "recorded_at": "2030-01-01T09:05:00Z",
      "source": "synthetic", "source_reference": null,
      "source_dataset": "SYNTHETIC_DEMO", "measurement_method": "UNKNOWN",
      "normalized_value": 80.0, "normalized_unit": "bpm"
    },
    "RESPIRATORY_RATE": null,
    "OXYGEN_SATURATION": null,
    "SYSTOLIC_BLOOD_PRESSURE": null,
    "DIASTOLIC_BLOOD_PRESSURE": null,
    "MEAN_ARTERIAL_PRESSURE": null,
    "TEMPERATURE": null
  }
}
```

### `GET /patients/{patient_id}/data-quality/latest`

| Query param | Description |
| --- | --- |
| `as_of` | Optional. Latest assessment with `assessment_time <= as_of`. |

```json
{
  "patient_id": "0b6f…",
  "as_of": null,
  "assessment": {
    "id": "…", "patient_id": "0b6f…", "icu_stay_id": null,
    "assessment_time": "2030-01-01T09:10:00Z",
    "freshness_status": "PASS", "completeness_status": "WARNING",
    "plausibility_status": "NOT_ASSESSED", "consistency_status": "NOT_ASSESSED",
    "reliability_score": null,
    "findings": [ { "dimension": "completeness", "code": "…", "message": "…" } ],
    "method_name": null, "method_version": null,
    "created_at": "…"
  }
}
```

If no assessment exists: `{"patient_id": "…", "as_of": null, "assessment": null}` with
status `200`.

### `GET /patients/{patient_id}/risk/latest`

Same shape and `as_of` semantics as data quality, with a `RiskAssessment`:

```json
{
  "id": "…", "patient_id": "…", "icu_stay_id": null,
  "assessment_time": "…", "risk_level": "UNKNOWN", "risk_score": null,
  "prediction_horizon_minutes": null, "model_name": null, "model_version": null,
  "contributing_factors": [], "created_at": "…"
}
```

## ICU stays

### `GET /stays/{stay_id}`

Returns an `IcuStay`:

```json
{
  "id": "5e0c…", "patient_id": "0b6f…", "admission_identifier": "SYN-STAY-00042",
  "unit_name": "Synthetic ICU", "admission_time": "2030-01-01T08:00:00Z",
  "discharge_time": null, "is_active": true
}
```

### `GET /stays/{stay_id}/observations`

Paginated `Observation` time series for a stay.

| Query param | Type | Description |
| --- | --- | --- |
| `page`, `page_size` | int | Pagination |
| `type` | enum, repeatable | Observation type filter |
| `start` | datetime (tz) | Inclusive lower bound on `charted_at` |
| `end` | datetime (tz) | **Exclusive** upper bound on `charted_at`. `start >= end` returns `422`. |
| `sort_order` | `asc` (default) \| `desc` | By `charted_at` |

```http
GET /api/v1/stays/5e0c…/observations?type=HEART_RATE&type=OXYGEN_SATURATION&start=2030-01-01T08:00:00Z&end=2030-01-01T12:00:00Z
```

## Alerts

### `GET /alerts`

| Query param | Type | Description |
| --- | --- | --- |
| `page`, `page_size` | int | Pagination |
| `patient_id` | UUID | Only alerts for this patient |
| `priority` | enum, repeatable | `CRITICAL`, `HIGH`, `MEDIUM`, `LOW` |
| `alert_type` | enum, repeatable | Alert type filter |
| `status` | enum, repeatable | `NEW`, `ACKNOWLEDGED`, `RESOLVED`, `DISMISSED` |
| `sort_order` | `desc` (default) \| `asc` | By `triggered_at` |

Items are `Alert` objects:

```json
{
  "id": "…", "patient_id": "0b6f…", "patient_display_identifier": "SYN-042",
  "icu_stay_id": "5e0c…",
  "alert_type": "URGENT_CLINICAL_REVIEW", "priority": "HIGH", "status": "NEW",
  "title": "…", "description": "…", "explanation": null,
  "risk_assessment_id": "a1d2…", "data_quality_assessment_id": null,
  "triggered_at": "2030-01-01T09:15:00Z", "acknowledged_at": null, "resolved_at": null,
  "created_at": "…", "updated_at": "…"
}
```

### `GET /alerts/{alert_id}`

`Alert` plus the linked assessments (or `null`) and audit history (oldest first):

```json
{
  "...": "all Alert fields",
  "risk_assessment": { "...": "RiskAssessment" },
  "data_quality_assessment": null,
  "events": [
    { "id": "…", "event_type": "CREATED", "description": "…", "metadata": {}, "occurred_at": "…" }
  ]
}
```

Alert status changes are **not** available yet. `PATCH`, `PUT` and `DELETE` return
`405`. They will arrive with an audited lifecycle workflow.

---

## Dashboard

### `GET /dashboard/overview`

Everything the Overview page needs in **one request**, computed from one consistent
snapshot. It takes no query parameters and runs a fixed number of SQL queries
regardless of patient count (no N+1). Implementation: `backend/app/services/dashboard.py`.

```json
{
  "environment": "development",
  "generated_at": "2026-11-14T00:49:00Z",
  "data_sources": ["synthetic-demo"],
  "metrics": {
    "monitored_patients": 6,
    "elevated_risk": 2,
    "alerts_requiring_review": 4,
    "data_verification_needed": 3
  },
  "risk_distribution": { "low": 2, "moderate": 1, "high": 2, "unknown": 0, "not_assessed": 1 },
  "patients": [
    {
      "patient_id": "…", "display_identifier": "DEMO-001", "icu_stay_id": "…",
      "unit_name": "Demo Ward A",
      "risk_level": "HIGH", "risk_assessed_at": "…",
      "vitals": {
        "heart_rate": { "value": 117.0, "unit": "bpm", "charted_at": "…" },
        "oxygen_saturation": { "value": 91.0, "unit": "%", "charted_at": "…" },
        "systolic_blood_pressure": { "value": 97.0, "unit": "mmHg", "charted_at": "…" },
        "diastolic_blood_pressure": null
      },
      "data_reliability": "RELIABLE",
      "data_quality_assessed_at": "…",
      "last_updated_at": "…"
    }
  ],
  "recent_alerts": [
    {
      "id": "…", "patient_id": "…", "patient_display_identifier": "DEMO-004",
      "alert_type": "URGENT_CLINICAL_REVIEW", "priority": "CRITICAL", "status": "NEW",
      "title": "…", "description": "…", "triggered_at": "…"
    }
  ],
  "alert_trends": [
    {
      "day": "2026-11-08", "total": 5,
      "by_type": {
        "URGENT_CLINICAL_REVIEW": 2, "MEASUREMENT_VERIFICATION": 1,
        "OBSERVATION_UPDATE_REQUIRED": 1, "INFORMATIONAL": 1
      }
    }
  ],
  "alert_trend_days": 7
}
```

#### Calculation rules

**Monitored population**: patients with at least one ICU stay where `discharge_time IS
NULL`, excluding Virtual Hospital stays (`source_dataset = VIRTUAL_HOSPITAL`, a simulated
feed with its own view). If a patient has several open stays, the most recent admission is used, and the
patient is still counted once. The patient metrics, the risk distribution and the
`patients` table all use this same population, so the numbers always agree:
`sum(risk_distribution) == metrics.monitored_patients == len(patients)`.

| Field | Rule |
| --- | --- |
| `metrics.monitored_patients` | Size of the monitored population. |
| `metrics.elevated_risk` | Monitored patients whose **latest stored** risk label (max `assessment_time`, ties broken by `created_at`) has `risk_level = HIGH`. Always equals `risk_distribution.high`. Only seeded demo records carry such labels (hand-assigned, illustrative, **not model output**); the UI does not display this field. |
| `metrics.alerts_requiring_review` | Count of alerts with `status = NEW`, regardless of whether the patient is monitored, **excluding** simulated Virtual Hospital alerts. |
| `metrics.data_verification_needed` | Monitored patients whose `data_reliability` is `STALE`, `INCOMPLETE` or `UNVERIFIED`. |
| `risk_distribution` | Monitored patients bucketed by latest stored risk label (seeded, illustrative; not displayed in the UI). `not_assessed` means the patient has no stored label. |
| `patients[].data_reliability` | Derived from the **latest** data-quality assessment. First match wins: none, or every dimension `NOT_ASSESSED`, gives `NOT_ASSESSED`; freshness `WARNING`/`FAIL` gives `STALE`; completeness `WARNING`/`FAIL` gives `INCOMPLETE`; plausibility or consistency `WARNING`/`FAIL` gives `UNVERIFIED`; otherwise `RELIABLE`. |
| `patients[].vitals.*` | Latest observation per type (by `charted_at`) that was **available** at `generated_at`, meaning `Observation.available_at_expression() <= generated_at`. Can come from any of the patient's stays. `null` when none exists. Systolic and diastolic are returned separately, so a partial blood pressure is visible as such. |
| `patients[].last_updated_at` | Most recent `charted_at` among the patient's latest available observations of any type. `null` if there are none. |
| `patients` order | Latest stored risk label HIGH, then MODERATE, LOW, UNKNOWN, then not assessed; then most recently updated, then `display_identifier`. The UI re-sorts by `display_identifier` and does not show risk labels. |
| `recent_alerts` | Up to 10 **open** alerts (`NEW` or `ACKNOWLEDGED`), ordered by priority (CRITICAL, HIGH, MEDIUM, LOW), then `triggered_at` newest first. |
| `alert_trends` | Alerts counted by **UTC calendar day** of `triggered_at` for the last `alert_trend_days` days, including today, oldest first. Alerts of every status are counted; future-dated alerts and simulated Virtual Hospital alerts are excluded. Every day and every alert type is always present, with `0` meaning no stored alerts, not missing data. |
| `data_sources` | Distinct `observations.source` values among monitored patients, for example `synthetic-demo`. Used by the UI to show provenance. |

**Limitation of the data-verification metric.** The schema stores per-dimension statuses
(`PASS`, `WARNING`, `FAIL`, `NOT_ASSESSED`) but no data-quality algorithm exists yet, so
the metric only reflects whatever assessments have been stored, which today means seeded
synthetic ones. A patient with no data-quality assessment is `NOT_ASSESSED` and is
**not** counted as needing verification. The UI labels these patients explicitly rather
than implying their data is reliable.

**Indexes.** The queries use the existing indexes:
- `(patient_id, assessment_time)` on both assessment tables;
- `(patient_id, observation_type, charted_at)` on observations;
- `(status, priority, triggered_at)` and `triggered_at` on alerts.

No new index was added. The active-stay filter (`discharge_time IS NULL`) is the obvious
candidate for a partial index once real data volumes exist to analyse.

---

## Historical replay

Read-only. All times are **integer elapsed seconds since ICU admission**; no calendar
dates are returned. Only completed stays (with a discharge time) are replayable.
Semantics: [REPLAY_GUIDE.md](REPLAY_GUIDE.md).

Every stay endpoint accepts `patient_id`. If given, the stay must belong to that patient,
otherwise the response is `404`.

| Endpoint | Purpose |
| --- | --- |
| `GET /replay/stays` | Paginated replayable stays (`source_dataset`, `search`, `page`, `page_size`) |
| `GET /replay/stays/{stay_id}` | Metadata: duration, series by (type, method), medications, out-of-stay counts, hourly availability density |
| `GET /replay/stays/{stay_id}/snapshot?t=&since=` | Everything available at `t` |
| `GET /replay/stays/{stay_id}/events` | Paginated events ordered by effective availability |
| `GET /replay/stays/{stay_id}/quality?t=` | Data-quality assessment at `t` (also embedded in snapshots) |

### `GET /replay/stays/{stay_id}/snapshot`

| Param | Rule |
| --- | --- |
| `t` (required) | `0 ≤ t ≤ duration_seconds`, else `422` |
| `since` (optional) | `0 ≤ since ≤ t`. Returns `new_observations` that became available in `(since, t]`. |

```json
{
  "stay": {"stay_id": "…", "patient_id": "…", "patient_display_identifier": "MIMIC-DEMO-082",
           "stay_label": "MIMIC-DEMO-082-S1", "unit_name": "Coronary Care Unit (CCU)",
           "source_dataset": "MIMIC_IV_DEMO", "duration_seconds": 546656,
           "observation_count": 1195, "treatment_segment_count": 47},
  "elapsed_seconds": 6000, "is_end": false,
  "available_observation_count": 23, "available_treatment_segment_count": 1,
  "latest": [
    {"observation_type": "SYSTOLIC_BLOOD_PRESSURE", "measurement_method": "ARTERIAL",
     "age_seconds": 1500,
     "observation": {"id": "…", "value": 75.0, "unit": "mmHg", "normalized_value": 75.0,
       "normalized_unit": "mmHg", "charted_elapsed_seconds": 4500,
       "recorded_elapsed_seconds": 4740, "available_elapsed_seconds": 4740,
       "stay_position": "WITHIN_STAY", "source_dataset": "MIMIC_IV_DEMO",
       "source_item_identifier": "220050", "observation_type": "SYSTOLIC_BLOOD_PRESSURE",
       "measurement_method": "ARTERIAL"}}
  ],
  "since_seconds": 5400, "new_observations": [], "new_observation_count": 0,
  "new_observations_truncated": false,
  "treatments": {
    "active": [{"id": "…", "medication_name": "Epinephrine", "order_group": 1, "rate": 0.05,
                "rate_unit": "mcg/kg/min", "amount": null, "amount_unit": "mg",
                "start_elapsed_seconds": 4380, "end_elapsed_seconds": null, "ongoing": true,
                "status": null, "administration_category": "Continuous Med",
                "available_elapsed_seconds": 4500, "stay_position": "WITHIN_STAY",
                "source_item_identifier": "221289"}],
    "segments": ["…"], "segments_truncated": false
  }
}
```

`end_elapsed_seconds`, `status` and `amount` are `null` while a segment is still running at
`t`, because they would reveal the future.

**Data quality (Phase 8).** Every snapshot includes `data_quality`, an assessment of the
recorded data available at `t`:
- `overall_status` (`GOOD | WARNING | FAIL | INSUFFICIENT_DATA | NOT_ASSESSED`),
  `overall_explanation` and `reliability_index` (experimental, never a probability);
- `dimensions[]`: freshness, completeness, plausibility, consistency and provenance, each
  with findings;
- `measurements[]`: quality per latest value (type and method), including age and
  `superseded_by_method`;
- `disclaimer`.

It never describes the patient's condition. Full schema and rules:
[DATA_QUALITY_GUIDE.md](DATA_QUALITY_GUIDE.md).

### `GET /replay/stays/{stay_id}/quality?t=`

Returns the same `data_quality` object without the rest of the snapshot. Validation is
identical to the snapshot endpoint (`t` within `0..duration_seconds`; `404`, `409` and
`422` as above).

### `GET /replay/stays/{stay_id}/events`

| Param | Rule |
| --- | --- |
| `from_t`, `to_t` | Window in elapsed seconds (default `0`…duration), validated against the boundary, with `from_t ≤ to_t` |
| `kind` | `observation` / `treatment_segment`, repeatable (default both) |
| `scope` | `replay` (default): events visible within the window (pre-admission availability counts as `t = 0`), with running segments masked relative to `to_t`. `after_discharge`: events available only after discharge, never part of a snapshot. |
| `page`, `page_size` | Standard pagination |

Items have the form `{ "kind", "available_elapsed_seconds", "observation" | "treatment_segment" }`.

**Errors:**
- `404`: unknown stay, or a patient/stay mismatch.
- `409`: the stay is still active and has no replay boundary.
- `422`: an invalid `t`, `since` or window, an invalid enum, or a malformed UUID.

---

## Virtual Hospital

Read-only views of the **simulated** FHIR-fed ward (Phase 9; see
[VIRTUAL_HOSPITAL_FHIR_GUIDE.md](VIRTUAL_HOSPITAL_FHIR_GUIDE.md)).

- **No raw identifiers:** responses never contain FHIR resource ids, server URLs or source
  system names, only pseudonyms such as `VH-BED-02`.
- **Real wall-clock instants:** times are real wall-clock instants, because the data is
  simulated live. Elapsed seconds are still provided for the snapshot fields.

| Endpoint | Purpose |
| --- | --- |
| `GET /virtual-hospital/feed` | Feed status: last run (status, counts, sanitized error), last success, run counts, ledger outcome counts, `issues` (resource type, outcome, reason, count), normalized patient, stay and observation counts. Includes `simulated: true`. |
| `GET /virtual-hospital/stays` | Virtual Hospital stays, active first (max 50). Each item: `stay_id`, `patient_id`, `patient_display_identifier`, `stay_label`, `unit_name`, `is_active`, `elapsed_seconds`, `available_observation_count`, `seconds_since_last_observation`. |
| `GET /virtual-hospital/stays/{stay_id}/live?since=` | `LiveSnapshot`: the replay snapshot schema (latest per type and method, new observations since `since`, treatments, embedded `data_quality`) at **now**, or at discharge, plus `as_of` and `is_active`. `404` for stays that are not Virtual Hospital stays. `since` is the previous `elapsed_seconds`, clamped to `[0, t]`. |

The availability rule is the replay rule including MedSignal's receipt time:
`GREATEST(charted_at, COALESCE(recorded_at, charted_at), COALESCE(received_at, charted_at))`.

`GET /dashboard/overview` excludes Virtual Hospital stays from the monitored population.
Completed Virtual Hospital stays are listed by `GET /replay/stays?source_dataset=VIRTUAL_HOSPITAL`.

## Alert engine (Phase 11)

The changes to `/alerts` are additive (existing parameters and fields are unchanged):

| Endpoint | Purpose |
| --- | --- |
| `GET /alerts` | New filters: `category`, `source_dataset`, `icu_stay_id`, `evidence_state` (repeatable). New fields: `category`, `source_dataset`, `simulated`, `rule_id`, `rule_version`, `evidence_state`, `condition_last_met_at`, `condition_cleared_at`. |
| `GET /alerts/{id}` | Adds `evidence` (onset and latest: triggering observations with charted, recorded, received and available times, quality findings, notes), `rule` (definition, source, limitations) and `allowed_actions` |
| `POST /alerts/{id}/acknowledge` | `{"note": string?}`. Only from NEW (otherwise 409). 403 in production (no authentication). |
| `POST /alerts/{id}/resolve` | `{"note": string?}`. From NEW or ACKNOWLEDGED. Engine alerts only after their condition has cleared (otherwise 409). 403 in production. |
| `GET /alerts/rules` | Experimental ruleset (`experimental: true`) with threshold sources and limitations |
| `GET /replay/stays/{id}/alerts?t=` | `ReplayAlerts`: active and recently cleared episodes at elapsed time t, reconstructed from data available then (elapsed seconds only). Also embedded in replay snapshots as `alerts`. |

- **Overview:** `GET /dashboard/overview` excludes Virtual Hospital alerts from
  `alerts_requiring_review` and `recent_alerts`.
- **Semantics:** see [ALERT_ENGINE_GUIDE.md](ALERT_ENGINE_GUIDE.md).

## Clinical risk model

### `GET /risk-model/status`

Reports what MedSignal may claim about clinical risk prediction. There is currently **no
model**, so it never returns a score:

```json
{
  "available": false,
  "status": "NOT_AVAILABLE",
  "message": "Clinical prediction model not available — insufficient validated training data.",
  "explanation": "…",
  "candidate_outcome": "New vasopressor initiation within 6 hours (operational escalation proxy, not a diagnosis of deterioration)",
  "outcome_definition_id": "vasopressor_initiation_6h/0.1",
  "feasibility": {"dataset": "MIMIC_IV_DEMO", "run_date": "2026-11-14", "independent_events": 23, "required_events": 240, "gate_passed": false},
  "documentation": "docs/CLINICAL_RISK_FEASIBILITY.md"
}
```

See [CLINICAL_RISK_FEASIBILITY.md](CLINICAL_RISK_FEASIBILITY.md).

## AI assistant (Phase 12)

Read-only and evidence-linked. See [AI_ASSISTANT_GUIDE.md](AI_ASSISTANT_GUIDE.md).

| Endpoint | Purpose |
| --- | --- |
| `GET /assistant/status` | Provider availability (`available`, `provider`, `model`, `locality`, `unavailable_reason`), the external-data policy, `datasets_permitted` and limits. Never returns keys or endpoint URLs. |
| `POST /assistant/ask` | Ask one question (body below) → `AssistantAnswer` |
| `GET /assistant/sessions/{session_id}` | Active conversation: questions, status, validated answer text and replay time per turn (no evidence or context) |
| `DELETE /assistant/sessions/{session_id}` | Clear a conversation → 204 |

`POST /assistant/ask` body:

```json
{
  "question": "Why was this alert generated?",
  "session_id": null,
  "context": {
    "mode": "LIVE | REPLAY | GENERAL",
    "stay_id": "uuid (LIVE/REPLAY)",
    "elapsed_seconds": 7200,
    "alert_id": "uuid (LIVE only: persisted Virtual Hospital alert)",
    "episode_id": "16 hex chars (REPLAY only: engine episode)",
    "lookback_minutes": 60
  }
}
```

**Validation (422)**, rejected before anything is retrieved:
- the question is empty or longer than 1000 characters;
- context fields are inconsistent with the mode (GENERAL takes no stay; REPLAY needs
  `elapsed_seconds`; `alert_id` is LIVE only; `episode_id` is REPLAY only);
- `lookback_minutes` is outside 15–720;
- the session id is malformed;
- the replay time is beyond the stay (checked against the stay window).

**Checks against existing records:**
- **404:**
  - unknown stay;
  - a LIVE stay that is not a Virtual Hospital stay;
  - an alert that does not belong to the stay;
  - an episode not raised by T;
  - an expired or cleared session.
- **409:**
  - the session belongs to a different context;
  - the session is full (20 questions);
  - the live stay has not started yet.

**Response (`AssistantAnswer`).** `key_facts[]` holds MedSignal's own cited statements
(deterministic, not AI-generated). They are present for every status except `DECLINED`.
`missing_information[]` is also computed by MedSignal. The status determines what else is
filled in:
- `ANSWERED`: the AI explanation, `answer` and `points[]` (`kind` FACT, INTERPRETATION,
  UNAVAILABLE or UNSUPPORTED, plus `refs`).
- `EVIDENCE_ONLY`: `unavailable_reason` (PROVIDER_NOT_CONFIGURED, PRIVACY_POLICY,
  PROVIDER_TIMEOUT, PROVIDER_ERROR, INVALID_PROVIDER_RESPONSE or OUTPUT_WITHHELD) and
  `message`.
- `DECLINED`: a fixed `message`, with no evidence.

Every response also contains:
- `evidence[]`: `ref`, `kind`, `title`, `detail`, `time_label`, `cited` and a `link` that
  holds MedSignal ids only;
- `safety_notes[]`;
- `time_context`: mode, evaluated elapsed time, `as_of` (LIVE only) and look-back;
- `privacy`: `source_dataset`, `simulated`, `sent_to_provider` and `policy`;
- `validation`;
- `disclaimer`.

Provider errors and internal prompts never appear in responses. The assistant cannot
modify observations or alerts.

## Analytics (Phase 13)

Descriptive, per source, never combined, not clinical validation. Definitions are in
[ANALYTICS_EVALUATION_GUIDE.md](ANALYTICS_EVALUATION_GUIDE.md). Responses hold aggregates
only (no ids, labels or record timestamps).

| Endpoint | Purpose |
| --- | --- |
| `GET /analytics/sources` | Per-source inventory: patients, stays (completed or active), observations, `analysed`, `windows`, `default_window`, `precomputed` (MIMIC). Never summed. |
| `GET /analytics/overview?source=&window=` | `DataOverview`: patients, stays, observations, `excluded_available_after_cutoff`, `observations_per_stay_day`, `by_type`, `by_method`, `by_source_feed`, `volume[]` (by availability and by charted time, with exposure), `charted_before_origin` |
| `GET /analytics/data-quality?source=&window=` | `QualityAnalytics`: hourly `checkpoints`, `overall[]`, `dimensions[]` (statuses, flagged, findings), `top_flagged[]`, `measurement_age[]`, `timing` (availability, recording and receipt delay), `screening`, `not_reported[]` |
| `GET /analytics/alerts?source=&window=` | `AlertAnalytics`: `basis` (`RECONSTRUCTED_REPLAY` or `PERSISTED_LIVE`), `total`, `per_stay_day`, breakdowns by category, priority, rule and evidence state, `condition_state`, `condition_duration`, recurrences, `suppressed_transient` (replay), `trend[]`, `lifecycle` (`available: false` for replay) |
| `GET /analytics/evaluation?source=&window=` | `EvaluationSummary`: `statements[]` (`OBSERVATION` / `LIMITATION`, each with `basis`), `not_measured[]` (metric + reason, no values), `risk_model` |

Parameters:
- **`source`** (required): `MIMIC_IV_DEMO` | `VIRTUAL_HOSPITAL`.
- **`window`:**
  - MIMIC: `6h` | `24h` | `72h` | `7d` | `full` (default `full`), a replay horizon since
    each admission;
  - Virtual Hospital: `1h` | `6h` | `24h` | `72h` | `7d` (default `24h`), ending now.
- **`as_of`** (optional): a timezone-aware instant within the last hour. Pass the same value
  to every request of one page so all figures share one boundary. The UI uses
  `/analytics/sources` → `generated_at`.
- Anything else returns **422** `validation_error`.

Every response includes `scope`:
- `source`, `source_label`, `simulated`;
- `window`, `mode`, `description`;
- `horizon_hours` or `window_start` / `window_end`;
- `stays_included`, `exposure_stay_days`;
- `as_of`, `generated_at`, `replay_analysis_computed_at`.

A rate or share with a zero denominator is `null`.

The first MIMIC request after a data change computes the replay analysis (about 20 s);
later requests are cached.

## Frontend integration

| UI area | Source |
| --- | --- |
| Overview page (metrics, table, alert feed, alert chart) | `GET /dashboard/overview` via `frontend/src/services/dashboard.ts`, refreshed every 60 s. Stored risk labels are not displayed; the clinical-risk card uses `GET /risk-model/status`. |
| Header notification bell | `GET /alerts?status=NEW&sort_order=desc&page_size=3` via `services/alerts.ts` |
| AI assistant page (`/assistant`) | `GET /assistant/status`, `POST /assistant/ask`, `DELETE /assistant/sessions/{id}` via `services/assistant.ts` |
| API status pill / Settings system card | `GET /health`, `GET /health/ready` |
| Historical replay page (`/replay`) | `GET /replay/...` via `frontend/src/services/replay.ts` (snapshot per playback step) |
| Alerts page (`/alerts`) | `GET /alerts`, `GET /alerts/{id}`, `POST …/acknowledge|resolve` via `services/alerts.ts` |
| Replay "Alerts at T" card | `alerts` embedded in replay snapshots |
| Clinical risk card (Overview, Replay, Virtual Hospital) | `GET /risk-model/status` via `services/risk-model.ts`: honest "not available" state, no scores |
| Virtual Hospital page (`/virtual-hospital`) | `GET /virtual-hospital/...` via `frontend/src/services/virtual-hospital.ts`, polled every 10 s |
| Analytics page (`/analytics`) | `GET /analytics/sources`, then `overview`, `data-quality`, `alerts` and `evaluation` with one shared `as_of` via `services/analytics.ts` |
| Patients page | Points to Replay and Virtual Hospital (no patient directory in this prototype); `services/patients.ts` is typed but unused |

All paths live in `frontend/src/lib/api-routes.ts`. The frontend no longer contains any
patient or alert records.
