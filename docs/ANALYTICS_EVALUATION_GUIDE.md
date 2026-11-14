# Analytics & Evaluation Guide (Phase 13)

> **Descriptive system analytics, not clinical validation.** These figures describe what
> MedSignal received, how its data-quality checks and **experimental** alert rules
> behaved, and how much activity they produced. They do not show that alerts are
> accurate, predict deterioration or improve outcomes. MedSignal has **no clinical
> prediction model** (Task 10 feasibility gate not passed).

| Area | Location |
| --- | --- |
| Code | `backend/app/analytics/` |
| API | `GET /api/v1/analytics/{sources,overview,data-quality,alerts,evaluation}` |
| UI | `/analytics` |
| Tests | `backend/tests/test_analytics.py`, `frontend/src/features/analytics/format.test.ts` |

## 1. Principles

- **One source at a time.** MIMIC-IV Demo replay and the simulated Virtual Hospital are
  analysed separately. Figures are never summed across sources. Synthetic seed data
  (`SYNTHETIC_DEMO`) is listed in the inventory but never analysed.
- **No new definitions.** Every figure comes from existing engines:
  - the data-quality engine (`data_quality.engine.assess`);
  - the alert-engine timeline (`alert_engine.timeline.build_timeline`);
  - persisted live alerts and their lifecycle (`alert_engine.lifecycle`);
  - the replay availability rule (`Observation.available_at_expression`).

  The only change to existing code is an optional observer on `build_timeline`. It hands
  each instant's data-quality assessment to analytics, so the engine is not run twice.
- **Replay-time correctness.** Nothing that became available after a scope's cutoff is
  used.
- **Unavailable is explicit.** A metric with no valid denominator or no source events is
  `null` with a reason, never a fabricated zero.
- **No identifiers.** Responses carry aggregates only. They contain no patient, stay,
  observation or alert ids, no display labels, no raw MIMIC or FHIR identifiers, and no
  timestamps of individual records.

## 2. Sources and time windows

| Source | Mode | Windows (default) | Meaning |
| --- | --- | --- | --- |
| `MIMIC_IV_DEMO` | `REPLAY_HORIZON` | `6h`, `24h`, `72h`, `7d`, `full` (**full**) | The first *H* hours since each completed stay's ICU admission. `full` runs to discharge. MIMIC dates are shifted, so calendar windows would be meaningless. |
| `VIRTUAL_HOSPITAL` | `LIVE_WINDOW` | `1h`, `6h`, `24h`, `72h`, `7d` (**24h**) | Wall-clock window `(now − W, now]`. Simulated data only. |

Any other source or window, including `full` for the live feed, is rejected with **422**.

**One snapshot instant (`as_of`).** Every response states `scope.as_of`, the single instant
its figures refer to (the live window end).
- The page takes one server-issued instant (`/analytics/sources` → `generated_at`) and
  passes it as `?as_of=` to all four requests. Summary cards, charts, breakdowns and
  statements therefore share one boundary and one denominator.
- Without this, open stays accumulate exposure between requests, and the live rates
  drifted slightly (found in Phase 13).
- *Refresh*, or a new source or window, takes a new instant.
- `as_of` must be timezone-aware and lie within the last hour (otherwise 422). It pins a
  snapshot; it is not a history browser.
- Persisted alert statuses are those at request time.

Per included stay, the scope has two bounds:

- **cutoff**: replay uses `min(admission + H, discharge)`; live uses
  `min(discharge or now, now)`.
- **lower**: replay uses `admission`; live uses `max(admission, now − W)`.

Included stays:
- **Replay:** every completed stay of the source.
- **Live:** stays overlapping the window (`cutoff > lower`).

**Exposure (denominator):** `Σ (cutoff − lower)` over included stays, in **ICU
stay-days**.
- Each stay counts separately, so a patient with two stays counts twice.
- The full-stay MIMIC exposure (515.1 stay-days) equals the "patient-days" of Task 11.

## 3. A. Data overview (`/analytics/overview`)

**Inclusion:** an observation of an included stay, of the selected source, with
`available_at ≤ cutoff`. The live feed also requires `available_at > now − W`.
`available_at` is the later of the charted, recorded and received times.

| Metric | Definition |
| --- | --- |
| `patients` | Distinct patients among included stays |
| `stays` / `stays_with_observations` | Included stays / those with ≥ 1 included observation |
| `observations` | Included observations |
| `observations_per_stay_day` | `observations / exposure`; `null` if the exposure is 0 |
| `by_type`, `by_method`, `by_source_feed` | Counts and shares of included observations. The method is as stated by the source (`UNKNOWN` = not stated). |
| `volume[]` | Per bucket: `by_availability` and `by_charted_time` (the same observations), plus `exposure_stay_hours` |
| `charted_before_origin` | Included observations charted before admission (replay) or before the window start (live). They are counted by availability only. |
| `excluded_available_after_cutoff` | Observations of included stays that became available after the cutoff; never counted |

**Buckets:**
- **Replay:** elapsed time since each stay's admission. Values available before admission
  fall in bucket 0.
- **Live:** time since the window start.
- **Size:** 5 min (1 h), 30 min (6 h), 1 h (24 h), 3 h (72 h), 12 h (7 d) or 1 day
  (full), with at most 60 buckets. The last bucket is open-ended if a stay runs longer.

## 4. B. Data quality (`/analytics/data-quality`)

**Checkpoints.** For each included stay, the engine's assessment is taken at every whole
hour since admission, `admission + k·1 h` for `k ≥ 1` with the checkpoint `≤ cutoff`. The
live feed also requires it to be `> now − W`.
- The assessment at a checkpoint uses only data available then. It is identical to what
  the replay or live view shows at that time; a test compares it with `load_for_stay` +
  `assess`.
- The unit of every distribution is the **stay-hour checkpoint**.

| Metric | Definition |
| --- | --- |
| `checkpoints` | Number of checkpoints (stay-hours assessed) |
| `overall[]` | Count of checkpoints per overall status: `GOOD`, `WARNING`, `FAIL`, `INSUFFICIENT_DATA`. The overall status is the engine's own: the most severe status among the assessed dimensions. |
| `dimensions[].statuses` | The same, per dimension (freshness, completeness, plausibility, consistency, provenance) |
| `dimensions[].checkpoints_flagged` | Checkpoints with ≥ 1 `WARNING` or `FAIL` finding in that dimension |
| `dimensions[].findings[]` | Per rule: the checkpoints at which it fired and its highest severity. `INFO` findings are listed as context only. |
| `top_flagged[]` | Top 10 (measurement type, rule) pairs by checkpoints, excluding `INFO` |
| `measurement_age[]` | Per type, at checkpoints with a value: the age of the freshest value, *checkpoint − charted time* (median, p90) |
| `timing.availability_delay` | `available_at − charted_at` over included observations (median, p90, max) |
| `timing.recording_delay` | `recorded_at − charted_at`, only where the source states a recording time (not a fallback) |
| `timing.receipt_delay` | `received_at − charted_at`, live feed only; `null` for replay |
| `timing.availability_inferred` | Included observations without a source recording time |
| `screening` | Every included observation checked once with `plausibility.check_value`. `flagged` = observations with a finding, by rule and type. |

**Percentiles:**
- **Delays:** computed by SQL `percentile_cont`.
- **Ages:** Python's `statistics` module (`inclusive`). Both use linear interpolation.

**Interpretation:**
- **Missing ≠ faulty.** `COMPLETE-MISSING` means an expected type was not charted in its
  window. That is usually the charting schedule or the clinical context, not a device
  fault.
- **Three clocks.** Measurement age (from charted time), availability delay and recording
  or receipt delay are different quantities and are shown separately.
- **Live feed.** If the simulation is stopped while stays remain open, values keep ageing,
  so freshness and completeness checks fail. That is expected.

**Not reported:**
- **Aggregate reliability index.** It is an experimental per-assessment summary, not a
  probability. Averaging it would imply a precision it does not have.
- **Device-fault or measurement-error rate.** No reference data says which values were
  actually wrong.

## 5. C. Alerts (`/analytics/alerts`)

| | MIMIC-IV Demo | Virtual Hospital |
| --- | --- | --- |
| Basis | `RECONSTRUCTED_REPLAY`: episodes from the alert-engine timeline, as the replay view shows them | `PERSISTED_LIVE`: rows in `alerts` materialized by the live sync |
| Counted when | Raised (`raised_at`) ≤ the stay's cutoff | `triggered_at` (= when the engine raised it) is in `(now − W, cutoff]` |
| Priority | When raised | As stored at materialization (normally when raised) |
| Evidence and condition state | As of the cutoff | Latest persisted |
| Lifecycle | **Not available**: no acknowledgement or resolution history exists | Persisted statuses and events |

| Metric | Definition |
| --- | --- |
| `total` | Alerts counted (above) |
| `per_stay_day` | `total / exposure`; `null` if the exposure is 0 |
| `by_category`, `by_priority`, `by_category_priority`, `by_rule`, `by_evidence_state` | Counts and shares. `by_rule[].per_stay_day` = rule count / exposure. |
| `condition_state` | `ACTIVE` (condition still met at the end of the scope) / `CLEARED` |
| `condition_duration` | Raised → condition cleared, for alerts cleared within the scope (median, p90). A property of the data, **not** a response time. |
| `stays_with_*` | Distinct stays with ≥ 1 alert (any, clinical, verification) |
| `recurrences` | Replay: raised episodes whose rule and scope (rule + type + method) had an earlier raised episode in the stay. Live: `CREATED` events with `recurrence_of`, which is the same definition applied by the sync. |
| `suppressed_transient` | Replay only: conditions that cleared before the rule's minimum duration (never alerts). `null` for live, where they are not persisted. |
| `trend[]` | Alerts per bucket (by raise time) and category, with `exposure_stay_hours` per bucket. In replay, later buckets cover fewer stays. |
| `lifecycle` | Live only: status counts; `acknowledged` / `resolved` = alerts with `acknowledged_at` / `resolved_at` ≤ now; `time_to_acknowledge` / `time_to_resolve` = that time − `triggered_at` (median, p90). These are demo user actions in a simulation, not clinical response times. With no events the count is 0 and the medians are `null`. |

**Consistency with Task 11:** full-stay MIMIC gives 8,615 alerts over 515.1 stay-days,
16.72 per stay-day. This is exactly the `replay-stats` figure in
[ALERT_ENGINE_GUIDE.md §9](ALERT_ENGINE_GUIDE.md).

Rules are **experimental** (`experimental-0.1`): ward or treatment-target thresholds, not
validated for ICU patients. An alert means a rule condition was met in the recorded data.
Without ground truth it is neither a confirmed event nor a true or false positive.

## 6. D. Evaluation summary (`/analytics/evaluation`)

- **Statements** are generated from the three sections above. Each has a `basis`: the
  response fields or documents it comes from. Kinds:
  - `OBSERVATION`: data volume, quality status shares, top finding, screening, alert
    volume and rate, top rule, evidence state, recurrence, lifecycle;
  - `LIMITATION`: Task 11 alert burden, missing lifecycle, no model, no performance
    measurement, dataset size or simulated data.
- **`not_measured[]`** lists metrics that are deliberately absent, each with a reason and
  no value:
  - AUROC / AUPRC;
  - sensitivity / specificity;
  - precision, recall or F1 for deterioration;
  - calibration or predictive accuracy;
  - false-positive or false-negative rates;
  - clinical outcome improvement;
  - whether alerts identify deteriorating patients.
- **`risk_model`** is the Phase 10 status (`available: false`; 23 independent events,
  240 required).

### Why clinical prediction performance cannot be established

- **No model:** no prediction model exists. The Task 10 gate failed: the MIMIC-IV Demo has
  23 independent outcome events for the candidate outcome, and at least 240 are needed
  (see [CLINICAL_RISK_FEASIBILITY.md](CLINICAL_RISK_FEASIBILITY.md)).
- **No reference standard:** alerts are not linked to any validated deterioration label.
  Rule matches cannot be scored as hits or misses.
- **Not representative:** the dataset is small (100 patients) and from a single centre.
  The Virtual Hospital is scripted simulation.

## 7. Source inventory (`/analytics/sources`)

For each source:
- `patients`, `stays`, `completed_stays`, `active_stays` and `observations`;
- `analysed`, the supported `windows` and `default_window`;
- for MIMIC, `precomputed`.

Sources are never summed.

## 8. Performance and bounds

- **Replay freshness:** `scope.replay_analysis_computed_at` states when the cached replay
  analysis was computed. It is served only while the source's data version is unchanged,
  so it is never stale relative to the data.
- **Replay computation:**
  - **Once per data version:** one timeline pass per stay. Observations are streamed by a
    single ordered query (`yield_per`) as plain rows, so one stay is in memory at a time.
  - **Cached in-process:** only compact per-stay records (episodes, hourly checkpoints,
    screening flags) are kept, keyed by source and data version (row count and latest
    timestamps of observations and stays, ruleset version, quality profile).
  - **Timing:** the first MIMIC request takes about 20 s, later ones about 0.2 s. The UI
    explains the wait.
- **Live feed:** computed per request; the window bounds it.
- **SQL aggregation:** counts, distributions, buckets and delay percentiles. Live alert
  analytics use `GROUP BY` queries.
- **Limits:** at most 2,000 stays per request (otherwise 422) and 60 buckets.

## 9. How to read the page without making clinical claims

- **Do** read: "rule X fired N times per stay-day"; "freshness WARNING or FAIL at P% of
  stay-hours"; "M observations were flagged for verification".
- **Don't** read: "the alerts detect deterioration"; "N false alarms"; "data is P%
  reliable"; "missing values are device faults"; any comparison with a clinical model.
- **High alert volume** is evidence that the experimental ruleset needs clinical review,
  not evidence of how sick patients were.
- **Virtual Hospital figures** describe the simulator and the pipeline, not hospital
  behaviour.

## 10. Limitations

- **Cache scope:** the cache lives in a single backend process (lost on restart, first
  request slow).
- **Priority definitions differ slightly:** "when raised" for replay; "when materialized"
  for persisted live alerts. These coincide when the sync runs continuously.
- **Live alert coverage:** live alerts exist only if the alert sync has run, and the
  counts reflect the alert table at request time.
- **Replay-horizon granularity:** horizons are fixed presets. There is no per-stay or
  per-unit filter.
- **Checkpoint granularity:** quality checkpoints are hourly, so finer transient changes
  are not counted. The alert engine still evaluates every 15 min and at each availability
  instant.
