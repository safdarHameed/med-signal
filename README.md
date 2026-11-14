# MedSignal

**AI-Powered Clinical Intelligence & Early Warning**

MedSignal is a clinical-intelligence prototype built for a healthcare innovation hackathon.
It explores how to help clinicians review patients earlier when clinical information may be
delayed, incomplete or unreliable. It does this by keeping **clinical signals** and
**measurement uncertainty** separate:

- **Observations** with full timing and provenance. Two sources are kept apart:
  - historical, de-identified **MIMIC-IV Demo** data, shown by **replay** (only what was
    available at each moment);
  - a **simulated Virtual Hospital** feed published through a local FHIR R4 server.
- **A data-quality engine:** freshness, completeness, plausibility, consistency and
  provenance.
- **Experimental, rule-based alerts:** clinical observation and data verification, with
  evidence and priority.
- **A grounded, read-only AI assistant:** cited MedSignal facts; any AI text is labelled
  separately.
- **Descriptive analytics** of data, data quality and alert burden.

**No clinical prediction model exists.** The feasibility analysis found too few outcome
events to train or validate one (see
[docs/CLINICAL_RISK_FEASIBILITY.md](docs/CLINICAL_RISK_FEASIBILITY.md)). The demo walkthrough
is in [docs/HACKATHON_DEMO_GUIDE.md](docs/HACKATHON_DEMO_GUIDE.md).

> ⚠️ **Research and hackathon prototype.** MedSignal is not a clinically validated
> medical device. It does not diagnose patients or recommend treatment.

---

## Technology stack

| Layer          | Technology                                                                 |
| -------------- | -------------------------------------------------------------------------- |
| Frontend       | Next.js 16 (App Router), React 19, TypeScript (strict), Tailwind CSS 4, shadcn/ui, Recharts, Lucide |
| Backend        | Python 3.12, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.x, Alembic |
| Database       | PostgreSQL 16 (psycopg 3 driver)                                           |
| Data handling  | Pandas, NumPy (ingestion, dataset inspection, feasibility analysis); no model is trained |
| AI assistant   | Provider-neutral interface, OpenAI-compatible adapter (external or local, e.g. Ollama); grounded and read-only |
| Infrastructure | Docker, Docker Compose, environment-based configuration                    |

## Repository structure

```
medsignal/
├── frontend/                 Next.js application
│   └── src/
│       ├── app/              Routes, root layout, global styles & design tokens
│       ├── components/
│       │   ├── layout/       App shell (header, footer)
│       │   └── ui/           shadcn/ui primitives
│       ├── features/         Feature modules (overview, patients, alerts, system-status)
│       ├── hooks/            Reusable React hooks
│       ├── lib/              API client, env, brand config, navigation, demo-data, utils
│       ├── services/         Typed API calls per backend resource
│       └── types/            Shared TypeScript types (mirroring backend schemas)
├── backend/                  FastAPI modular monolith
│   ├── app/
│   │   ├── api/              HTTP layer — versioned routers (/api/v1), dependencies
│   │   ├── core/             Config, logging, error handling, middleware
│   │   ├── db/               Declarative base, engine & session management
│   │   ├── models/           SQLAlchemy ORM models
│   │   ├── schemas/          Pydantic request/response schemas
│   │   ├── services/         Application services (business logic)
│   │   ├── integrations/fhir FHIR R4 adapter (client, mapping, idempotent sync)
│   │   ├── virtual_hospital/ Synthetic FHIR scenario, publisher, live views
│   │   ├── replay/           Historical replay (elapsed-time snapshots)
│   │   ├── risk_prediction/  Outcome labels, leakage-safe features, feasibility gate
│   │   ├── alert_engine/     Rule-based clinical & data-verification alerts, episodes, lifecycle
│   │   ├── ai_assistant/     Grounded read-only assistant: context, privacy gate, providers, validation
│   │   ├── analytics/        Descriptive analytics & evaluation per source (no model performance)
│   │   ├── data_quality/     Freshness, completeness, plausibility, consistency, provenance
│   │   ├── ingestion/        MIMIC-IV Demo ingestion with provenance
│   │   ├── risk_engine/      Reserved (empty): only used if a model ever passes the feasibility gate
│   │   └── agents/ alerts/ simulation/   Superseded placeholders (see ARCHITECTURE.md)
│   ├── alembic/              Database migrations
│   └── tests/                Pytest suite
├── data/                     Local datasets (git-ignored; see data/README.md)
├── docs/                     Architecture & project documentation
├── docker-compose.yml        Development stack (PostgreSQL, backend, frontend;
│                             optional HAPI FHIR server via --profile virtual-hospital)
├── .env.example              Configuration template (placeholders only)
└── README.md
```

## Prerequisites

- **Docker** with Docker Compose v2, for the containerised stack or just the database
- **Node.js ≥ 20.9** (tested with 25.x) and npm, for running the frontend locally
- **Python 3.12** (3.13 also supported), for running the backend locally. Python 3.12
  is pinned because the data-science stack (XGBoost, SHAP) has the most reliable
  wheel support there.

## Environment configuration

All configuration comes from environment variables. Copy the template and set a strong
database password:

```bash
cp .env.example .env
# edit .env → POSTGRES_PASSWORD=<strong random value>
#   e.g. openssl rand -hex 24
```

Key variables (full list in [`.env.example`](.env.example)):

| Variable                   | Purpose                                                     |
| -------------------------- | ----------------------------------------------------------- |
| `ENVIRONMENT`              | `development`, `test` or `production`                       |
| `LOG_LEVEL` / `LOG_FORMAT` | Log verbosity; `console` or structured `json` output        |
| `CORS_ORIGINS`             | Comma-separated browser origins allowed to call the API     |
| `POSTGRES_*`               | Database credentials and location (or set `DATABASE_URL`)   |
| `*_HOST_PORT`              | Host ports used by Docker Compose (DB defaults to **5434**) |
| `NEXT_PUBLIC_API_BASE_URL` | API URL used by the browser (public; no secrets)            |

Settings are validated at startup (`backend/app/core/config.py`). The backend refuses to
start without database credentials, and in production it rejects `DEBUG=true` and
wildcard CORS origins.

## Running the project

### Option A — everything in Docker

```bash
cp .env.example .env            # set POSTGRES_PASSWORD
docker compose up --build
```

| Service    | URL                                 |
| ---------- | ----------------------------------- |
| Frontend   | http://localhost:3000               |
| API        | http://localhost:8000/api/v1        |
| Swagger UI | http://localhost:8000/docs          |
| PostgreSQL | localhost:5434                      |

The backend runs `alembic upgrade head` on start and hot-reloads `backend/app`. The
frontend runs `next dev` with source mounted. If 3000 or 8000 is already in use, set
`FRONTEND_HOST_PORT` or `BACKEND_HOST_PORT` in `.env`, and update `CORS_ORIGINS` and
`NEXT_PUBLIC_API_BASE_URL` to match.

### Option B — database in Docker, apps run locally

```bash
# 1. PostgreSQL
docker compose up -d db

# 2. Backend (from backend/). Reads ../.env automatically.
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload            # http://localhost:8000

# 3. Frontend (from frontend/, in a second terminal)
cd frontend
cp .env.example .env.local               # adjust NEXT_PUBLIC_API_BASE_URL if needed
npm install
npm run dev                              # http://localhost:3000
```

For local runs, `.env` should have `POSTGRES_HOST=localhost` and
`POSTGRES_PORT=5434` (the defaults in `.env.example`).

### PostgreSQL via Docker

```bash
docker compose up -d db                  # start
docker compose ps                        # health status
docker compose exec db psql -U medsignal -d medsignal
docker compose stop db                   # stop (data kept)
docker compose down -v                   # ⚠️ remove containers AND the data volume
```

Data is stored in the named volume `medsignal_postgres_data`.

### Synthetic development data

The development database starts empty. A seed command creates a small, **entirely
fictional** dataset, so the dashboard has something to show:
- 7 patients `DEMO-001` to `DEMO-007`, where `DEMO-007` is already discharged;
- ICU stays and several hours of observations for each patient;
- data-quality and risk assessments, including examples of incomplete and stale data, and
  one patient with no assessments. The stored risk labels are hand-written placeholders:
  they are **not displayed** (the UI shows that no clinical prediction model exists) and
  are never model output;
- open alerts, plus closed alerts over the past week with audit history.

All values and labels are hand-written illustrations. They are **not** from MIMIC-IV and
are **not** clinically validated. Seeded records are identifiable by the identifier prefix
`SYN-DEMO-`, the observation source `synthetic-demo`, and the method/model name
`synthetic-demo-seed`.

```bash
# Docker
docker compose exec backend python -m app.devtools.seed           # create if absent (idempotent)
docker compose exec backend python -m app.devtools.seed --reset   # recreate with fresh timestamps
docker compose exec backend python -m app.devtools.seed --clear   # remove seed data (empty state)

# Local (from backend/, venv active)
python -m app.devtools.seed
```

- **Idempotent.** Running it again does nothing if the seed data already exists.
- **Scoped deletion.** `--reset` and `--clear` delete **only** seed-owned records (prefix
  `SYN-DEMO-`). Other data is never touched.
- **No production use.** The command refuses to run when `ENVIRONMENT=production`.
- **Relative timestamps.** Times are relative to the moment of seeding, so data drifts
  towards "stale" over time. Use `--reset` to refresh it.

Inspect the seeded data:

```bash
curl -s http://localhost:8000/api/v1/dashboard/overview | python3 -m json.tool
docker compose exec db psql -U medsignal -d medsignal \
  -c "select display_identifier, patient_identifier from patients order by 1"
```

### Local dataset inspection (MIMIC-IV demo)

If the MIMIC-IV Clinical Database Demo v2.2 has been downloaded to
`data/raw/mimic-iv-demo/2.2/`, a read-only tool profiles it locally. It never modifies
source files, never writes to PostgreSQL, and emits aggregate statistics only:

```bash
cd backend && python -m app.data_inspection    # reports → data/processed/inspection/ (git-ignored)
```

Findings and the proposed model mapping are in
[docs/MIMIC_IV_DEMO_INSPECTION.md](docs/MIMIC_IV_DEMO_INSPECTION.md).

### MIMIC-IV demo ingestion

With the demo at `data/raw/mimic-iv-demo/2.2/`:

```bash
cd backend
python -m app.ingestion.cli inspect              # checksums + verified item dictionary
python -m app.ingestion.cli ingest --dry-run     # full transform, no writes
python -m app.ingestion.cli ingest --execute     # idempotent, all-or-nothing
python -m app.ingestion.cli validate             # database vs. source, field by field
```

Imported records are labelled `MIMIC_IV_DEMO` and use pseudonyms (`MIMIC-DEMO-###`). Raw
identifiers never leave the backend. See [docs/INGESTION_GUIDE.md](docs/INGESTION_GUIDE.md).

### Virtual Hospital (simulated FHIR R4 feed)

A local, **fully synthetic** hospital: a pinned HAPI FHIR server receives fictional
patients and MedSignal polls it. Nothing connects to a real hospital.

```
virtual_hospital publisher ──PUT──▶ HAPI FHIR R4 (own H2 volume, 127.0.0.1:8090)
                                          │  GET _lastUpdated≥cursor (paged)
                                          ▼
                 integrations/fhir: client → mapping (LOINC/UCUM) → idempotent sync
                                          │                     └▶ ledger: fhir_resource_receipts
                                          ▼
         patients · icu_stays · observations (VIRTUAL_HOSPITAL, received_at)
                                          ▼
         replay snapshot builder + data-quality engine → /virtual-hospital (live), /replay
```

```bash
docker compose --profile virtual-hospital up -d fhir      # wait until healthy (~1 min)
cd backend
python -m app.integrations.fhir.cli check
python -m app.virtual_hospital.cli demo --minutes 10      # finite: publish + sync each tick
# open http://localhost:3000/virtual-hospital  (banner: VIRTUAL HOSPITAL · SIMULATED DATA)
python -m app.virtual_hospital.cli reset --yes            # remove the scenario everywhere
```

See [docs/VIRTUAL_HOSPITAL_FHIR_GUIDE.md](docs/VIRTUAL_HOSPITAL_FHIR_GUIDE.md).

### Alert engine (experimental rules)

```bash
cd backend
python -m app.alert_engine.cli rules          # ruleset with threshold sources
python -m app.alert_engine.cli sync-live      # materialize Virtual Hospital alerts now
python -m app.alert_engine.cli replay-stats   # aggregate alert burden on MIMIC replay
```

Alerts are software review prompts, not diagnoses or triage. See
[docs/ALERT_ENGINE_GUIDE.md](docs/ALERT_ENGINE_GUIDE.md).

### AI clinical assistant (grounded, read-only)

Open http://localhost:3000/assistant. With the default `AI_PROVIDER=none`, answers show
the retrieved MedSignal evidence only, and the page says so. To generate answers, set
`AI_PROVIDER=openai_compatible`, `AI_BASE_URL`, `AI_MODEL` and, for external providers,
`AI_API_KEY` in `.env`. A local Ollama server (`AI_PROVIDER_LOCALITY=local`) keeps all
data on the machine.

External providers only ever receive synthetic Virtual Hospital context; MIMIC-derived
data stays local. The assistant does not diagnose, recommend treatment, predict or change
records. See [docs/AI_ASSISTANT_GUIDE.md](docs/AI_ASSISTANT_GUIDE.md).

### Analytics & evaluation (descriptive, per source)

Open http://localhost:3000/analytics and choose a source and window:
- **MIMIC-IV Demo:** a replay horizon since admission.
- **Virtual Hospital:** a window ending now (simulated data).

The page shows:
- data received;
- data-quality engine results over hourly checkpoints;
- experimental alert activity per ICU stay-day;
- a summary in which every statement names its source metric.

Sources are never combined. The first MIMIC analysis takes about 20 s; later requests are
cached. These are descriptive system analytics, not clinical validation; no performance
metric is reported because no model or ground truth exists. See
[docs/ANALYTICS_EVALUATION_GUIDE.md](docs/ANALYTICS_EVALUATION_GUIDE.md).

### Clinical risk feasibility (MIMIC-IV Demo)

```bash
cd backend
python -m app.risk_prediction.cli feasibility   # aggregate cohort/outcome/predictor report + gate
```

The gate currently fails (23 independent events, 240 required), so no model is trained. See
[docs/CLINICAL_RISK_FEASIBILITY.md](docs/CLINICAL_RISK_FEASIBILITY.md).

### Database migrations

```bash
cd backend
alembic revision --autogenerate -m "describe change"   # after adding/changing models
alembic upgrade head
alembic downgrade -1
```

## API documentation

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- OpenAPI schema: http://localhost:8000/api/v1/openapi.json

Current endpoints (all read-only; full contracts in [docs/API_CONTRACTS.md](docs/API_CONTRACTS.md)):

| Method | Path | Description |
| ------ | ---- | ----------- |
| GET | `/api/v1/health` | Liveness: the API process is up |
| GET | `/api/v1/health/ready` | Readiness, including a DB check (503 if down) |
| GET | `/api/v1/patients` | Paginated patients (search, risk level, unit filters) |
| GET | `/api/v1/patients/{id}` | Patient with ICU stays |
| GET | `/api/v1/patients/{id}/stays` | Patient's ICU stays |
| GET | `/api/v1/patients/{id}/observations/latest` | Latest value per observation type (`as_of` aware) |
| GET | `/api/v1/patients/{id}/data-quality/latest` | Latest stored data-quality assessment |
| GET | `/api/v1/patients/{id}/risk/latest` | Latest stored risk assessment |
| GET | `/api/v1/stays/{id}` | ICU stay |
| GET | `/api/v1/stays/{id}/observations` | Paginated observations (type, time range) |
| GET | `/api/v1/alerts` | Paginated alerts (patient, priority, type, status, sort) |
| GET | `/api/v1/alerts/{id}` | Alert with linked assessments and audit history |
| GET | `/api/v1/dashboard/overview` | Overview metrics, patient table, alerts and trends in one response |
| GET | `/api/v1/replay/stays` | Replayable (completed) ICU stays |
| GET | `/api/v1/replay/stays/{id}` | Replay metadata, boundaries and out-of-stay counts |
| GET | `/api/v1/replay/stays/{id}/snapshot?t=` | Everything available at elapsed time `t` |
| GET | `/api/v1/replay/stays/{id}/events` | Timeline events ordered by availability |
| GET | `/api/v1/alerts/rules` | Experimental alert ruleset with threshold sources |
| POST | `/api/v1/alerts/{id}/acknowledge` | Acknowledge a NEW alert (403 in production) |
| POST | `/api/v1/alerts/{id}/resolve` | Resolve (engine alerts only after their condition cleared) |
| GET | `/api/v1/replay/stays/{id}/alerts?t=` | Alerts reconstructed at elapsed time t |
| GET | `/api/v1/risk-model/status` | Clinical prediction model status (none available; no scores) |
| GET | `/api/v1/virtual-hospital/feed` | Simulated FHIR feed status (aggregates only) |
| GET | `/api/v1/virtual-hospital/stays` | Virtual Hospital stays (pseudonyms) |
| GET | `/api/v1/virtual-hospital/stays/{id}/live?since=` | What MedSignal has received for a simulated stay, as of now |

Errors use one envelope:
`{"error": {"code", "message", "details", "request_id"}}`. Every response carries an
`X-Request-ID` header for log correlation.

### Troubleshooting

- **Frontend in Docker shows old styles** after editing `globals.css`: the Turbopack dev
  cache lives in an anonymous volume. Recreate it with
  `docker compose up -d --force-recreate --renew-anon-volumes frontend`.
- **"API offline" in the header**: check that the backend is running and that
  `NEXT_PUBLIC_API_BASE_URL` / `CORS_ORIGINS` match your host ports. The dashboard still
  renders without the API.

## Quality checks

```bash
# Backend (from backend/, venv active)
pytest                                   # DB tests use an isolated <POSTGRES_DB>_test database
MEDSIGNAL_REQUIRE_DB_TESTS=1 pytest      # fail (instead of skip) if PostgreSQL is unreachable
ruff check . && ruff format --check .
mypy app tests

# Frontend (from frontend/)
npm run typecheck
npm run lint
npm run build
```

## Data handling

- MIMIC-IV is **never downloaded automatically**. Authorised team members place the
  files under `data/raw/` themselves. See [`data/README.md`](data/README.md).
- Datasets, derived data, credentials and `.env` files are git-ignored.
- Synthetic or illustrative data must be labelled as such and never presented as real
  patient observations.

## Limitations

MedSignal is a research and hackathon prototype, **not a medical device**:

- **No clinical prediction model.** The Phase 10 feasibility gate failed (23 independent
  outcome events, at least 240 needed). No model is trained and no risk score is shown.
- **Experimental alert rules.**
  - Thresholds come from ward scores or treatment targets. They are not validated for ICU
    patients and need clinical review.
  - On the MIMIC-IV Demo they raise **16.7 alerts per ICU stay-day**. That is a burden
    measure, not accuracy: there is no ground truth to call an alert a true or false
    positive.
- **AI explanations may be inaccurate.** Cited MedSignal facts are deterministic and shown
  separately from any AI text. With no provider configured (the default), only the facts
  are shown.
- **Privacy.** MIMIC-derived context is never sent to an external AI provider; a local
  provider receives it only with an explicit opt-in. No identifiers go into prompts, and
  logs hold metadata only.
- **Synthetic data.** The Virtual Hospital is simulated and the Overview's seed records are
  invented; both are labelled as such.
- **FHIR.**
  - Later Observation versions (corrections) are recorded as `NOT_APPLIED` and not applied.
  - Polling only; deletions are not propagated.
  - The local HAPI server has no authentication or TLS.
- **Time.** MIMIC times are shifted for de-identification and are shown only as elapsed
  time since admission.
- **Prototype deployment.**
  - No authentication or authorization.
  - Development servers.
  - In-process caches and conversations (lost on restart).
- **No clinical decisions.** No diagnosis, treatment advice, prediction or autonomous
  action. The assistant is read-only.

A repeatable walkthrough with expected results is in
[docs/HACKATHON_DEMO_GUIDE.md](docs/HACKATHON_DEMO_GUIDE.md).

## Current implementation status

**Phase 1 — Foundation (complete)**

- [x] Monorepo with separate frontend and backend applications
- [x] FastAPI app factory, `/api/v1` versioning, Swagger/ReDoc
- [x] Validated environment configuration (pydantic-settings)
- [x] Structured logging (console/JSON) with request IDs and access logs
- [x] Centralised error handling with a consistent error envelope
- [x] CORS configuration
- [x] SQLAlchemy 2.x engine/session management, Alembic migrations
- [x] Liveness and readiness health checks
- [x] Next.js app with strict TypeScript, Tailwind, shadcn/ui, Lucide, Recharts
- [x] Typed API client, MedSignal branding config and design tokens, base layout
- [x] Docker Compose stack with health checks and a persistent Postgres volume
- [x] Backend tests (pytest), linting (ruff), type checking (mypy)

**Phase 2 — Dashboard & design system (complete)**

- [x] Collapsible navy sidebar (icon mode on desktop, slide-over sheet on mobile) with brand mark
- [x] Header with breadcrumb, visual-only global search, notifications menu, user menu, API status
- [x] Clinical Overview: key metrics, patient monitoring table (search + risk filter),
      alert activity feed (category filter), alert-activity and risk-distribution charts
- [x] Placeholder routes: `/patients`, `/alerts`, `/analytics`, `/assistant`, `/settings`
      (Settings also shows live API/database status)
- [x] Synthetic demo data clearly labelled in the UI. Moved to the database seed in
      Phase 4.

**Phase 3 — Clinical data model & API contracts (complete)**

- [x] SQLAlchemy models + Alembic migration: patients, ICU stays, observations,
      data-quality & risk assessments, alerts, alert audit events
      (see [docs/DATA_MODEL.md](docs/DATA_MODEL.md))
- [x] Integrity in the database: UUID keys, composite patient/stay FKs, check constraints,
      cascade rules, query-driven indexes, timezone-aware timestamps
- [x] Read-only REST API under `/api/v1` with consistent pagination and errors
      (see [docs/API_CONTRACTS.md](docs/API_CONTRACTS.md))
- [x] Replay-aware "latest" queries (`as_of`) that respect observation availability time
- [x] Service layer separate from routes; tests against an isolated PostgreSQL test database

**Phase 4 — Dashboard API & frontend integration (complete)**

- [x] `GET /api/v1/dashboard/overview`: one consistent snapshot with metrics, patient table,
      risk distribution, open alerts and 7-day alert trends, from PostgreSQL, with no N+1
      queries
- [x] Overview page and notification bell read from the API. The frontend no longer
      contains demo arrays.
- [x] Loading skeletons, a connection error state with Retry, and empty-database states
- [x] Idempotent synthetic seed command (`python -m app.devtools.seed`)

**Phase 5 — MIMIC-IV demo inspection (complete; no ingestion yet)**

- [x] Read-only, chunked, reproducible inspection tool (`python -m app.data_inspection`)
- [x] Verified vital-sign and vasopressor item IDs, coverage, timestamp and leakage analysis,
      data-quality opportunities, and a model-mapping proposal
      ([docs/MIMIC_IV_DEMO_INSPECTION.md](docs/MIMIC_IV_DEMO_INSPECTION.md))

**Phase 6 — MIMIC-IV demo ingestion (complete)**

- [x] Provenance columns, `measurement_method`, original and normalised values, and a new
      `treatment_events` table. The migration preserves and backfills existing data.
- [x] Idempotent, all-or-nothing ingestion with dry-run, reconciliation and field-level
      validation
- [x] Imported: 100 patients, 140 ICU stays, 86,783 vital observations and 1,691
      vasopressor rate segments
- [x] Raw identifiers stay backend-only, and SQL parameter values are hidden from logs

**Phase 7 — Historical replay (complete)**

- [x] Deterministic, read-only replay of completed ICU stays on an elapsed-time timeline
      ([docs/REPLAY_GUIDE.md](docs/REPLAY_GUIDE.md)), with no future leakage
- [x] Latest values per type **and** measurement method, plus infusion rate segments
- [x] `/replay` page: stay picker, play/pause, 1×–10× speed, seek bar, new-data highlights,
      and loading, empty and error states

**Phase 8 — Data quality & reliability (complete)**

- [x] Explainable rule engine: freshness, completeness, plausibility (unit-aware),
      consistency (same-method only) and provenance
      ([docs/DATA_QUALITY_GUIDE.md](docs/DATA_QUALITY_GUIDE.md))
- [x] Embedded in replay snapshots (no future data, deterministic), plus a
      `/replay/stays/{id}/quality` endpoint
- [x] Replay UI: a Data reliability card and flagged-value explanations, kept separate from
      clinical risk
- [x] Aggregate MIMIC evaluation: `python -m app.data_quality.evaluate`

**Phase 9 — Virtual Hospital & FHIR R4 integration (complete)**

- [x] Optional pinned HAPI FHIR R4 server (compose profile `virtual-hospital`): own H2
      volume, localhost-only, healthcheck, never touches MedSignal's database
- [x] Deterministic synthetic scenario (4 fictional beds): deterioration, missing/late
      values, an amendment, an unmapped code, a discharge; every resource tagged `HTEST`
- [x] FHIR adapter: retries, same-server pagination, LOINC/UCUM/method allow-lists,
      quarantine with reasons, idempotent version ledger, restart-safe cursor
- [x] Receipt time (`observations.received_at`) in the availability rule, so feed values
      are never visible before MedSignal received them (MIMIC unaffected)
- [x] `/virtual-hospital` live view (reuses replay + data quality); feed status; replay of
      completed virtual stays; dashboard excludes virtual stays
- [x] Tests with an in-memory FHIR server, plus an opt-in live HAPI test
      (`pytest -m fhir_integration`)

**Phase 10 — Clinical risk prediction feasibility (complete; no model)**

- [x] Versioned candidate outcome: new vasopressor initiation within 6 h (an escalation
      proxy, not a deterioration diagnosis), with course building and explicit
      POSITIVE / NEGATIVE / INELIGIBLE / INDETERMINATE labels
- [x] Leakage-safe feature extraction (replay availability rule, no imputation,
      missingness indicators, no identifiers, deterministic)
- [x] Aggregate feasibility analysis of MIMIC-IV Demo, including pre-ICU and
      peri-procedural context
- [x] Feasibility gate **not passed** (23 independent events, 240 required): no model
      trained, no risk scores; honest "model not available" state in the UI and
      `GET /risk-model/status`

**Phase 11 — Data-quality-aware alert engine (complete; experimental rules)**

- [x] Separate clinical observation and data-verification alerts. Versioned experimental
      ruleset with documented threshold sources (NEWS2, Surviving Sepsis Campaign 2021);
      no prediction model
- [x] Evidence states (concern / verify / insufficient information) without lowering
      priority; supersession by newer compatible methods; transient-episode suppression
- [x] Episodes with deduplication, clearing and recurrence; lifecycle (acknowledge,
      resolve after clearing) with an audit history
- [x] Replay alerts reconstructed on demand (future-independent, deterministic); live
      Virtual Hospital alerts persisted and labelled as simulated; MIMIC and dashboard
      statistics isolated
- [x] `/alerts` page with filters and explanations; alert cards in Replay and Virtual
      Hospital

**Phase 12 — AI clinical assistant (complete; grounded, read-only)**

- [x] `/assistant` chat with General, Virtual Hospital (live) and Replay (stay + time)
      contexts, suggested questions, evidence chips and links, and loading, timeout,
      error and unavailable states
- [x] Bounded, read-only context from existing services with short source references
      (no identifiers); replay answers use only data available at T
- [x] Provider-neutral interface plus an OpenAI-compatible adapter; configurable,
      no fallback provider, honest unavailable state
- [x] Privacy gate: external providers receive synthetic Virtual Hospital context
      only; MIMIC data stays local (local provider only with an explicit opt-in)
- [x] Validation (references, values, output safety), deterministic declines
      (diagnosis, treatment, prediction, record actions, injection), no persistence

**Phase 13 — Analytics & evaluation (complete; descriptive only)**

- [x] `/analytics` workspace: source and window selectors, summary metrics, data
      received, data-quality breakdown, alert category, priority and trend, lifecycle,
      and a traceable evaluation summary; loading, empty and error states
- [x] `/api/v1/analytics/{sources,overview,data-quality,alerts,evaluation}`: one source
      at a time, replay-horizon or live windows, explicit `null` for unavailable metrics
- [x] Reuses the data-quality engine, the alert-engine timeline and persisted live
      alerts. Replay figures use only data available by each stay's cutoff.
- [x] No performance metrics (AUROC, sensitivity, …): listed as not measured with
      reasons; the model status cites the Phase 10 feasibility result

**Phase 14 — Integration audit & demo readiness (complete)**

- [x] One shared analytics snapshot instant (`as_of`) per page; dashboard shows the
      model as unavailable instead of seeded risk labels; simulated alerts excluded from
      the Overview trend; honest Patients/Settings placeholders
- [x] Reproducible demo: [docs/HACKATHON_DEMO_GUIDE.md](docs/HACKATHON_DEMO_GUIDE.md)

**Out of scope for this prototype:** authentication, a patient directory, a clinical
risk model (blocked on data; see Phase 10), alert notification/escalation, production
deployment. See the limitations below.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the system design.
