# MedSignal: Hackathon Demo Guide

A repeatable walkthrough of the MedSignal prototype.
- **Time:** about 15 minutes.
- **No AI provider, paid API or credential** is needed: the assistant shows its cited
  MedSignal facts without a language model.

> **Research and hackathon prototype.** Not a medical device and not clinically
> validated. MedSignal does not diagnose, recommend treatment, predict outcomes or act on
> patients. **No clinical prediction model exists.**

## 1. The two data sources (say this first)

| | MIMIC-IV Demo | Virtual Hospital |
| --- | --- | --- |
| What it is | Real, **de-identified historical** ICU data (PhysioNet MIMIC-IV Clinical Database Demo v2.2; 100 patients, 140 stays) | A **simulated** ward: 4 fictional beds published to a local HAPI FHIR R4 server and polled by MedSignal |
| How it is shown | **Replay** in elapsed time since ICU admission (`T+hh:mm:ss`). Dates are shifted per patient for de-identification, so there are no real calendar times. | **Live** wall-clock view, labelled `VIRTUAL HOSPITAL · SIMULATED DATA` everywhere |
| Used to show | Availability timing, data quality, alert reconstruction, alert burden | Incoming FHIR data, a scripted deterioration, a heart-rate-0 artefact, alert lifecycle, assistant |
| Never | A live feed; sent to an external AI provider | Real patients; mixed into MIMIC statistics |

The **Overview** page shows a third, small set of **invented seed records**
(`SYNTHETIC_DEMO`). They exist only to demonstrate the monitoring layout and are labelled
as such.

## 2. Requirements

- Docker Desktop (or Docker Engine + Compose v2). On the host, ports 3000, 8000, 5434 and
  8090 must be free, or overridden (§3).
- **For the MIMIC part:** the MIMIC-IV Demo v2.2 files, obtained by you under the PhysioNet
  terms, placed at `data/raw/mimic-iv-demo/2.2/`. They are **never downloaded
  automatically** and are git-ignored. Ingestion runs from the host, so it also needs
  Python 3.12.
- No internet access is needed after the images are built. No AI provider is needed.

## 3. Configuration

```bash
cp .env.example .env
```

| Variable | Demo value | Note |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | any local password | required |
| `AI_PROVIDER` | `none` (default) | the assistant shows MedSignal facts only |
| `BACKEND_HOST_PORT` / `FRONTEND_HOST_PORT` | `8000` / `3000` | change only if busy |
| `CORS_ORIGINS`, `NEXT_PUBLIC_API_BASE_URL` | match the two ports above | e.g. `http://localhost:3000` and `http://localhost:8000/api/v1` |

The other defaults in `.env.example` are correct for the demo. Never put real secrets in
`.env.example`.

## 4. Start everything

```bash
docker compose up -d --build                                # db, backend, frontend
docker compose --profile virtual-hospital up -d fhir        # local HAPI FHIR (~1 min to healthy)
docker compose ps                                           # all healthy
curl -s localhost:8000/api/v1/health/ready                  # {"status":"ready",...}
docker compose exec backend python -m app.integrations.fhir.cli check   # FHIR server OK
```

Open http://localhost:3000. The header pill should say **API online**.

### One-time: load the MIMIC-IV Demo

This needs the files from §2. Run it from the host, with the database container running:

```bash
cd backend && python3.12 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
python -m app.ingestion.cli ingest --execute     # idempotent; about 87k observations
python -m app.ingestion.cli validate             # database vs. source, field by field
```

### Optional: seed records for the Overview

```bash
docker compose exec backend python -m app.devtools.seed
```

## 5. Before each demo session (about 2 minutes)

```bash
# 1. Fresh, deterministic simulation. Removes ONLY Virtual Hospital data; MIMIC and seed
#    data are untouched.
docker compose exec backend python -m app.virtual_hospital.cli reset --yes

# 2. Start the simulation and leave it running (finite; Ctrl+C is safe; re-running resumes).
docker compose exec backend python -m app.virtual_hospital.cli demo --minutes 20 --tick 10
```

- **On start:** the scenario publishes 6 hours of hourly history at once. That backlog is
  honestly "received late". Live rounds then follow every 30 s.
- **Order of scripted events:** bed 4 discharged (about 4 min), bed 3 heart rate 0 (about
  5 min), bed 2 deteriorating throughout.
- **Lifetime:** the scenario lasts about one hour after it is first published. For another
  session later, reset again.
- **Warm up the MIMIC analytics:** open http://localhost:3000/analytics once. The first
  MIMIC analysis takes about 20 s; later loads are instant.

## 6. Demo script

**Story:** clinical information can be delayed, incomplete or unreliable. MedSignal keeps
*clinical signals* and *measurement uncertainty* apart, so a reviewer can tell "the
patient may need review" from "the data needs checking".

### Step 1: The problem and the system state (Overview, `/`)
- **Show:**
  - the top banner (research prototype, data sources named);
  - the seed-data notice;
  - the **Clinical Prediction Model: Not available** card;
  - the **Clinical risk** card (23 outcome events where 240 are needed).
- **Expected:**
  - 6 seed patients with their data reliability;
  - no risk scores anywhere.
- **Say:** "We tried to build a prediction model. The data cannot support one, so we show
  that honestly instead of a score."

### Step 2: Historical replay and availability time (Replay, `/replay`)
1. Search **`MIMIC-DEMO-085`** and open **MIMIC-DEMO-085-S1**.
2. Drag the timeline (or use the buttons) to **T+02:00:00**.
   - **Expected:** 16 observations available. All five quality dimensions are
     **Reliable**. The `SpO2 ≤ 91 %` clinical alert from T+00:05 is in *Cleared in the
     last 6 h*.
3. Move to **T+02:05:00**.
   - **Expected:** 23 observations. The vital set *charted* at T+01:15 appears only now,
     because it was *recorded* at T+02:00. A mean arterial pressure of **−8 mmHg**
     (arterial line) appears.
- **Say:** "Replay never shows a value before MedSignal could have seen it."

### Step 3: Data quality is separate from clinical signals (same screen)
- **Expected at T+02:05:**
  - **Data reliability: Data problem**. Plausibility shows *1 of 23 recent values need
    attention*; open *Why?*.
  - In *Alerts at T+02:05*: **Clinical observation (0)** and **Data verification (1)**:
    *Implausible measurement: mean arterial pressure*, raised T+02:00:03, moderate review
    priority.
- **Say:**
  - "This is a measurement problem, not a patient finding."
  - "A data-verification alert says nothing about the patient's condition."

### Step 4: The simulated hospital (Virtual Hospital, `/virtual-hospital`)
- **Show:**
  - the `VIRTUAL HOSPITAL · SIMULATED DATA` banner;
  - the four beds (bed 4 shows *DISCHARGED*);
  - the **FHIR feed** card: *Not applied · later version (correction)* ×1 and
    *Unmapped · code has no safe mapping* ×1.
- **Then:** open **VH-BED-02** (scripted deterioration: rising heart rate, respiratory
  rate and temperature; falling SpO2 and BP). Clinical alerts such as `SpO2 ≤ 91 %` or
  `Respiratory rate ≥ 25 /min` appear in the *Clinical observation* column.
- **Then:** open **VH-BED-03**. A **heart rate of 0 bpm** (probe artefact) shows as a data
  problem with a *Data verification* alert.

### Step 5: An alert, its evidence and its lifecycle (Alerts, `/alerts`)
1. Filter **Source: Virtual Hospital**. Open *VH-BED-03 · Implausible measurement: heart
   rate*.
   - **Expected:**
     - the *Data verification* badge, low review priority;
     - *Why the rule fired* (`DV-IMPLAUSIBLE`), the finding *Heart rate of 0 bpm is
       unusually low; verify the measurement (PLAUS-REVIEW-LOW, WARNING)*, and the
       threshold source;
     - the history.
2. Click **Acknowledge**.
   - **Expected:** status *Acknowledged*; the history gains an *acknowledged* event.
   - **Note:** an alert can be **resolved** only after its condition has cleared, so
     acknowledging never resolves it.

### Step 6: The AI assistant explains, without acting (`/assistant`)
1. From the alert, click **Ask the assistant to explain this alert**, then *Why was this
   alert generated?* and **Send**.
   - **Expected (no provider configured):**
     - a notice *AI provider not configured*;
     - **From MedSignal records**: cited facts with `[A2]`-style references (rule, finding,
       evidence state, priority reason, onset and raise times, lifecycle);
     - supporting evidence with *Open* links;
     - *No data left MedSignal for this answer.*
2. Try *What dose should I give?* or *Acknowledge this alert*.
   - **Expected:** declined; no data read; nothing changed.
3. **Optional:** in **Replay** context (MIMIC-DEMO-085-S1 at T+02:05), ask *What changed
   during the last hour?*
   - **Expected:** facts only from data available by T+02:05.
   - With an external provider configured, MIMIC context is **never sent**
     (`PRIVACY_POLICY`).

### Step 7: Analytics and the honest limitation (`/analytics`)
1. **MIMIC-IV Demo · replay**, **Full stay**:
   - **Expected:**
     - 86,743 observations; 140 stays (100 patients); 515.1 stay-days;
     - quality WARNING or FAIL at 23.3% of 12,288 stay-hours;
     - **8,615 alerts = 16.7 per stay-day** (mostly data verification);
     - an evaluation summary listing AUROC, sensitivity and the rest under *Not measured,
       and why*.
2. Switch to **Virtual Hospital · simulated**, *Last 24 h*.
   - **Expected:** a separate analysis with SIMULATED labels and its own lifecycle panel,
     which now shows the acknowledgement from step 5.
   - The snapshot time shown is shared by every figure on the page; *Refresh* takes a new
     one.
- **Say:**
  - "16.7 alerts per stay-day is a burden figure, not accuracy."
  - "We cannot measure accuracy: no validated outcome labels and no model."

## 7. Expected-results checklist

| Check | Expected |
| --- | --- |
| `GET /api/v1/health/ready` | 200, `"status": "ready"`, database ok |
| `GET /api/v1/assistant/status` | `available: false`, `AI_PROVIDER=none` |
| `/analytics?source=MIMIC_IV_DEMO` | 8,615 alerts, 515.1 stay-days |
| Replay MIMIC-DEMO-085-S1 at T+02:00 vs T+02:05 | 16 vs 23 observations; plausibility GOOD vs FAIL |
| Virtual Hospital FHIR feed | 1 not applied (correction), 1 unmapped (SaO2), bed 4 discharged |
| Reset | Virtual Hospital rows removed; MIMIC 86,783 observations unchanged |

## 8. Troubleshooting

| Symptom | Fix |
| --- | --- |
| Header says **API offline** | `docker compose ps`; check that `NEXT_PUBLIC_API_BASE_URL` and `CORS_ORIGINS` match the host ports; restart the frontend after changing them. |
| Virtual Hospital is empty | Run §5: `fhir` must be healthy, then `reset --yes` and `demo`. |
| `demo` publishes nothing new | The one-hour scenario is over: `reset --yes`, then `demo` again. |
| `fhir.cli check` fails | `docker compose --profile virtual-hospital up -d fhir`; wait for *healthy* (about 1 min). |
| Values on Virtual Hospital beds turn stale or FAIL | The simulation stopped; this is expected. Restart `demo` (it resumes). |
| Analytics spinner for about 20 s | First MIMIC analysis after start or after a data change. It is cached afterwards. |
| Analytics error "as_of must lie within the last hour" | The page stayed open over an hour; press *Refresh*. |
| No MIMIC stays in Replay | Run the one-time ingestion (§4); the files must be present locally. |
| Old styles in the Docker frontend | `docker compose up -d --force-recreate --renew-anon-volumes frontend` |
| Small "N" badge in a corner | The Next.js development indicator (the Docker frontend runs `next dev`); harmless. |

## 9. Prototype limitations (state them)

- **No clinical prediction model.** The Task 10 feasibility gate failed: 23 independent
  outcome events where at least 240 are needed. No model is trained and no risk score is
  shown. The seed records' stored risk labels are hand-written and are not displayed.
- **Experimental alert rules.**
  - The thresholds come from ward scores (NEWS2) or treatment targets (MAP 65). They are
    not validated for ICU patients and need clinical review.
  - On MIMIC they produce **16.7 alerts per stay-day**. That is a burden measure, not
    clinical accuracy. Without ground-truth labels, no alert can be called a true or false
    positive.
- **AI text may be wrong.** MedSignal facts are deterministic and cited. Any AI
  explanation is shown separately, validated against the evidence, and labelled as
  possibly inaccurate.
- **Privacy.**
  - MIMIC-derived context is never sent to an external provider. A local provider receives
    it only with an explicit opt-in (`AI_ALLOW_LOCAL_MIMIC`).
  - Prompts carry no identifiers, and logs hold metadata only.
- **The Virtual Hospital is synthetic,** scripted and runs on a local test FHIR server
  (no authentication, no TLS, localhost only).
- **FHIR versions.**
  - Later Observation versions (corrections, entered-in-error) are recorded as
    `NOT_APPLIED` and never rewrite a stored value.
  - Polling only; deletions are not propagated.
- **MIMIC times** are de-identified and shifted. They are shown as elapsed time since
  admission, never as real dates. Stored timestamps carry a UTC *storage label* only.
- **Prototype deployment.**
  - No authentication or authorization; the acting user is a placeholder.
  - Development servers (`next dev`, `uvicorn --reload`).
  - The analytics replay cache and assistant conversations live in one backend process
    (lost on restart).
- **No clinical decisions or autonomous actions.** The assistant is read-only and cannot
  acknowledge or resolve alerts. All decisions belong to qualified professionals.
