# Clinical Risk Prediction: Feasibility Report (Phase 10)

> **Result: the feasibility gate is NOT passed.** The locally available data (MIMIC-IV
> Demo v2.2) has **23 independent outcome events**. At least **240** are needed to develop
> and validate even a minimal model.
>
> - **No model was trained** and MedSignal produces **no clinical risk scores**.
> - The UI states: *"Clinical prediction model not available — insufficient validated
>   training data."*
> - Nothing here is clinically validated, and MedSignal is not suitable for diagnosis or
>   treatment decisions.

| Area | Location |
| --- | --- |
| Code | `backend/app/risk_prediction/` |
| CLI | `python -m app.risk_prediction.cli feasibility` (aggregate output only) |
| Tests | `backend/tests/test_risk_prediction.py` |
| API | `GET /api/v1/risk-model/status` |

## 1. Research question

> *Can information available at a given point during an ICU stay help identify patients
> who may require a new vasopressor treatment within the next six hours?*

New vasopressor initiation is a **candidate operational escalation proxy**. It is not a
confirmed deterioration event:
- Vasopressors are started for many reasons: sepsis, cardiogenic shock, post-operative
  vasoplegia, sedation-related hypotension, procedures.
- They are also *not* started in some patients who deteriorate (fluids first, goals of
  care, deterioration of another organ system).

A model of this outcome would therefore predict a *clinician action*, shaped by local
practice, not a disease state.

## 2. Candidate outcome definition (`vasopressor_initiation_6h/0.1`)

| Element | Definition |
| --- | --- |
| Eligible medications | The MIMIC-ingested vasopressor items: norepinephrine 221906, phenylephrine 221749, vasopressin 222315, epinephrine 221289, dopamine 221662. All are continuous infusions in the Demo. Dobutamine, milrinone and other inotropes are not included. |
| Course | Rate segments of any of these drugs separated by gaps ≤ 60 min form one course. Rate changes, pauses and drug switches inside a course are **not** initiations. |
| Outcome | Start of the stay's **first** course in (t, t + 6 h], lasting ≥ 30 min (incident definition). |
| Assessment times | Hourly, from ICU admission + 1 h (warm-up) until discharge |
| Eligibility at t | No vasopressor course started at or before t in this stay, including infusions running on ICU arrival |

| Label | When |
| --- | --- |
| POSITIVE | The first course starts in (t, t + 6 h] and lasts ≥ 30 min |
| NEGATIVE | No course in (t, t + 6 h], and the horizon ends before ICU discharge |
| INELIGIBLE | A course already started at or before t. Reasons: `vasopressor_started_before_icu_admission`, `vasopressor_course_started_at_or_before_assessment`. |
| INDETERMINATE | `short_course_in_horizon_possibly_periprocedural` (first course < 30 min), or `horizon_extends_beyond_icu_discharge` (outcome not observable) |

Each label records:
- assessment time and elapsed seconds;
- the definition id;
- eligibility;
- event time, if any;
- the reason;
- provenance: source dataset, treatment source, event medications, and
  `pre_icu_treatment_observed = false`.

**Missing or ambiguous history never becomes NEGATIVE.** Labels are computed in memory by
the CLI and are not stored in the database (no migration). They are research targets,
never shown as diagnoses.

**Event time vs. availability.**
- **Labels** use the infusion **start time**, which is when the treatment began.
- **Features** use **availability** (`GREATEST(start, storetime)`). The start of a
  vasopressor segment is documented a median 9 min later, and in 10% of segments more than
  168 min later. This is why treatment information must never enter features by start time.

**Horizon.** A label never uses information after t + 6 h, with one exception: deciding
that a course started near the end of the horizon lasts ≥ 30 min can need up to 30 min
beyond it. This applied to **4 of 107** positive assessments, which are flagged
`used_data_after_horizon`. Labels are never used as features.

## 3. Data sources and limitations

- **MIMIC-IV Demo v2.2 only:** 100 patients, a public demo subset. **Full MIMIC-IV is not
  available locally.** Nothing here should be read as describing the full dataset.
  Prevalence and coverage in full MIMIC-IV are unknown until it is analysed.
- **Synthetic data excluded:** Virtual Hospital and synthetic-demo data are excluded by
  code (`ALLOWED_SOURCES`; the labeller raises an error for any other source).
- **ICU treatments only:** they come from `icu/inputevents`. Pre-ICU exposure was checked
  separately in the local `hosp` files (aggregate only, §4.4).
  - **Ward exposure:** ward eMAR is available.
  - **Operating room and ED:** anaesthesia records and emergency department
    administrations are **not** in MIMIC-IV, so intra-operative exposure is unobservable.
- **No outcomes beyond ICU discharge** (death, ward vasopressors after discharge) are
  ingested. The horizon is therefore censored at discharge.

## 4. Feasibility results (MIMIC-IV Demo v2.2)

### 4.1 Cohort

| Measure | Value |
| --- | ---: |
| Patients | 100 |
| Completed ICU stays | 140 |
| Patients with more than one stay | 26 (stays per patient: 1 ×74, 2 ×16, 3 ×7, 4 ×2, 5 ×1) |
| Stays with any vasopressor | 52 (43 patients) |
| Vasopressor courses | 125. 30 stays have more than one course (re-initiations, not counted as events). |

First course per stay:

| Category | Stays |
| --- | ---: |
| No vasopressor | 88 |
| Started before ICU admission | 3 |
| Started within the first hour (likely running on arrival) | 16 |
| After warm-up, < 30 min (ambiguous) | 6 |
| After warm-up, ≥ 30 min (**qualifying**) | 27 |

### 4.2 Assessments and labels

| Label | Assessments |
| --- | ---: |
| POSITIVE | 107 |
| NEGATIVE | 4,699 |
| INELIGIBLE: course already started | 6,508 |
| INELIGIBLE: started before ICU admission | 437 |
| INDETERMINATE: horizon beyond discharge | 515 |
| INDETERMINATE: short course in horizon | 22 |
| **Total** | **12,288** |

Prevalence:
- Assessment level: 2.23% (107 / 4,806 determinate eligible).
- Stay level: 22.5% (27 of the 120 stays with eligible assessments).

The 107 positive rows come from only **27 stays and 23 patients**. Hourly rows within a
stay are strongly correlated, so the effective sample size is the number of
**independent events: 23**.

### 4.3 Event timing

| Measure | Value |
| --- | --- |
| Event time after ICU admission | median 4.9 h (IQR 2.4–12.4 h, range 1.3–229 h) |
| Lead time, assessment to event (positives) | median 2.25 h (IQR 1.0–3.6 h) |
| Event medications (per stay) | phenylephrine only 13; norepinephrine 6; norepinephrine + phenylephrine 2; norepinephrine + vasopressin 2; other combinations 4 |

Events cluster in the first hours after ICU admission, which is when post-operative
patients are commonly started on vasopressors.

### 4.4 Label ambiguity (from local hosp files, aggregate)

| Finding | Count |
| --- | ---: |
| Qualifying event stays under a **surgical** service at ICU admission | 14 of 27 |
| Qualifying event stays arriving from the **PACU** | 4 of 27 (12 from wards, 7 from the ED, 4 unknown) |
| All 6 short ambiguous first courses | surgical service; 3 from the PACU |
| Qualifying event stays with **ward vasopressor administration before ICU** (eMAR) | **2 of 27**: their "new" ICU initiation is not new |
| Stays with ward vasopressors before ICU, any category | 7 |
| Phenylephrine-only events | 13 of 27 (often peri-procedural or for sedation-related hypotension) |

Conclusions:
- The ICU-only definition mislabels at least 7% of events (2 of 27) as new.
- Roughly half of the events are plausibly peri-procedural or post-operative, rather than
  unexpected deterioration.
- Intra-operative exposure is unobservable.

### 4.5 Predictor availability (at the 4,806 determinate eligible assessments)

| Vital | Missing (never measured by t) | Trend available | Median age of latest value |
| --- | ---: | ---: | ---: |
| HR | 1.8% | 96.4% | 57 min |
| RR | 1.8% | 96.4% | 57 min |
| SpO2 | 1.8% | 96.3% | 56 min |
| SBP, DBP, MAP | 2.3% | 95.1% | 60 min (max 77 h) |
| Temperature | 2.4% | 87.3% | 154 min |

- No units were unrecognised.
- Data-quality overall status at these assessments: GOOD 3,680, WARNING 786, FAIL 340.
- Predictor coverage is **not** the limiting factor: event count is.

### 4.6 Patient-level leakage risk

- 26 patients have several stays.
- 4 patients have events in more than one stay.
- Splits must therefore be by **patient**; splitting by stay or row would leak.

## 5. Feasibility gate

**Requirements (justified, not arbitrary):**
- **Development: ≥ 10 independent events per candidate parameter.** This is the classical
  lower bound (Peduzzi et al., 1996). Riley et al. (BMJ 2020) show that it is often
  insufficient for limiting overfitting, so it is a *floor*.
  - The smallest defensible model has 14 candidate parameters: the latest value plus a
    missingness indicator for each of the 7 vitals, with no trends, method or quality
    terms.
  - That means **≥ 140 events**.
- **Validation: ≥ 100 events in a patient-level held-out set** (Vergouwe et al., 2005;
  Collins et al., 2016). This is needed for usable precision of AUROC and especially of
  calibration.
- **Events are counted per patient** (first qualifying initiation), not per assessment
  row.

| | Required | Available |
| --- | ---: | ---: |
| Independent events (patients) | **240** | **23** |

**The gate fails by an order of magnitude.**
- **Even development alone fails:** it needs 140 events.
- **Held-out set:** a patient-level 80/20 split would hold out about 5 events. An AUROC on
  5 events has a confidence interval too wide to distinguish a useful model from chance.
  Any metric reported from it would be misleading.

**Consequences, as specified:**
- No model was trained.
- No placeholder predictions or fabricated risk scores exist.
- No additional positives were manufactured.
- No synthetic patients were used.

## 6. Leakage-safe feature pipeline (implemented, for future use)

`app/risk_prediction/features.py` has a pure `compute_features` function plus a database
loader:
- **Availability rule:** only observations with `ObsView.available_at ≤ t` are used. This
  is the replay rule, including MedSignal receipt time.
- **Charted time:** ages and trends use charted time; availability only gates inclusion.
- **Per vital:**
  - latest value in the canonical unit (same conversion as data quality);
  - method;
  - age;
  - count in the last 6 h;
  - previous value of the **same method** 30 min – 6 h earlier, and the change per hour.
- **No imputation:** `None` with explicit `*_missing` and `*_unit_unrecognised` flags.
- **Data quality:** overall and per-dimension status, as separate features. It is never
  merged into risk.
- **Treatment history:** `vasopressor_known_started` uses treatment **availability**, not
  start time.
- **No identifiers; deterministic.** Tests show:
  - future or late-recorded values do not change features;
  - shuffled input gives identical output;
  - the database loader equals the pure function.

## 7. Evaluation design (for when data suffices)

1. **Patient-level splits.** All stays of a patient go in one split. Prefer
   chronological, temporal validation (train on earlier admissions, test on later ones),
   and report it separately from internal cross-validation by patient group.
2. **Assessments are clustered.** Use cluster-robust or bootstrap-by-patient confidence
   intervals.
3. **Baselines first:**
   - a transparent non-ML rule, e.g. latest MAP < 65 mmHg or SBP < 90 mmHg;
   - an established early-warning score such as NEWS2 where the inputs are available;
   - prevalence-only.
   Then a penalised logistic regression. No gradient boosting, SHAP or neural networks
   before these are beaten on held-out patients.
4. **Metrics:**
   - AUPRC (with low prevalence, more informative than AUROC), AUROC;
   - calibration (slope, intercept, plot);
   - sensitivity and PPV at fixed alert rates;
   - lead time;
   - false alerts per patient-day.

   All with patient-bootstrap confidence intervals. With fewer than about 100 test events
   these metrics are not interpretable and must not be presented.
5. **Separate subgroup analysis:** report surgical/post-operative and medical patients
   separately.

## 8. Clinical input still required

- **Confirmed decisions needed:**
  - Should phenylephrine-only, short or post-operative courses count as escalation?
  - Should re-initiation after weaning count, and after what drug-free interval (course
    gap)?
  - Are dobutamine and other inotropes part of the outcome?
- **Pre-ICU exposure:** how to treat it (ED, OR, ward), and whether exclusion or a
  separate stratum is preferred.
- **Endpoint choice:** is vasopressor initiation an acceptable proxy at all, or should a
  composite be used (e.g. MAP < 65 mmHg sustained, lactate rise, vasopressor initiation,
  rapid-response or code event, death)?
- **Horizon and timing:** acceptable horizon, and the minimum useful lead time.
- **Alert burden:** tolerable false alerts per patient-day.

## 9. What is needed to proceed

1. **Data:** credentialed access to **full MIMIC-IV** (PhysioNet). Full MIMIC-IV has
   several hundred times more ICU stays than the Demo. If the Demo's stay-level event rate
   were similar, it would be expected to provide thousands of incident initiations, but
   this is an assumption until the same analysis is re-run there. An external dataset such as eICU-CRD is needed for
   external validation.
2. **Label refinement:**
   - ingest ward eMAR and ED medication data to observe pre-ICU exposure;
   - add surgical/procedure context (ICU arrival from the PACU, service) as an exclusion
     or stratification variable;
   - version the definition (0.2+) after clinician review.
3. **Re-run the gate** (`python -m app.risk_prediction.cli feasibility`) on the new data
   before any training.

## 10. Architecture

- **Two separate axes:** clinical risk and measurement reliability are separate.
  - `risk_prediction/` (no model yet) never reads the reliability index as a risk
    signal. Data-quality statuses are at most *separate input features*.
  - The data-quality engine never consumes risk.
- **API status:** `GET /risk-model/status` reports `available: false`, the reason and the
  feasibility summary. The frontend shows this honest state in Replay and Virtual
  Hospital, next to but separate from the Data reliability card.
- **Dashboard unchanged:** the existing dashboard risk widgets show **stored, illustrative
  synthetic-seed labels**, already marked "illustrative" and "Not validated risk scores".
  Their metrics are unchanged in this phase.
- **Unused model table:** the `risk_assessments` table remains unused by any model.
