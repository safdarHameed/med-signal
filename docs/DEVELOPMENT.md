# Development guide

Setup, configuration, data loading and quality checks in detail. For an overview, see the
[README](../README.md).

## Repository structure

```
medsignal/
├── frontend/                 Next.js application
│   └── src/
│       ├── app/              Routes, root layout, global styles & design tokens
│       ├── components/
│       │   ├── layout/       App shell (header, sidebar)
│       │   └── ui/           shadcn/ui primitives
│       ├── features/         Feature modules (overview, replay, alerts, assistant, …)
│       ├── hooks/            Reusable React hooks
│       ├── lib/              API client, env, brand config, navigation, utils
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
│   │   └── ingestion/        MIMIC-IV Demo ingestion with provenance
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
  is the version used in Docker and CI.

## Environment configuration

All configuration comes from environment variables. Copy the template and set a strong
database password:

```bash
cp .env.example .env
# edit .env → POSTGRES_PASSWORD=<strong random value>
#   e.g. openssl rand -hex 24
```

Key variables (full list in [`.env.example`](../.env.example)):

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
[docs/MIMIC_IV_DEMO_INSPECTION.md](MIMIC_IV_DEMO_INSPECTION.md).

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
identifiers never leave the backend. See [docs/INGESTION_GUIDE.md](INGESTION_GUIDE.md).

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

See [docs/VIRTUAL_HOSPITAL_FHIR_GUIDE.md](VIRTUAL_HOSPITAL_FHIR_GUIDE.md).

### Alert engine (experimental rules)

```bash
cd backend
python -m app.alert_engine.cli rules          # ruleset with threshold sources
python -m app.alert_engine.cli sync-live      # materialize Virtual Hospital alerts now
python -m app.alert_engine.cli replay-stats   # aggregate alert burden on MIMIC replay
```

Alerts are software review prompts, not diagnoses or triage. See
[docs/ALERT_ENGINE_GUIDE.md](ALERT_ENGINE_GUIDE.md).

### AI clinical assistant (grounded, read-only)

Open http://localhost:3000/assistant. With the default `AI_PROVIDER=none`, answers show
the retrieved MedSignal evidence only, and the page says so. To generate answers, set
`AI_PROVIDER=openai_compatible`, `AI_BASE_URL`, `AI_MODEL` and, for external providers,
`AI_API_KEY` in `.env`. A local Ollama server (`AI_PROVIDER_LOCALITY=local`) keeps all
data on the machine.

External providers only ever receive synthetic Virtual Hospital context; MIMIC-derived
data stays local. The assistant does not diagnose, recommend treatment, predict or change
records. See [docs/AI_ASSISTANT_GUIDE.md](AI_ASSISTANT_GUIDE.md).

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
[docs/ANALYTICS_EVALUATION_GUIDE.md](ANALYTICS_EVALUATION_GUIDE.md).

### Clinical risk feasibility (MIMIC-IV Demo)

```bash
cd backend
python -m app.risk_prediction.cli feasibility   # aggregate cohort/outcome/predictor report + gate
```

The gate currently fails (23 independent events, 240 required), so no model is trained. See
[docs/CLINICAL_RISK_FEASIBILITY.md](CLINICAL_RISK_FEASIBILITY.md).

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

Main endpoints. All are `GET` except acknowledging or resolving an alert and the
assistant's ask and end-session calls (full contracts in [docs/API_CONTRACTS.md](API_CONTRACTS.md)):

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
npm test
npm run build
```
