# MIMIC-IV Clinical Database Demo v2.2 — Inspection & MedSignal Mapping

> **Status:** inspection only. No data has been ingested and no MedSignal model or table
> has been changed. All numbers below are aggregate statistics produced locally by
> `backend/app/data_inspection` (reproducible, see [§12](#12-reproducing-this-report)).
> No patient-level rows or identifiers are included in this document.
>
> MedSignal is a research prototype. Nothing here is a clinical finding; vasopressor
> initiation is discussed only as a *candidate research outcome*, not as a diagnosis of
> deterioration.

**Legend:** ✅ **Confirmed** = measured in the downloaded files. ⚠️ **Assumption** =
interpretation that is not verifiable from the demo alone, so it needs the MIMIC-IV
documentation or the full dataset to confirm.

---

## 1. Dataset overview

| Item | Value |
| --- | --- |
| Location | `data/raw/mimic-iv-demo/2.2/` (git-ignored, local only) |
| Integrity | ✅ 34/34 files match `SHA256SUMS.txt`. The manifest uses single-space separators, which `shasum -c` rejects; the inspection tool verifies it itself. |
| Modules | `hosp/` (22 tables), `icu/` (9 tables). All 31 expected tables are present. |
| Patients | ✅ 100 (`demo_subject_id.csv`); **every** patient has at least one ICU stay |
| Hospital admissions | ✅ 275, of which 128 include an ICU stay |
| ICU stays | ✅ 140 |
| Clinical notes | Not included in the demo |
| Dates | ✅ De-identified: shifted per patient into **2110–2202**. Intervals *within* a patient are real; calendar dates, weekdays and seasons are not, and times cannot be compared across patients. |
| Time zone | ⚠️ Timestamps are naive (no offset). They must be given an explicit, documented zone convention on ingestion. |

## 2. Table inventory

Rows and distinct identifiers per table (✅ all confirmed):

| Table | Rows | Subjects | Admissions | Stays | Purpose |
| --- | ---: | ---: | ---: | ---: | --- |
| hosp/patients | 100 | 100 | | | Demographics (`gender`, `anchor_age`, `anchor_year`, `dod`) |
| hosp/admissions | 275 | 100 | 275 | | Admission/discharge/death times, type, location |
| hosp/transfers | 1,190 | 100 | 275 | | Unit-level movements (`careunit`, `intime`, `outtime`) |
| hosp/services | 319 | 100 | 275 | | Service changes |
| hosp/labevents | 107,727 | 100 | 252 | | Lab results (`charttime` = specimen, `storetime` = result) |
| hosp/d_labitems | 1,622 | | | | Lab dictionary |
| hosp/microbiologyevents | 2,899 | 97 | 171 | | Cultures |
| hosp/prescriptions | 18,087 | 100 | 250 | | Prescribed drugs |
| hosp/pharmacy | 15,306 | 100 | 250 | | Pharmacy orders |
| hosp/emar / emar_detail | 35,835 / 72,018 | 65 | 181 | | Medication administration (not all patients) |
| hosp/poe / poe_detail | 45,154 / 3,795 | 100 | 272 | | Orders |
| hosp/diagnoses_icd / procedures_icd | 4,506 / 722 | 100 / 92 | | | Billing codes (assigned after discharge) |
| hosp/drgcodes, hcpcsevents, omr | 454 / 61 / 2,964 | | | | DRG, HCPCS, outpatient measurements |
| hosp/d_icd_*, d_hcpcs, provider | | | | | Dictionaries |
| **icu/icustays** | 140 | 100 | 128 | 140 | ICU stays (`intime`, `outtime`, `los`, units) |
| **icu/chartevents** | 668,862 | 100 | 128 | 140 | Charted observations, including vital signs |
| **icu/d_items** | 4,014 | | | | ICU item dictionary (`linksto` gives the target table) |
| icu/datetimeevents | 15,280 | 100 | 127 | 138 | Date-valued charting |
| **icu/inputevents** | 20,404 | 99 | 127 | 138 | Infusions and boluses (vasopressors) |
| icu/ingredientevents | 25,728 | 99 | 127 | 138 | Input ingredients |
| icu/outputevents | 9,362 | 100 | 126 | 137 | Outputs (for example urine) |
| icu/procedureevents | 1,468 | 100 | 128 | 138 | ICU procedures (lines, ventilation) |
| icu/caregiver | 15,468 | | | | Caregiver identifiers |

Notable missingness (✅):
- **chartevents:** `valuenum` is null in 61.5% of rows. These are text-valued items; it is
  **0% for the vital-sign items**. `storetime` is null in 0.17%.
- **labevents:** `hadm_id` is null in 26.4% (labs outside admissions), `valuenum` in 11.6%
  and `storetime` in 0.9%.
- **inputevents:** `rate` is null in 45.9% (boluses have no rate). It is populated for
  every vasopressor row.
- **admissions:** `deathtime` is null in 94.5% and `edregtime` in 33.8%.
- **transfers:** `careunit` and `outtime` are null in 23.1% (discharge events).

Every timestamp column parsed without errors.

## 3. Identifiers and relationships

```
patients (subject_id) 1──* admissions (hadm_id) 1──* icustays (stay_id)
            │                     │                        │
            │                     ├── labevents, prescriptions, pharmacy, emar (hadm_id)
            │                     │
            └── labevents rows may have no hadm_id (outpatient labs)
                                                           └── chartevents, inputevents,
                                                               outputevents, procedureevents,
                                                               datetimeevents (stay_id)
```

- `subject_id` identifies a patient; `hadm_id` a hospital admission; `stay_id` an ICU stay.
  Each is unique in its own table (✅).
- Referential integrity (✅): every admission's subject exists, every stay's `hadm_id`
  exists, and every stay's `subject_id` matches its admission's.
- **Multiplicity (✅):**
  - Admissions per patient: 52 patients have 1, 20 have 2, and 28 have 3 or more (max 20).
  - ICU stays per patient: 74 have 1, 16 have 2, and 10 have 3 or more (max 5). Multiple
    stays **do** exist.
  - ICU stays per admission: 119 admissions have 1, 7 have 2, and 2 have 3 or more (max 4).
- **ICU length of stay (✅):**
  - Median 51.7 h (p05 14.8 h, p95 317 h, range 0.6–493 h).
  - 23 stays are shorter than 24 h, and 3 are shorter than 6 h.
  - `los` equals `outtime − intime` exactly.
- **First care unit (✅):** MICU 29, SICU 29, CVICU 25, MICU/SICU 23, TSICU 16, CCU 13, and
  other 5. The unit changes within 11 stays.
- **Stays outside their admission window (✅):** 24 stays fall partly outside their
  admission's `[admittime, dischtime]`. ⚠️ A likely cause is ICU care beginning before the
  formal admission time (for example from the ED); this is not verified.
- **Demographics (✅):** 57 M / 43 F, `anchor_age` median 63 (range 21–91). There are 15
  in-hospital deaths and 31 patients with a date of death.

## 4. Vital-sign item mapping (chartevents)

Candidate item IDs were found by searching `d_items` labels, then **verified** against the
dictionary and their actual use in `chartevents`. Roles:
- **primary:** the routinely charted item;
- **alternative:** a different method or source for the same concept, kept separate and
  never merged silently;
- **excluded:** a label match that is not a patient measurement.

Coverage is the share of the 140 ICU stays with at least one value.

| Vital | Item | Role | Label (d_items) | Category | Unit | Obs | Stays | Coverage | Observed range (min / p01 / median / p99 / max) |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- |
| Heart rate | **220045** | primary | Heart Rate | Routine Vital Signs | bpm | 13,913 | 140 | 100% | 0 / 51 / 90 / 138 / 200 |
| Resp. rate | **220210** | primary | Respiratory Rate | Respiratory | insp/min | 13,913 | 140 | 100% | 0 / 9 / 20 / 36 / 58 |
| | 224690 | alternative | Respiratory Rate (Total) | Respiratory | insp/min | 1,331 | 67 | 48% | ventilator-derived |
| | 224689 | alternative | Respiratory Rate (spontaneous) | Respiratory | insp/min | 1,314 | 66 | 47% | ventilator-derived |
| SpO₂ | **220277** | primary | O2 saturation pulseoxymetry | Respiratory | % | 13,540 | 140 | 100% | 29 / 89 / 97 / 100 / 100 |
| | 220227 | alternative | Arterial O2 Saturation (SaO₂) | Labs | % | 104 | 35 | 25% | blood gas, *not* SpO₂ |
| Systolic BP | **220179** | primary | Non Invasive Blood Pressure systolic | Routine Vital Signs | mmHg | 8,347 | 139 | 99% | 46 / 72 / 113 / 174 / 215 |
| | **220050** | primary | Arterial Blood Pressure systolic | Routine Vital Signs | mmHg | 5,525 | 65 | 46% | 25 / 73 / 112 / 167 / 207 |
| | 225309 | alternative | ART BP Systolic | Routine Vital Signs | mmHg | 486 | 10 | 7% | second arterial-line item |
| | 224167, 227243 | alternative | Manual BP Systolic L / R | Routine Vital Signs | mmHg | 3 / 5 | | | negligible |
| Diastolic BP | **220180** | primary | Non Invasive Blood Pressure diastolic | Routine Vital Signs | mmHg | 8,349 | 139 | 99% | 18 / 32 / 62 / 109 / 162 |
| | **220051** | primary | Arterial Blood Pressure diastolic | Routine Vital Signs | mmHg | 5,524 | 65 | 46% | 21 / 38 / 58 / 91 / 165 |
| | 225310, 224643, 227242 | alternative | ART BP / Manual BP Diastolic | | mmHg | 486 / 3 / 5 | | | |
| Mean arterial pressure | **220181** | primary | Non Invasive Blood Pressure mean | Routine Vital Signs | mmHg | 8,342 | 138 | 99% | 22 / 46 / 74 / 122 / 171 |
| | **220052** | primary | Arterial Blood Pressure mean | Routine Vital Signs | mmHg | 5,560 | 65 | 46% | **−23** / 47 / 76 / 118 / **801** |
| | 225312 | alternative | ART BP Mean | Routine Vital Signs | mmHg | 488 | 10 | 7% | −27 … 302 |
| Temperature | **223761** | primary | Temperature Fahrenheit | Routine Vital Signs | °F | 3,379 | 138 | 99% | 94.0 / 96.3 / 98.4 / 102.1 / 103.4 |
| | **223762** | primary | Temperature Celsius | Routine Vital Signs | °C | 391 | 15 | 11% | 31.1 / 34.5 / 36.9 / 40.4 / **99.0** |
| | 226329 | alternative | Blood Temperature CCO (C) | Routine Vital Signs | °C | 95 | 4 | 3% | catheter-measured |

**Excluded (✅ present, but not patient measurements):**
- Alarm limits: 220046, 220047, 223769, 223770. These appear about 1,200 times each in
  almost every stay; ingesting them as vitals would be a serious error.
- Ventilator **set** rate (224688), IABP-assisted mean (224322), and the skin-temperature
  text item (224027).
- The APACHE temperature input (227054), which has no rows.
- The device and pulmonary pressures in `d_items` (PA, Impella, VAD).

Range values are shown **for inspection only**. They are not thresholds, and extreme
values are reported, not removed.

**Unit consistency (✅):** every vital item has exactly one `valueuom`, which matches its
dictionary unit. Temperature is recorded in **two units through two different items**
(°F dominates; °C appears in 15 stays). Units must be preserved, and any normalisation must
keep the original.

## 5. Coverage and charting frequency (primary items)

| Vital | Stays covered | Obs/stay (median, range) | Median interval | Intervals > 60 min | Intervals > 4 h | First value after ICU admission (median) |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Heart rate | 140/140 | 57 (2–652) | 60 min | 2.2% | 0.06% | 0.17 h |
| Resp. rate | 140/140 | 57 (2–648) | 60 min | 3.3% | 0.07% | 0.17 h |
| SpO₂ | 140/140 | 56 (2–644) | 60 min | 5.9% | 0.13% | 0.22 h |
| Systolic BP (NIBP + arterial) | 139/140 | 63 (2–697) | 60 min | 8.5% | 0.13% | 0.20 h |
| Diastolic BP | 139/140 | 63 (2–697) | 60 min | 8.5% | 0.13% | 0.20 h |
| MAP | 139/140 | 63 (2–699) | 60 min | 8.2% | 0.14% | 0.20 h |
| Temperature (°F or °C) | 139/140 | 16 (1–185) | 240 min | 80.1% | 11.1% | 0.43 h |

✅ The core vital signs are **charted roughly hourly**: about 1.03–1.04 observations per
stay-hour, with p05 intervals of 7–11 min showing additional event-driven charting.
Temperature is charted about every 4 h.

⚠️ These are **nurse-validated charted values, not the raw high-frequency monitor
stream**. Any data-quality conclusions apply to charted EHR data, not to monitoring
devices.

## 6. Timestamp semantics and availability

| Table | Event time | Availability time | Median lag | p95 lag | Lag > 60 min | Negative lag rows | Availability missing |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| icu/chartevents | `charttime` | `storetime` | 19 min | 192 min | 25.1% | 54,144 (8.1%) | 0.17% |
| (vital-sign items) | | | 20–25 min | ~135–150 min | | min ≈ −43 min | |
| icu/datetimeevents | `charttime` | `storetime` | 0 min | 193 min | 18.9% | 591 | 0% |
| icu/outputevents | `charttime` | `storetime` | 17 min | 148 min | 19.9% | 1,457 | 0% |
| icu/inputevents | `starttime` | `storetime` | 5 min | 482 min | 26.5% | 1,088 | 0% |
| icu/procedureevents | `starttime` | `storetime` | 64 min | 5,785 min | 50.4% | 10 | 16.5% |
| hosp/labevents | `charttime` (specimen) | `storetime` (result) | 65 min | 296 min | 54.0% | 0 | 0.9% |
| hosp/microbiologyevents | `charttime` | `storetime` | 73 h | 177 h | 99.96% | 0 | 0.6% |
| hosp/emar | `charttime` | `storetime` | 1 min | 85 min | 6.6% | 1,117 | 0% |

**Interpretation:**
- **Event time vs. availability time:** `charttime` (or `starttime`) is when the event
  clinically happened or is attributed to; `storetime` is when it was entered and
  therefore *could have been seen*. ✅ A quarter of charted values became available more
  than an hour after their charttime.
- **Labs:** `charttime` is specimen collection and `storetime` is result availability
  (✅ median 65 min later). A model using labs at `charttime` would use results before they
  existed.
- **Negative lags (✅):** 8% of chartevents rows have `storetime` before `charttime`.
  ⚠️ A likely cause is values charted ahead of, or rounded to, the hour slot they belong
  to; this is not verified. Their availability time must be treated as `max(charttime,
  storetime)`.
- **Outliers:** the largest chartevents lags are very large (up to about a year) for some
  non-vital items.
- **Stay windows (✅):** 397 vital-item rows are charted outside their stay's
  `[intime, outtime]` window.
- **Admissions (✅):** no discharge precedes its admission. One ED registration is after
  `admittime`.

**Temporal-leakage risks for replay and modelling:**
1. Using `charttime` instead of availability time. MedSignal's existing
   `observations.recorded_at` field and its `as_of` logic already model this; ingestion
   must populate `recorded_at = storetime`.
2. Lab results at specimen time rather than result time.
3. ICD diagnoses, DRG codes and `discharge_location` are assigned **after** discharge.
   They must never be features for in-stay predictions.
4. `deathtime`, `dod` and `outtime`/`los` describe the future relative to any point
   inside the stay.
5. Medication orders (`pharmacy`/`poe`) versus actual administration (`inputevents`,
   `emar`): orders may precede administration and may never be given.
6. Per-patient date shifting means cross-patient calendar features are meaningless.

## 7. Candidate outcome feasibility: new vasopressor initiation within 6 h

**Relevant tables (✅):**
- `icu/inputevents` is the primary source, with `starttime`, `endtime`, `storetime`,
  `rate`/`rateuom`, `amount` and `statusdescription`. Rates are present for all
  vasopressor rows.
- `hosp/emar` covers only 65 patients, and `hosp/pharmacy` and `hosp/prescriptions` cover
  all 100. These are hospital-level sources, for exposure outside the ICU.

**Medication items found in `d_items` (linksto = inputevents) and their use (✅):**

| Item | Label | Class | Rate unit | Infusion rows | Stays | Patients |
| --- | --- | --- | --- | ---: | ---: | ---: |
| 221906 | Norepinephrine | vasopressor | mcg/kg/min | 947 | 33 | 26 |
| 221749 | Phenylephrine | vasopressor | mcg/kg/min | 625 | 33 | 30 |
| 222315 | Vasopressin | vasopressor | units/hour | 55 | 9 | 8 |
| 221289 | Epinephrine | vasopressor | mcg/kg/min | 36 | 4 | 4 |
| 221662 | Dopamine | vasopressor | mcg/kg/min | 28 | 5 | 3 |
| 229617, 229630–229632, 229709, 229764 | Epinephrine., Phenylephrine (50/250, 200/250), Angiotensin II | vasopressor | | 0 | 0 | 0 |
| 221653 / 221986 / 227692 | Dobutamine / Milrinone / Isuprel | inotrope (separate) | | 44 / 15 / 0 | 4 / 2 / 0 | |

Phenylephrine 229789 (an intubation dose in chartevents) is not an infusion and is
excluded.

**Exposure (✅):**
- **Who:** 52 of 140 stays (43 patients) have at least one vasopressor infusion row
  (1,691 rows). Merging rows separated by gaps of 1 h or less gives **125 exposure
  episodes**, a median of 2 per exposed stay.
- **When:** the first episode starts a median of **2.3 h** after ICU admission (p25
  0.5 h, p75 5.0 h). 3 first episodes start before ICU `intime`.
- **Recording lag:** rows were stored a median of 9 min after `starttime`, p95 292 min.
  Infusion starts are therefore also subject to availability lag.

**Baseline status, exploratory (✅ counts):** stays still in the ICU at time *t* with no
vasopressor exposure before *t*, and how many of those have a first vasopressor start after
*t*:

| *t* after ICU admission | In ICU at *t* | Vasopressor-free at *t* | First start after *t* |
| --- | ---: | ---: | ---: |
| 1 h | 139 | 120 | 33 |
| 6 h | 137 | 96 | **11** |
| 12 h | 134 | 90 | 8 |
| 24 h | 117 | 70 | 5 |

**Assessment:**
- **What the demo can confirm (✅):** vasopressor infusions, their start and stop times,
  rates and storage times are identifiable, and ICU baseline exposure can be established
  from `inputevents`.
- **Unverified (⚠️):** whether a patient received vasopressors **before** ICU admission
  (OR, ED, wards) can only partly be checked through `emar`, `pharmacy` and `prescriptions`
  (they mention vasopressors in 27 to 64 admissions). The `emar` data does not cover all
  patients.
- **Too few events (✅):** with roughly 11 candidate initiations after a 6-hour
  vasopressor-free baseline (and 33 after 1 h), the demo is **far too small to train or
  validate** a 6-hour prediction outcome. It **is** suitable for building and testing the
  labelling pipeline, the episode logic and the leakage-safe windowing.
- **Confounding (⚠️):**
  - Phenylephrine is frequent and is often given around procedures, for example in CVICU.
    Restarts after short pauses would also inflate "initiations" unless gap rules are
    defined.
  - Many infusions begin at or near ICU admission, so prevalent use on arrival is common.
  - Treatment reflects clinician decisions and local practice, not only physiology.
- **Status:** no outcome definition is finalised here. Defining "new initiation" (which
  agents, which gap, minimum dose or duration, and how to handle pre-ICU exposure) is a
  research decision, to be made with clinical input and the full MIMIC-IV dataset.

## 8. Data-quality research opportunities

| Dimension | Supported? | Evidence (✅ unless marked) |
| --- | --- | --- |
| Missing observations | Yes | Per-stay gaps are computable. Missingness is mostly **structural**: hourly charting, 4-hourly temperature, and arterial BP only where an arterial line exists (46% of stays). It must not be labelled as erroneous automatically. |
| Irregular intervals | Yes | Median 60 min with p05 7–11 min. Extra measurements cluster around events, which is clinically informative and not noise. |
| Stale measurements | Yes | 2–8.5% of intervals exceed 60 min, and 80% do for temperature. "Staleness" must be item-specific. |
| Duplicates | Limited | No duplicate (stay, item, charttime) rows within vital items. Overlap exists *across* items: the second arterial-line items (225309/225310/225312) run alongside 220050–220052 in 10 stays. |
| Implausible values | Yes (few) | Arterial MAP ≤ 0 (10 rows) and up to 801 mmHg; HR = 0 (3 rows); SpO₂ minimum 29%; RR = 0. ⚠️ These may be artefacts (line flushing, disconnection) or real events; the demo cannot tell which. |
| Unit inconsistencies | Yes | 3 values in the Celsius item are above 50 (maximum 99.0), consistent with Fahrenheit entered as Celsius (⚠️ likely). |
| Inconsistent measurements | Yes | No systolic < diastolic. MAP falls outside [diastolic, systolic] in 7 of 8,284 NIBP and 6 of 5,473 arterial sets. NIBP and arterial values can be compared at the same time. |
| Timing anomalies | Yes | 8% negative storage lag; 397 vital rows outside their stay window. |
| Device / source flags | Partial | `warning` is set on 10–59 rows per vital item; its meaning needs the MIMIC documentation (⚠️). |
| Observation frequency | Yes | About 1 per hour per vital; varies by stay and unit. |

**Constraints:**
- Synthetic corruption experiments, such as injected gaps, unit swaps or spikes, can test
  whether MedSignal's checks *detect injected patterns in charted EHR data*. They **do
  not** demonstrate detection of real medical-device faults, because the data is not raw
  device output.
- With 140 stays, any data-quality statistic has wide uncertainty.

## 9. Mapping to MedSignal domain models

| MedSignal entity | MIMIC-IV source | Proposed mapping | Gaps / required changes |
| --- | --- | --- | --- |
| **Patient** | `hosp/patients` | `patient_identifier` = namespaced source ID, for example `mimic-iv-demo-2.2:subject:<subject_id>`. `display_identifier` = a **new pseudonymous label** (for example `MIMIC-001`), never the raw ID. | Add `source_dataset`. Optional: `sex`, `anchor_age` (only if a model needs them). No names or addresses exist. |
| **ICU Stay** | `icu/icustays` | `admission_identifier` = `…:stay:<stay_id>`, `unit_name` = `first_careunit`, `admission_time` = `intime`, `discharge_time` = `outtime`. | Add `hospital_admission_identifier` (`hadm_id`) and `last_unit_name`. A separate **HospitalAdmission** entity is needed if labs, outcomes or transfers are used. |
| **Clinical Observation** | `icu/chartevents` (vital items only) | `observation_type` from the item map in §4, `numeric_value` = `valuenum`, `unit` = `valueuom` as given, `charted_at` = `charttime`, `recorded_at` = `storetime`, `source` = `mimic-iv-demo-2.2:chartevents`. | Add `source_item_id` and `measurement_method` (non-invasive / arterial / manual / ventilator), so that **NIBP and arterial BP are never merged silently**. Add `source_flags` JSONB (for example `warning`). Add a unique key on (`source`, `source_reference`) for idempotent ingestion. Optionally add a normalised value alongside the original, for °F/°C. |
| **Data Quality Assessment** | none | Computed by MedSignal. The existing `findings` and association table fit. | none |
| **Clinical Risk Assessment** | none | Computed by future models. | Model inputs must respect availability time. |
| **Alert / Alert Event** | none | Generated by MedSignal. | Never derived from billing codes or post-discharge fields. |
| *new* **Medication administration / treatment event** | `icu/inputevents` (+ `hosp/emar`) | itemid, agent, class, `starttime`/`endtime`/`storetime`, rate and unit, status | **Required** for outcome labelling. No current entity fits. |
| *new* **Lab result** (later) | `hosp/labevents` | specimen time → `charted_at`, result time → `recorded_at` | Could reuse Observation with new types, but the semantics (`hadm`-level, reference ranges, flags) argue for a separate table. |
| *new* **Outcome label** (research) | derived | `stay_id`, `prediction_time`, `horizon`, `label`, `definition_version` | Keep research labels separate from operational alerts. |

**Provenance and safety principles:**
- Keep source IDs only in namespaced identifier fields, `source_reference` and
  `source_item_id`. **Never display raw `subject_id`, `hadm_id` or `stay_id` in the UI.**
- Record the dataset version (`mimic-iv-demo-2.2`) on every ingested row.
- **Time-zone convention:** MIMIC times are naive and date-shifted. Store them in
  `timestamptz` using an explicit, documented convention (treat them as UTC). Replay must
  map shifted time onto a simulated clock using offsets relative to ICU `intime`, never
  compare it with wall-clock time, and keep data dated 2110–2202 out of "now"-based
  dashboard logic.
- Ingested MIMIC data must be clearly labelled as such in the UI. It is real
  de-identified data, unlike the current `synthetic-demo` seed.
- Respect the dataset licence: ✅ the demo is distributed under the ODC Open Database
  License (ODbL), per the bundled `LICENSE.txt`. Project policy still keeps the data local:
  it must **not** be sent to external LLM APIs.

## 10. Limitations of the 100-patient demo

- **Size:** 100 patients and 140 stays give wide confidence intervals, few outcome events
  (about 11 candidate vasopressor initiations at 6 h), and no reliable model training or
  validation.
- **Selection:** ⚠️ every patient has an ICU stay, so the demo is not representative of
  hospital or ICU populations in general.
- **Single centre and EHR-charted data:** hourly validated values, not monitor waveforms;
  local charting practice shapes the observed missingness and timing.
- **De-identified, shifted dates:** no seasonality or calendar effects, and no
  cross-patient time alignment.
- **Partial medication coverage outside the ICU:** `emar` covers 65 of 100 patients.
- **Item usage may differ in full MIMIC-IV or other versions:** the item IDs here are
  verified **only for demo v2.2**. The scripts re-verify them at run time and should be
  re-run on any other version.

## 11. Recommendation

The demo **is sufficient** to build and test the full data pipeline, meaning ingestion
with provenance, availability-aware replay, and data-quality checks on real charted data.
It **is not sufficient** to draw any conclusion about early-warning performance or the
vasopressor outcome. Those require credentialed access to full MIMIC-IV.

## 12. Reproducing this report

```bash
cd backend && source .venv/bin/activate
python -m app.data_inspection                 # all analyses
python -m app.data_inspection vitals          # one analysis
python -m app.data_inspection --root /path/to/mimic-iv-demo/2.2 --out /tmp/inspection
```

The tool writes `discover.json`, `profile.json`, `cohort.json`, `vitals.json`,
`vasopressors.json`, `timestamps.json` and `summary.md` to `data/processed/inspection/`
(git-ignored).
- **Read-only and aggregate-only:** it reads source files in chunks and writes aggregate
  statistics only.
- **Byte-reproducible:** two consecutive runs were confirmed identical.
- **No identifiers:** none of the 515 known subject, admission or stay IDs appear in the
  outputs (checked).
- **Fault-tolerant:** missing files and columns are reported rather than causing a crash.
