# Historical Replay Guide

Historical replay re-plays a **completed ICU stay** as if its information were arriving
live: observations and infusion segments appear only once they had actually become
available. It is a research and demonstration feature, not a hospital integration or
live monitoring.

- **Backend:** `backend/app/replay/` with the routes in `backend/app/api/v1/endpoints/replay.py`.
- **Frontend:** `/replay` (`frontend/src/features/replay/`).
- **API contracts:** [API_CONTRACTS.md](API_CONTRACTS.md#historical-replay).

## 1. Timeline

| Concept | Definition |
| --- | --- |
| t = 0 | ICU admission (`icu_stays.admission_time`) |
| t = duration | ICU discharge (`discharge_time` − `admission_time`), the replay boundary |
| Unit | Integer **elapsed seconds**, shown as `T+hh:mm:ss` (hours may exceed 24) |
| Replayable stays | Completed stays only. A stay with no discharge time returns `409`, because it has no boundary. |

**No calendar dates are returned.** MIMIC-IV dates are shifted per patient and are not
real. The stored timestamps use a UTC *storage label* only (see
[INGESTION_GUIDE.md](INGESTION_GUIDE.md) §6), and replay converts them to elapsed time.
Stored timestamps are only read, never modified.

## 2. Availability rules

A record is in the snapshot at time *t* if and only if:

| Record | Effective availability (model expression) |
| --- | --- |
| Observation | `GREATEST(charted_at, COALESCE(recorded_at, charted_at), COALESCE(received_at, charted_at))`, via `Observation.available_at_expression()`. `received_at` (MedSignal receipt time, Phase 9) is set only for live feeds; for MIMIC and synthetic data it is `NULL`, so the rule reduces to `GREATEST(charted_at, COALESCE(recorded_at, charted_at))`. |
| Treatment segment | `GREATEST(start_time, COALESCE(recorded_at, start_time))`, via `TreatmentEvent.available_at_expression()` |

and `availability <= admission_time + t`.

- **Inverted timestamps** (recorded before charted or started) become visible at the
  charted or start time, never earlier. Their original `recorded_*` value is still
  returned unchanged (`recorded_elapsed_seconds`).
- **A missing recorded time** falls back to the charted or start time.
- **`available_elapsed_seconds`** is rounded *up* to whole seconds, so a record reported
  as available at *t* is always in the snapshot at *t*.

**No future leakage in snapshots:**
- **Observations:** only available ones are returned. "Latest" and "new" queries apply
  the same filter.
- **Running segments:** for a segment still running at *t*, `end_elapsed_seconds`,
  `status` and `amount` are **hidden (null)**, because they reveal a future rate change
  or stop. Rate and start time are shown, since they were known when the segment began.
- **Order-group numbers** are computed only from segments already available.
- **Metadata is different:** `availability_density` (the seek-bar markers) is a
  whole-stay overview. It is not part of any snapshot and must not be used as model input.

## 3. Snapshot contents

`GET /replay/stays/{stay_id}/snapshot?t=<s>[&since=<s>]` returns:

- **`latest`:** the latest available value per **(observation type, measurement method)**.
  Non-invasive and arterial blood pressure are never merged; each has its own row.
  "Latest" means the greatest `charted_at` among available values (ties broken by
  `recorded_at`, then id).
- **`new_observations`:** values that became available in `(since, t]`, up to 100 with
  a total count. The UI calls each step with `since` set to the previous *t*.
- **`treatments`:**
  - `active`: segments running at *t*;
  - `segments`: available segments, newest first, up to 500 with a truncation flag;
  - `order_group`: segments sharing a source order, which are **rate changes, not
    separate courses**.
- **Counts** of available observations and segments, plus `is_end`.

**Determinism.** Identical requests return identical results. Every ordering is total:
- **Observations:** availability, then `charted_at`, type, method, id.
- **Segments:** start time descending, then medication, then id.

### Data quality in snapshots (Phase 8)

Each snapshot also contains `data_quality`, computed by the data-quality engine at the
same instant from the **same availability rule**:
- **Bounded input:** only the latest value per (type, method) and values charted in the
  last 8 h, all available by `t`.
- **No future dependence:** adding future observations provably does not change the
  assessment of an earlier `t`, and identical requests give identical results.
- **Separate from risk:** in the UI it appears as a separate **Data reliability** card
  (shield icons) above the latest values, and flagged values carry a plain-language
  reason. It never affects risk indicators.

See [DATA_QUALITY_GUIDE.md](DATA_QUALITY_GUIDE.md).

### Alerts in snapshots (Phase 11)

Each snapshot also contains `alerts`: alert-engine episodes **reconstructed** from data
available at t. Only episodes raised by t are shown, and clearing is shown only if it
happened by t. Times are given in elapsed seconds. There are no lifecycle actions for
historical data. See [ALERT_ENGINE_GUIDE.md](ALERT_ENGINE_GUIDE.md).

## 4. Out-of-stay records

The inspection found 397 out-of-window rows across *all* candidate items. Alarm limits
and other excluded items are not ingested, so **263** ingested vital observations are
charted outside their stay. Replay keeps every record linked to the stay (nothing is
dropped or rewritten) and applies this policy:

| Case (MIMIC-IV Demo v2.2, ingested data) | Count | Replay behaviour |
| --- | ---: | --- |
| Charted **before admission** | 234 (38 stays) | **Included.** Visible once available, never before t = 0, and flagged `stay_position = BEFORE_ADMISSION`. Its original negative `charted_elapsed_seconds` is kept. |
| Charted **after discharge** | 29 (4 stays) | **Excluded from snapshots** (available after the boundary). Listed by `/events?scope=after_discharge` and counted in metadata. |
| Charted within the stay but **available only after discharge** | 11 | Same as above (they become visible only after discharge). |
| Treatment segments starting before admission or available after discharge | per stay | Same rules: `treatments_started_before_admission` and `treatments_available_after_discharge` |

Every stay's metadata reports these counts (`out_of_stay`), and the UI explains them under
the timeline.

## 5. Frontend

Open `/replay` and pick a stay. The list defaults to MIMIC-IV Demo; synthetic and
Virtual Hospital completed stays and "All" are also available.

**Controls:**
- **Play / pause.** Playback stops automatically at discharge.
- **Restart** from admission.
- **Speed: 1×, 2×, 5×, 10×,** where **1× = 1 simulated minute per real second**.
- **Seek bar** with availability-density markers.

**What you see:**
- **Banner:** a persistent **HISTORICAL REPLAY · SIMULATED TIMELINE** banner naming the
  data source.
- **Latest values:** grouped by type, with one row per method. Values that just arrived
  are highlighted with a `NEW` badge.
- **New this step:** what became available in each step.
- **Infusions:** running segments, plus segment history with *start* and *rate change*
  markers.

**Deep link:** `/replay?stay=<stay_id>&t=<elapsed seconds>` opens a stay at a given
position.

**How playback works:** each one-second tick requests the next backend snapshot with
`since` set to the previous *t*. The browser never loads the stay's full record set.
Steps never overlap: a slow response delays the clock rather than skipping data.

**States:**
- **Loading:** skeletons.
- **Empty:** no replayable stays, or nothing available yet.
- **Error:** playback pauses with a message and a **Retry** button.

## 6. Source independence

Replay uses only the normalised model:
- `icu_stays`, `observations` and `treatment_events`;
- the model availability expressions;
- `measurement_method`.

It has no MIMIC-specific code, so any source that populates the same model is replayable
unchanged. Completed Virtual Hospital stays (Phase 9, simulated FHIR feed) appear under the
**Virtual** source filter, and the live `/virtual-hospital` view uses the same snapshot
builder (`build_snapshot`) with a window ending now. The `source_dataset` filter keeps
synthetic, MIMIC and virtual data apart. See
[VIRTUAL_HOSPITAL_FHIR_GUIDE.md](VIRTUAL_HOSPITAL_FHIR_GUIDE.md).

## 7. Performance and safety

- **Bounded queries:** each query is bounded to one stay and uses the existing indexes
  `(icu_stay_id, observation_type, charted_at)`, `(icu_stay_id, charted_at)` and
  `(icu_stay_id, start_time)`.
- **No N+1:** a snapshot runs a constant number of queries regardless of stay size, and a
  test enforces this. Lists and events are paginated, and snapshot lists are capped.
- **Read-only:** replay never writes to the database.
- **No raw identifiers:** no raw source identifiers (`subject_id`, `hadm_id`, `stay_id`,
  row numbers, order IDs) appear in responses. Stays are shown by pseudonym (for example
  `MIMIC-DEMO-082-S1`).
- **Local only:** no clinical data is sent to external services.

## 8. Limitations

- **Treatment segments only:** no infusion courses, initiation labels or outcomes yet.
- **"Latest" is per type and method:** no fusion or quality weighting across methods.
- **Metadata covers the whole stay:** density markers describe the full stay.
- **Snapshot caps:** a snapshot returns at most 100 new observations and 500 segments,
  with truncation flags. The longest demo stay has 183 segments.
- **Chosen speed base:** 1× is a convention (1 simulated minute per second), not real
  time.
- **No frontend unit-test framework.** Playback, pause, error and retry were verified by
  driving the production build through the Chrome DevTools Protocol.
