# MIMIC-IV Demo Ingestion Guide

This guide covers how to load the **MIMIC-IV Clinical Database Demo v2.2** into
MedSignal's PostgreSQL database safely and reproducibly.

> The demo is real, de-identified clinical data (licence: ODC ODbL). Keep it local.
> Never upload the raw files, commit them, or send patient-level rows to external
> services, including cloud LLM APIs. MedSignal is a research prototype; nothing here is
> clinically validated.

Background and verified item IDs: [MIMIC_IV_DEMO_INSPECTION.md](MIMIC_IV_DEMO_INSPECTION.md).
Schema: [DATA_MODEL.md](DATA_MODEL.md).

## 1. Prerequisites

- PostgreSQL running and migrated to the latest revision: `alembic upgrade head`, or
  `docker compose up` (which migrates on start).
- Backend virtual environment (`backend/.venv`) or the `backend` container.
- The dataset downloaded **by you** from PhysioNet. MedSignal never downloads it.

## 2. Expected directory structure

```
data/raw/mimic-iv-demo/2.2/
├── SHA256SUMS.txt          # used to verify the exact published files
├── hosp/patients.csv.gz
├── hosp/admissions.csv.gz
├── icu/icustays.csv.gz
├── icu/d_items.csv.gz
├── icu/chartevents.csv.gz
└── icu/inputevents.csv.gz  # other files are present but not used by ingestion
```

`data/` is git-ignored, apart from its README and placeholders.

## 3. Commands

Run these from `backend/` with the venv active, or with
`docker compose exec backend python -m app.ingestion.cli …`.

| Command | What it does | Writes to the database? |
| --- | --- | --- |
| `python -m app.ingestion.cli inspect` | Checks files, checksums and the item dictionary against the verified mapping | No |
| `python -m app.ingestion.cli ingest --dry-run` | Reads and transforms **everything**, then reports what would be inserted, skipped or rejected | **No** (it only reads, to see what already exists) |
| `python -m app.ingestion.cli ingest --execute` | Ingests idempotently in one all-or-nothing transaction | Yes |
| `python -m app.ingestion.cli validate` | Reconciles database contents with a fresh transformation of the source | No |

Options: `--root <dataset dir>` and `--report-dir <dir>`. Running `ingest` without a mode
flag performs a dry-run.

### Recommended sequence

```bash
python -m app.ingestion.cli inspect
python -m app.ingestion.cli ingest --dry-run      # review data/processed/ingestion/latest-dry-run.md
python -m app.ingestion.cli ingest --execute
python -m app.ingestion.cli validate              # all checks should be "match"
```

### Execute-mode safeguards

- **Writing requires the explicit `--execute` flag.**
- **Production is refused:** the command will not run when `ENVIRONMENT=production`.
- **Exact files only:** source checksums must match `SHA256SUMS.txt`, because row
  identity depends on the exact published files (see §5).
- **Fail-stop checks:** the item dictionary must match the verified mapping, and required
  columns must be present. Any mismatch stops the run before anything is written.
- **All-or-nothing:** every write happens inside one transaction (a savepoint). Any error
  rolls back **everything**.
- **No deletions:** ingestion never deletes, updates or resets anything. Synthetic seed
  records (`SYNTHETIC_DEMO`) are never touched. The seed command's `--reset`/`--clear`
  only touch records with the `SYN-DEMO-` prefix, so it never touches MIMIC records.
- **No data values in logs:** inserts are batched under PostgreSQL's 65,535-parameter
  limit. The SQLAlchemy engine runs with `hide_parameters=True`, and CLI errors are
  reduced to a truncated first line, so data values never reach logs.

## 4. What is ingested

| Entity | Source | Selection |
| --- | --- | --- |
| Patient | `hosp/patients` | All patients (100) |
| ICU stay | `icu/icustays` (validated against `hosp/admissions`) | All stays (140). A stay is rejected if its admission is unknown or belongs to another patient. |
| Observation | `icu/chartevents` | **Primary vital items only** (table below) |
| Treatment event | `icu/inputevents` | Vasopressor items only: 221906 norepinephrine, 221749 phenylephrine, 222315 vasopressin, 221289 epinephrine, 221662 dopamine |

Vital items (verified for demo **v2.2 only**, and re-verified against `d_items` on every
run):

| Item | Observation type | Method | Unit |
| --- | --- | --- | --- |
| 220045 | HEART_RATE | UNKNOWN | bpm |
| 220210 | RESPIRATORY_RATE | UNKNOWN | insp/min |
| 220277 | OXYGEN_SATURATION | OTHER (pulse oximetry) | % |
| 220179 / 220180 / 220181 | SBP / DBP / MAP | NON_INVASIVE | mmHg |
| 220050 / 220051 / 220052 | SBP / DBP / MAP | ARTERIAL | mmHg |
| 223761 | TEMPERATURE | UNKNOWN | °F |
| 223762 | TEMPERATURE | UNKNOWN | °C |

`UNKNOWN` means the source does not state the method. Non-invasive and arterial pressures
share an observation type but always remain distinguishable by `measurement_method` and
`source_item_identifier`.

**Not ingested (documented exclusions):**
- alarm limits;
- ventilator set and measured rates;
- blood-gas SaO₂;
- secondary arterial-line items (225309 / 225310 / 225312);
- manual cuff BP;
- blood temperature;
- IABP mean.

## 5. Provenance and identity

**Pseudonyms:**
- **Patients:** `patient_identifier = MIMIC-IV-DEMO-P###` and
  `display_identifier = MIMIC-DEMO-###`, ranked by numeric `subject_id`.
- **Stays:** `admission_identifier = MIMIC-DEMO-###-S#`, numbered per patient by `intime`.
- **Stability:** these labels are deterministic, and a re-run verifies that existing
  patients keep exactly the same pseudonyms. If they would change, the run aborts.

**Raw identifiers** are stored only in backend provenance columns, and no API schema
exposes them:
- patients: `source_patient_identifier` (`subject_id`);
- ICU stays: `source_stay_identifier` (`stay_id`) and `source_admission_identifier`
  (`hadm_id`).

**Row identity:**
- **The key:** neither `chartevents` (which has no row ID) nor `inputevents` (where
  `orderid` is not unique table-wide) has a safe natural key. `source_row_identifier` is
  therefore the **1-based data-row number within the checksum-verified source file**,
  combined with `source_dataset` and `source_table` in a unique constraint.
- **Order links:** `orderid` and `linkorderid` are kept as `source_order_identifier` and
  `source_link_order_identifier`.

**Labels:**
- `source_dataset = MIMIC_IV_DEMO` on every row.
- `observations.source = "mimic-iv-demo-2.2:chartevents"`.
- `observations.source_reference = "itemid:<id>"`, which is non-identifying.

## 6. Timestamp semantics

| MedSignal field | Source | Meaning |
| --- | --- | --- |
| `observations.charted_at` | `charttime` | When the measurement was taken or charted |
| `observations.recorded_at` | `storetime` | When it became available in the source system |
| `observations.recorded_at_is_fallback` | — | `true` if `storetime` was missing and `recorded_at` was set to `charttime` (0 rows in v2.2) |
| `treatment_events.start_time` / `end_time` | `starttime` / `endtime` | Rate segment period |
| `treatment_events.recorded_at` | `storetime` | Availability time |
| `icu_stays.admission_time` / `discharge_time` | `intime` / `outtime` | |

**Time-zone convention:** MIMIC times are naive and date-shifted per patient (years
2110–2202). They are stored **unchanged, labelled UTC** in `timestamptz` columns, so
`value AT TIME ZONE 'UTC'` reproduces the source text exactly.

> **UTC is a storage label only; source times are timezone-naive and date-shifted, not
> real UTC instants.**

Calendar dates are not real. Only intervals within a patient are meaningful. Future
replay must use elapsed time since ICU admission.

**Source timestamps vs. effective availability.** Stored timestamp columns always hold
the **original source values**. Even inverted ones, where `storetime` precedes
`charttime`/`starttime`, are **never clamped or rewritten**. Effective availability is
**derived at query time** and never stored:

| Entity | Effective availability (derived) | Model expression | Demo v2.2: rows where it differs from `recorded_at` |
| --- | --- | --- | ---: |
| Observation | `GREATEST(charted_at, COALESCE(recorded_at, charted_at))` | `Observation.available_at_expression()` | 961 |
| Treatment event | `GREATEST(start_time, COALESCE(recorded_at, start_time))` | `TreatmentEvent.available_at_expression()` | 172 |

A value therefore never counts as visible before it was charted or started. Each report's
`timestamp_semantics` section states:
- the source-to-stored field mapping;
- the availability rules;
- these counts, plus missing-storetime fallbacks.

## 7. Unit handling

- **Originals are kept:** `numeric_value`/`unit` and `original_value`/`original_unit`
  hold the source `valuenum`/`valueuom` and the raw `value` text, and are never modified.
- **Normalisation:** `normalized_value`/`normalized_unit` are filled only by
  deterministic rules, and the rule is recorded per row in `normalization_rule`:
  - `identity`: the unit equals the item's verified unit;
  - `fahrenheit_to_celsius`: `(F − 32) × 5/9`, rounded to 2 decimals (item 223761);
  - anything else (a missing or unexpected unit) leaves the normalised fields `NULL`.
    Nothing is guessed.
- **Medication units are never converted:** rates (`mcg/kg/min`, `units/hour`) and
  amounts are stored as given.
- **No plausibility judgement:** for example, 99.0 in the Celsius item normalises to
  99.0 °C. Flagging such values is a data-quality task.

## 8. Validation and reconciliation

Reports go to `data/processed/ingestion/` (git-ignored) as JSON and Markdown, with
`latest-<mode>.*` copies. They contain aggregate counts and file checksums only.

**Every dry-run and execute run reports:**
- **Source files:** file checksums and the item-dictionary verification.
- **Patients and stays:** counts and rejection reasons, plus multi-stay statistics.
- **Observations:**
  - rows examined, selected, accepted and rejected (by reason);
  - counts by type, item, method and normalisation rule;
  - missing-storetime fallbacks, rows stored before charttime, rows charted outside the
    stay window, and natural-key duplicates.
- **Treatment events:** counts by medication, status, administration category and rate
  unit.
- **Outcomes:** rows inserted (or that would be inserted) and rows already present.
- **Timestamp semantics:**
  - the source-to-stored timestamp mapping (original values);
  - the *derived* effective-availability rules;
  - counts of rows where availability differs from `recorded_at` (961 observations and 172
    treatment events in v2.2), plus missing-storetime fallbacks (0).
- **Reconciliation against the inspection report:**
  - per-item counts must match;
  - `selected = accepted + rejected`;
  - `accepted = written + already present`.

**`validate` additionally compares the database with a fresh transformation of the
source:**
- totals and per-item, per-method and per-medication counts;
- each stay owned by **exactly** the patient named in the source;
- no cross-dataset links;
- no raw identifier inside any exposed identifier;
- Fahrenheit normalisation consistent with its rule, units preserved, fallback counts
  matching;
- a **field-by-field comparison of every ingested observation and treatment row**.

### Results for demo v2.2 (2026-11-14)

| | Count |
| --- | ---: |
| Patients | 100 |
| ICU stays | 140 (26 patients with more than one stay; at most 5 per patient) |
| chartevents rows examined | 668,862 |
| Vital observations | 86,783 (0 rejected) |
| | HR 13,913 · RR 13,913 · SpO₂ 13,540 · SBP 13,872 · DBP 13,873 · MAP 13,902 · Temp 3,770 |
| | NON_INVASIVE 25,038 · ARTERIAL 16,609 · OTHER 13,540 · UNKNOWN 31,596 |
| | `fahrenheit_to_celsius` 3,379 · `identity` 83,404 · unit mismatches 0 |
| | stored before charttime 961 · charted outside stay window 263 · storetime fallbacks 0 |
| Vasopressor rate segments | 1,691: norepinephrine 947, phenylephrine 625, vasopressin 55, epinephrine 36, dopamine 28 |
| | all "Continuous Med"; statuses ChangeDose/Rate 1,256, FinishedRunning 236, Paused 109, Stopped 90 |
| Reconciliation | 11/11 match. `validate`: 16/16 match, including the field-level comparison. |
| Idempotency | Second `--execute`: 0 inserted, everything reported as already present |

## 9. Limitations

- **Demo v2.2 only:** item IDs, labels and units are re-verified each run. Other versions
  need re-inspection, and different files abort execute mode via the checksum check.
- **Row identity is tied to the exact file:** a re-published file with reordered rows
  would be a different source and would need a fresh ingestion.
- **Treatment events are rate segments, not courses:** no initiation, outcome or episode
  logic exists yet.
- **Methods are merged in "latest" views:** the dashboard and "latest observation"
  endpoints pick the latest value per *type*, so non-invasive and arterial pressures can
  alternate. `measurement_method` is returned so consumers can tell them apart. A
  method-aware policy belongs to the replay and data-quality tasks.
- **MIMIC patients are not "monitored" on the dashboard,** because all their stays are
  discharged and dated 2110 or later. They appear in `/patients` with
  `source_dataset = MIMIC_IV_DEMO`.
- **Not implemented:** data-quality algorithms, risk scoring, alerts, outcome labelling
  and replay.
