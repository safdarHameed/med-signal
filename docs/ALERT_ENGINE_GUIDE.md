# Alert Engine Guide (Phase 11)

> **Experimental, rule-based software review prompts for a research prototype.**
>
> - Alerts are **not** clinically validated, **not** diagnoses and **not** clinical triage.
> - Thresholds come from published references used *outside their validated context*, or
>   are explicitly marked "experimental, no source". They require clinical review before
>   any real-world use.
> - **No prediction model is used.** None exists; see
>   [CLINICAL_RISK_FEASIBILITY.md](CLINICAL_RISK_FEASIBILITY.md).
> - The risk-model "not available" state is unchanged.

| Area | Location |
| --- | --- |
| Code | `backend/app/alert_engine/` |
| Rules | `config.py` (ruleset `experimental-0.1`) |
| CLI | `python -m app.alert_engine.cli sync-live` / `rules` / `replay-stats` |
| Tests | `backend/tests/test_alert_engine.py` |
| UI | `/alerts`, an "Alerts at T" card in `/replay`, an "Alerts" card per bed in `/virtual-hospital` |

## 1. Categories

| Category | Meaning | Visual language |
| --- | --- | --- |
| **Clinical observation** (`CLINICAL_OBSERVATION`, alert type `OBSERVATION_REVIEW`) | An available measurement met a configured review rule | Heart-pulse icon, solid rose left border |
| **Data verification** (`DATA_VERIFICATION`, types `MEASUREMENT_VERIFICATION` / `OBSERVATION_UPDATE_REQUIRED`) | The data-quality engine found a measurement or data-stream problem | Shield icon, dashed amber left border (shields are reserved for data reliability) |

- The two categories are evaluated independently and **never relabelled**. A patient can
  have either kind without the other.
- A data-verification alert never describes the patient's condition.

## 2. Rules

Each rule is defined once in `config.py`, with:
- a stable id;
- a category;
- a description;
- the required measurement and applicable methods;
- the condition (threshold, persistence or trend);
- a priority;
- an explanation;
- a source and source note;
- explicit limitations;
- the ruleset version.

`GET /alerts/rules` returns all of them.

### Clinical observation rules: thresholds and sources

| Rule | Condition (canonical units) | Priority | Source |
| --- | --- | --- | --- |
| `CLIN-MAP-LOW-SUSTAINED` | MAP < 65 mmHg on 2 consecutive values of the same method, spanning ≥ 15 min | HIGH | Surviving Sepsis Campaign 2021: 65 mmHg is the *initial MAP treatment target* in septic shock. The persistence requirement is experimental. |
| `CLIN-SBP-LOW` | SBP ≤ 90 mmHg | MEDIUM | NEWS2 (RCP 2017), band scoring 3 |
| `CLIN-SPO2-LOW` | SpO2 ≤ 91 % | MEDIUM | NEWS2 SpO2 scale 1, band scoring 3 |
| `CLIN-HR-HIGH` | HR ≥ 131 /min | MEDIUM | NEWS2, band scoring 3 |
| `CLIN-HR-LOW` | HR ≤ 40 /min | MEDIUM | NEWS2, band scoring 3 |
| `CLIN-RR-HIGH` | RR ≥ 25 /min | MEDIUM | NEWS2, band scoring 3 |
| `CLIN-RR-LOW` | RR ≤ 8 /min | MEDIUM | NEWS2, band scoring 3 |
| `CLIN-TEMP-HIGH` | Temperature ≥ 39.1 °C | LOW | NEWS2, band scoring 2 |
| `CLIN-TEMP-LOW` | Temperature ≤ 35.0 °C | LOW | NEWS2, band scoring 3 |
| `CLIN-MAP-FALLING` | Latest MAP ≥ 20 mmHg below the highest MAP of the same method in the previous 2 h | LOW | **Experimental, no source** (example value only) |

**Why these sources are not validation:**
- **NEWS2** was derived for adult *ward* patients, not ICU patients. It scores parameters
  *in combination*, whereas here single bands are used in isolation.
- **MAP 65 mmHg** is a treatment target, not an alarm threshold.
- **No local reference:** the project has no clinician-approved alert thresholds.
- **Alarm burden:** many ICU patients meet these conditions persistently (§9).

### Data-verification rules (derived from data-quality findings)

Only findings of severity WARNING or FAIL raise these alerts. Priority is MEDIUM for a
FAIL finding and LOW for a WARNING; data-verification alerts are never HIGH.

| Rule | Data-quality source | Minimum duration |
| --- | --- | --- |
| `DV-IMPLAUSIBLE` | plausibility | — |
| `DV-STALE` | freshness (overdue latest value) | 60 min |
| `DV-MISSING` | completeness (expected type not charted) | 60 min |
| `DV-INCONSISTENT` | consistency (e.g. diastolic ≥ systolic) | — |
| `DV-METHOD-AMBIGUOUS` | provenance `PROV-BP-METHOD-UNKNOWN` | — |
| `DV-PROVENANCE` | other provenance findings | — |

**Minimum duration** (experimental): overdue or missing conditions must persist 60 min
before an alert is raised. Shorter episodes are counted as **suppressed**, never shown.
Without this, every slightly late hourly charting would raise an alert: on the MIMIC
Demo, about 15,000 such transient episodes were suppressed.

## 3. Data-quality-aware decisions

Clinical rules evaluate the **current series**. For each observation type, this is the
measurement method among the rule's applicable methods whose latest value is newest:
- **Supersession:** a newer compatible measurement (e.g. an arterial value after a cuff
  value) supersedes older-method values, which are listed as context only.
- **No merging:** methods are never merged, so consecutive values must share a method.
- **Units:** values are compared in canonical units, using the same conversion as the
  data-quality engine.

The data-quality assessment at the same instant (a separate input) sets the **evidence
state**. It never changes the priority:

| Evidence state | When | Meaning shown |
| --- | --- | --- |
| `CLINICAL_CONCERN` | Triggering values have no quality findings | Possible concern: review |
| `MEASUREMENT_NEEDS_VERIFICATION` | Any of: plausibility or consistency warning on a triggering value; blood-pressure method not stated; latest value overdue | Verify the measurement; **priority not lowered** |
| `INSUFFICIENT_INFORMATION` | A triggering value fails plausibility (physiologically impossible) | The data cannot support the conclusion; priority unchanged, uncertainty explicit |
| `DATA_PROBLEM` | All data-verification alerts | About the data, not the patient |

**Nothing is silently discarded.**
- **Evidence kept:** the original value, unit, method, charted, recorded, received and
  available times, source, and the related quality findings are stored with the alert.
- **Separate verification alert:** a problematic measurement typically *also* raises its
  own data-verification alert.

## 4. Priority

These are software **review** priorities. They are not clinical triage, and HIGH is not an
emergency diagnosis.
- **Clinical alerts:** the priority configured on the rule.
- **Data-verification alerts:** MEDIUM for a FAIL finding, LOW for a WARNING.
- **Never used:** the data-reliability index and any model score.
- **CRITICAL:** never assigned by the engine. It exists only on legacy seeded demo alerts
  and is labelled "Critical (legacy demo label)" in the UI.
- **UI wording:** "High / Moderate / Low review priority". MEDIUM is displayed as
  "Moderate"; the stored enum is unchanged for compatibility.

## 5. Episodes, deduplication and lifecycle

**Episode:** one continuous period in which a rule's condition holds for one scope (rule
+ observation type + method).
- **No duplicates:** repeated evaluations while it holds update the same episode, and its
  evidence history is kept in `evidence.updates`.
- **Clearing:** when the condition no longer holds, the episode is cleared at that
  instant.
- **Recurrence:** if the condition holds again later, a **new** episode is created, and
  its CREATED event references the previous alert (`recurrence_of`).
- **Identity:** `episode_key` = rule, scope and onset time, unique per stay.

**Persisted lifecycle (live Virtual Hospital only):**

| Status | How it is reached |
| --- | --- |
| NEW | Raised by the engine (CREATED event, occurred at the raise time; `materialized_at` in the metadata) |
| ACKNOWLEDGED | Human action from NEW. It **never** resolves the alert. |
| RESOLVED | Human action from NEW or ACKNOWLEDGED. For engine alerts, **only after the condition has cleared** (otherwise 409). |
| DISMISSED | Legacy seeded alerts only; terminal |

- **Clearing and status:** clearing records `condition_cleared_at` and a
  CONDITION_CLEARED event. It does not change the status.
- **No deletion:** nothing is deleted when a later observation changes the condition.
- **Invalid transitions:** for example acknowledging an acknowledged alert, or resolving a
  resolved one, return **409**.
- **Notes:** an optional note is stored on the event.
- **No suppressed status:** a `SUPPRESSED` status is not used. Suppression happens before
  an alert exists (minimum duration), so there is no alert to change state.
- **Actor:** there is no authentication, so human actions are attributed to "demo-user
  (unauthenticated prototype)". Lifecycle endpoints return **403 in production**.

## 6. Replay: reconstructed on demand

**Decision:** replay alerts are **computed**, never read from the `alerts` table.
`timeline.py` evaluates every availability instant of the stay's observations plus a
15-minute grid. At each instant, only data available then is used:
- the replay availability rule (including MedSignal receipt time);
- the data-quality engine on the same data;
- the rules.

**Correctness guarantees** (each backed by a test):
- **No future data.** The state at an instant depends only on data available at that
  instant, so a timeline computed to a later end shows exactly the same episodes up to T
  as one computed to T.
- **Late-recorded values count only from recording.** A value raises an alert only from
  the time it was recorded, not from its charted time.
- **No lifecycle leakage.** No lifecycle state exists for historical data, so current
  alert state cannot leak backwards.
- **Determinism.** The same source data and T always give the same result.
- **Bounded input.** Each instant uses the latest values per (type, method) plus the
  review window, as the replay data-quality loader does. A test proves this equals
  unbounded evaluation.

**Performance:**
- The largest Demo stay (4,170 observations over 388 h) takes about 0.8 s once. The result
  is then cached per stay and data version.
- Every replay snapshot embeds `alerts`, which is also available via
  `GET /replay/stays/{id}/alerts?t=`.
- Only elapsed seconds are returned, never calendar dates.
- **Grid granularity:** time-driven conditions are evaluated on the 15-minute grid. At an
  arbitrary T, an overdue condition can appear up to 15 min later than in the
  data-quality panel.

**MIMIC source isolation:** MIMIC alerts are never persisted (`sync_live_alerts` refuses
non-live sources). The dashboard counts and recent-alerts feed exclude Virtual Hospital
alerts.

## 7. Virtual Hospital demonstration

`python -m app.virtual_hospital.cli demo` runs, on every tick: publish, sync, then
`sync_live_alerts`. Every alert from this source is labelled
**VIRTUAL HOSPITAL · SIMULATED DATA**. The scenario was extended with:
- **VH-BED-01:** two transient SpO2 dips to 89 %. The SpO2 alert is raised, clears, and
  recurs as a new alert.
- **VH-BED-03:** two heart-rate artefacts of 0 /min. These raise clinical HR ≤ 40 alerts
  marked "verify the measurement", plus a separate DV-IMPLAUSIBLE alert.

Observed in a 14-min demo run:

| Behaviour | Example |
| --- | --- |
| Clinical rules triggered | VH-BED-02 deterioration: SBP ≤ 90, RR ≥ 25, SpO2 ≤ 91, MAP falling, temperature ≥ 39.1 |
| Separate verification alerts | Implausible HR; missing measurements |
| Lifecycle | Acknowledged and resolved through the API |
| Resolution gate | Resolving an alert whose condition was still met returned 409 |
| Recurrence | Linked to the earlier alert |

Seven DV-MISSING alerts per bed cover the scenario's 6-hour history. Those values reached
MedSignal only when the feed started, so MedSignal genuinely had no data for that period.

## 8. API

| Endpoint | Purpose |
| --- | --- |
| `GET /alerts` | Existing endpoint, unchanged parameters. New filters: `category`, `source_dataset`, `icu_stay_id`, `evidence_state` (repeatable). New response fields: `category`, `source_dataset`, `simulated`, `rule_id`, `rule_version`, `evidence_state`, `condition_last_met_at`, `condition_cleared_at`. |
| `GET /alerts/{id}` | Existing detail endpoint, plus `evidence` (onset and latest: observations with all four times, quality findings, notes), `rule` (definition, source, limitations) and `allowed_actions` |
| `POST /alerts/{id}/acknowledge` | Body `{"note": "…"}` (optional). 409 if not NEW; 403 in production. |
| `POST /alerts/{id}/resolve` | Same body. 409 if terminal, or if an engine alert's condition is still met. |
| `GET /alerts/rules` | The experimental ruleset with sources and limitations |
| `GET /replay/stays/{id}/alerts?t=` | Reconstructed alerts at elapsed time t. Also embedded in each replay snapshot as `alerts`. |

- **Compatibility:** all changes are additive.
- **No raw identifiers:** responses contain no raw MIMIC or FHIR identifiers; evidence
  uses internal observation UUIDs only.

## 9. Alert burden on the MIMIC-IV Demo (aggregate)

From `python -m app.alert_engine.cli replay-stats`: 140 stays, 515 patient-days.

| Measure | Raised episodes per patient-day |
| --- | ---: |
| **All rules** | **16.7** |
| DV-MISSING | 5.8 |
| DV-STALE | 5.6 |
| CLIN-RR-HIGH | 1.6 |
| CLIN-MAP-FALLING | 1.2 |
| CLIN-SBP-LOW | 0.95 |
| CLIN-MAP-LOW-SUSTAINED | 0.7 |
| CLIN-SPO2-LOW | 0.4 |
| Each other rule | ≤ 0.2 |

This is a high burden. It reflects ward-derived thresholds applied to ICU patients and
irregular charting. It is a reason for clinical review of the ruleset, and it shows the
alerts must not be used as-is. The UI separates categories, groups verification alerts
and uses calm visual language to limit fatigue.

## 10. Limitations

- **Thresholds:** not validated for ICU use. There is no patient-specific context
  (targets, ventilation, oxygen therapy, medications, goals of care).
- **Trend rule:** `CLIN-MAP-FALLING` has no published source and is sensitive to noise.
  It flaps on the simulated deterioration.
- **Fixed durations:** the 60-min minimum duration and the 15-min grid are experimental.
- **Persisted lifecycle for the Virtual Hospital only.** Historical replay is
  reconstruction only, with no acknowledgement.
- **No escalation, notification, assignment or authentication.** The actor on human
  actions is a placeholder.
- **Corrections not applied:** later FHIR Observation versions are not applied (Phase 9
  policy), so alerts never retract a value already used.
- **No prediction model:** alerts never include risk scores (Phase 10 feasibility gate
  not passed).
