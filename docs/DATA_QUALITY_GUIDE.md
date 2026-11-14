# Data Quality & Measurement Reliability Guide

> **Experimental research prototype.** These indicators describe the *recorded data*, not
> the patient. They are not clinically validated, and none of the thresholds below are
> clinical reference ranges.

**Core principle: clinical risk and data reliability are separate dimensions.** A
questionable or missing measurement is a data-quality finding. It is never interpreted as
deterioration, and data quality never changes risk indicators.

Code lives in `backend/app/data_quality/`. The API is part of every replay snapshot (see
[REPLAY_GUIDE.md](REPLAY_GUIDE.md) and [API_CONTRACTS.md](API_CONTRACTS.md#historical-replay)).

## 1. How an assessment is made

`assess(observations, at, admission, profile)` in `engine.py` is a **pure, deterministic
function**:

1. **Availability filter.** It discards every observation not *available* at `at`, using
   `GREATEST(charted_at, COALESCE(recorded_at, charted_at), COALESCE(received_at, charted_at)) <= at`
   (`received_at` exists only for live feeds such as the Phase 9 Virtual Hospital), the same rule as
   `Observation.available_at_expression()`. Future data therefore cannot influence an
   earlier assessment, even if it is passed in. Tests prove this.
2. **Latest values.** It selects the latest available value per (type, measurement
   method), ordered by charted time, then recorded time, then id.
3. **Review window.** It selects the review window: available values charted in the last
   240 min.
4. **Dimensions.** It runs five independent dimensions and combines them.

**Data loading for replay** (`loader.py`) uses exactly two bounded, indexed queries, both
filtered by availability:
- the latest value per (type, method);
- values charted within the longest window (480 min).

No full-stay statistics or future charting patterns are used.

**Persistence.** Assessments are **computed on demand and not stored.** Replay is
read-only, and recomputing from the same available data is deterministic and cheap: a
snapshot takes a constant number of queries. The existing `data_quality_assessments`
table is unchanged. If assessments are persisted later, it can hold them with two small
schema additions (see §7).

## 2. Statuses

| Status | Meaning |
| --- | --- |
| `GOOD` (UI: *Reliable*) | Assessed, no issue |
| `WARNING` (UI: *Check data*) | Something should be reviewed (stale, missing, unusual, inconsistent, ambiguous source) |
| `FAIL` (UI: *Data problem*) | A value cannot be a valid recording, or a logical impossibility (for example diastolic above systolic in the same reading), or very stale data, or nothing expected was charted |
| `INSUFFICIENT_DATA` | Not enough available data to judge (for example the first hour of a stay) |
| `NOT_ASSESSED` | Reserved for dimensions a profile does not assess |

**Finding severities:**
- `FAIL` and `WARNING` set the dimension status.
- `INFO` is context only and never changes a status.

**Overall status:** the **most severe assessed dimension** (FAIL > WARNING > GOOD).
- Dimensions with `INSUFFICIENT_DATA` are listed but do not lower it.
- If nothing could be assessed, the overall status is `INSUFFICIENT_DATA`.
- `overall_explanation` names the dimensions that drove the result.

**Reliability index (experimental):** the mean over *assessed* dimensions of GOOD = 1,
WARNING = 0.5, FAIL = 0, rounded to 3 decimals; `null` if nothing was assessed.
- **What it isn't:** a probability or a validated confidence score.
- **How it's used:** it is shown only as secondary context. It never replaces the overall
  status, which is worst-case, or the individual findings. One FAIL makes the overall
  status FAIL whatever the index is.

## 3. Monitoring profile `icu_charted_vitals`

All thresholds live in `backend/app/data_quality/config.py`. Profiles can be added there
without code changes elsewhere.

The default profile reflects **nurse-charted ICU vitals**. In the MIMIC-IV inspection,
vitals were charted about hourly (median interval 60 min) and temperature about every 4 h.
**It is not a continuous-monitoring profile.** Gaps in charted data usually reflect the
charting schedule or clinical context, not a device fault.

### Freshness

| Type | Expected interval | WARNING (stale) after | FAIL (very stale) after |
| --- | ---: | ---: | ---: |
| HR, RR, SpO₂, SBP, DBP, MAP | 60 min | 120 min | 240 min |
| Temperature | 240 min | 360 min | 480 min |

**How freshness is judged:**
- **Age:** age = assessment time − **charted time** of the latest *available* value.
  Availability decides whether a value can be seen; once seen, its age is measured from
  when the measurement was taken. A value charted 3 h ago but entered just now is 3 h old,
  not "fresh". The availability lag is reported in `details.availability_lag_seconds`.
- **Freshest method wins:** per type, the freshest method decides. Recent arterial
  pressure means blood pressure is not stale, even if the last cuff reading is old. That
  older value is marked `superseded_by_method` and its own age does not drive its status.
- **Stale is not missing:** a type with no value yet is reported as `FRESH-NO-VALUE`
  (INFO) and judged by completeness.

### Completeness

- **Expected types:** all seven vital types. Each must be charted within its window:
  120 min for vitals, 480 min for temperature.
- **Grace period:** completeness is not judged during the first **60 min** after
  admission (`INSUFFICIENT_DATA`).
- **Statuses:**
  - each missing type is a WARNING (`COMPLETE-MISSING`), with the caveat that it may
    reflect the charting schedule;
  - FAIL only when *no* expected type was charted in its window;
  - GOOD when all are present.

### Plausibility (data-validity screening bounds)

| Type | Canonical unit | FAIL if (invalid recording) | WARNING if (verify) |
| --- | --- | --- | --- |
| Heart rate | bpm | < 0 or > 300 | < 20 (incl. 0) or > 250 |
| Respiratory rate | /min (`insp/min`, `breaths/min`) | < 0 or > 150 | < 1 (i.e. 0) or > 80 |
| SpO₂ | % | < 0 or > 100 | < 50 |
| Systolic BP | mmHg | ≤ 0 or > 400 | < 40 or > 300 |
| Diastolic BP | mmHg | < 0 or > 300 | < 10 or > 200 |
| Mean arterial pressure | mmHg | ≤ 0 or > 350 | < 20 or > 250 |
| Temperature | °C | < 15 or > 47 | < 25 or > 44 |

**Rationale:**
- **FAIL bounds** are values that cannot be a correct recording of the stated quantity in
  the stated unit. Examples: a percentage above 100, a negative rate, or arterial-line
  flush and zeroing artefacts like a MAP of 801 mmHg.
- **WARNING bounds** are physiologically possible but unusual enough that the recording
  should be verified (probe or signal problems, damping, asystole charted as 0, a
  ventilated patient with no spontaneous breaths).
- **No clinical normality:** these bounds deliberately say nothing about whether a value
  is clinically normal, and patients are never classified as healthy or unhealthy.

**Units (never mixed, never guessed):** the value is compared in the rule's canonical
unit, chosen in this order:
1. the stored `normalized_value`, if its unit is canonical;
2. the original value, if its unit is canonical (alias-aware);
3. for temperature, °F → °C by `(F − 32) × 5/9`, the ingestion formula.

Any other unit gives `PLAUS-UNIT-UNRECOGNISED` (WARNING) and the value is not judged.

A °C-item value between 86 and 113 carries the hint "possibly °F recorded as °C". It is
reported as found, never corrected, and original values are never changed.

### Consistency

- **Blood-pressure sets:**
  - systolic, diastolic and mean values form a set only if they have the **same
    measurement method** and were charted within **5 min** of each other;
  - sets with an `UNKNOWN` method are not paired;
  - **arterial and non-invasive values are never compared** (INFO
    `CONS-CROSS-METHOD-NOT-COMPARED`), so a patient is never flagged because two
    different methods disagree.
- **Blood-pressure rules:**

  | Rule | Severity | Condition |
  | --- | --- | --- |
  | `CONS-DBP-ABOVE-SBP` | FAIL | DBP > SBP in the same reading |
  | `CONS-DBP-EQUALS-SBP` | WARNING | DBP = SBP |
  | `CONS-MAP-OUTSIDE-RANGE` | WARNING | MAP outside [DBP − 5, SBP + 5] mmHg |

- **Dual-unit temperature:** a °F and a °C value charted within **15 min** of each other
  that differ by more than **1 °C** after conversion trigger
  `CONS-TEMPERATURE-UNITS-DISAGREE` (WARNING).

### Provenance and measurement context

| Rule | Severity | Condition |
| --- | --- | --- |
| `PROV-UNSPECIFIED-SOURCE` | WARNING | `source_dataset = UNSPECIFIED` |
| `PROV-MISSING-SOURCE-REFERENCE` | WARNING | MIMIC value without source table or item |
| `PROV-BP-METHOD-UNKNOWN` | WARNING | Blood pressure with no measurement method (arterial and cuff are indistinguishable) |
| `PROV-AVAILABILITY-INFERRED` | WARNING | Recording time missing in the source; availability inferred from the charted time |
| `PROV-RECORDED-BEFORE-CHARTED` | INFO | Stored before the charted time; treated as available from the charted time |
| `PROV-CHARTED-BEFORE-ADMISSION` | INFO | Charted before ICU admission |
| `PROV-NOT-NORMALIZED` | INFO | No normalized value; the original unit is used |
| `PROV-SYNTHETIC-DATA` | INFO | Synthetic demonstration records present |

Findings are aggregated per rule, so each lists up to 25 affected observation ids plus a
count. Observation ids are MedSignal UUIDs; no raw source identifiers are returned.

## 4. Response structure

The snapshot field `data_quality` (or `GET /replay/stays/{id}/quality?t=`) contains:
- `overall_status`, `overall_explanation`, `reliability_index`, `profile`,
  `assessed_elapsed_seconds`, `observations_considered` and `disclaimer`;
- `dimensions[]`: `{dimension, status, summary, assessed_items, findings[]}`;
- `findings[]`: `{rule_id, dimension, severity, message, observation_type,
  measurement_method, observation_ids, value, unit, threshold, details}`;
- `measurements[]`: per latest value (type, method), with `age_seconds`,
  `freshness_status`, `stale_after_seconds`, `superseded_by_method`, `status` and its own
  `findings`.

## 5. Evaluation on MIMIC-IV Demo v2.2

Regenerate with `cd backend && python -m app.data_quality.evaluate`. It is read-only, and
the aggregate report goes to `data/processed/data_quality/` (git-ignored). The figures
below are **descriptive statistics about recorded data**. They do not show that the rules
detect device faults, and they say nothing about clinical accuracy.

**Value screening** (each of 86,783 observations checked once): 80 flagged.

| Type / method | Rule | Count | Values |
| --- | --- | ---: | --- |
| Respiratory rate / unknown | REVIEW-LOW (0/min) | 47 | 0 |
| MAP / arterial | INVALID-LOW (≤ 0) | 10 | −22.6 … 0 |
| MAP / arterial | REVIEW-HIGH | 9 | 266 … 331 |
| MAP / arterial | INVALID-HIGH (> 350) | 2 | 376 and 801 |
| MAP / arterial | REVIEW-LOW | 2 | 8.3, 14 |
| Heart rate / unknown | REVIEW-LOW (0 bpm) | 3 | 0 |
| SpO₂ / pulse oximetry | REVIEW-LOW (< 50 %) | 3 | 30 … 47 |
| Temperature (°C item) | INVALID-HIGH (> 47 °C) | 3 | 97.4 … 99.0 (likely °F recorded as °C) |
| SBP / arterial | REVIEW-LOW | 1 | 25 |

**Hourly replay checkpoints** (12,288 across 140 stays):
- **Overall status:** GOOD 77 %, WARNING 16 %, FAIL 7 %.
- **Freshness:** the freshest value of each core vital is a median 55–58 min old (p95
  about 170–220 min). It is stale at 12–15 % of checkpoints.
- **Temperature:** median age 154 min; stale at 5.5 % of checkpoints.
- **Completeness:** each core vital is missing from its 2 h window at 13–16 % of
  checkpoints. This matches the hourly charting with gaps seen in the inspection; it is
  not evidence of device failure.
- **Consistency:**
  - `CONS-MAP-OUTSIDE-RANGE` fired at 94 checkpoints and `CONS-TEMPERATURE-UNITS-DISAGREE`
    at 7;
  - same-method diastolic-above-systolic never occurred;
  - cross-method comparison was skipped (INFO) at 923 checkpoints.
- **Provenance:** no WARNINGs on MIMIC data. Context notes came from stored-before-charted
  values (2,051 checkpoints) and pre-admission values (107).

## 6. Limitations

- **Charted, not continuous, data.** Thresholds are calibrated to charting schedules.
  Real-time monitoring would need a different profile.
- **No device-fault detection.** The engine has no access to device signals, so it cannot
  tell artefacts from real extreme events. It only says that a value should be verified.
- **Generic, unvalidated bounds.** Bounds and windows are reasoned defaults, not
  population-specific or validated, and patient context (ventilation, procedures,
  resuscitation) is not considered.
- **Fixed-tolerance consistency.** Consistency uses fixed tolerances. Oscillometric MAP
  is measured, not calculated, so small discrepancies are expected; only values outside
  the S–D range plus 5 mmHg are flagged.
- **Coarse reliability index.** It is equal-weighted and must not be used as a model
  feature or interpreted as a probability.
- **Synthetic seed has no methods.** Its blood pressures have no measurement method, so
  they produce `PROV-BP-METHOD-UNKNOWN` (genuine and intended).
- **Not persisted.** Assessments are not stored (§7).

## 7. Relationship to the `data_quality_assessments` table

The table has four status columns (`PASS / WARNING / FAIL / NOT_ASSESSED`), a reliability
score, `findings` JSONB and an observation link table. It can hold engine results with:
- GOOD → PASS;
- provenance findings in `findings`;
- the assessed observations in the link table.

Two gaps remain, so that mapping is **not** implemented yet:
- **No `INSUFFICIENT_DATA` status.** It would map lossily to `NOT_ASSESSED`.
- **No provenance status column.**

Assessments aren't persisted (replay is read-only), so no migration was needed.
Persisting them later would require adding `INSUFFICIENT_DATA` to the status constraint
and a `provenance_status` column. The dashboard's existing reliability label continues to
read stored assessments only.
