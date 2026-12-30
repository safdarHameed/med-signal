# MedSignal

[![CI](https://github.com/safdarHameed/med-signal/actions/workflows/ci.yml/badge.svg)](https://github.com/safdarHameed/med-signal/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Clinical early warning that tells "this patient may need review" apart from "this data
needs checking".**

Clinical data arrives late, incomplete or wrong, and a dashboard that hides this can
mislead. MedSignal is a full-stack prototype, built for a healthcare innovation hackathon,
that keeps **clinical signals** and **measurement uncertainty** separate from ingestion to
UI.

> ⚠️ **Research prototype, not a medical device.** It does not diagnose patients or
> recommend treatment. The screenshots show simulated data only.

![A simulated patient in the Virtual Hospital](docs/images/virtual-hospital.png)

## Highlights

- **No peeking at the future.** Historical ICU stays are replayed using the time each value
  became *available*, not when it was measured.
- **Explainable data quality.** Rules for freshness, completeness, plausibility,
  consistency and provenance explain every flag.
- **Two kinds of alert.** Clinical observation and data verification alerts are separate,
  with evidence, deduplication and an audit history.
- **Live FHIR R4 feed.** A simulated hospital publishes to a HAPI FHIR server. MedSignal
  syncs it idempotently and quarantines what it cannot map safely.
- **Grounded AI assistant.** Read-only, with cited facts and validated output. It works
  without a language model, and MIMIC-derived data is never sent to an external provider.

### Why there is no prediction model

The plan included a risk prediction model. A feasibility check on the MIMIC-IV Demo found
**23 independent outcome events, where at least 240 were needed**. So no model was trained,
and the UI says so instead of showing a score. See the
[feasibility analysis](docs/CLINICAL_RISK_FEASIBILITY.md).

## Screenshots

| Overview | Alerts |
| --- | --- |
| ![Overview dashboard](docs/images/overview.png) | ![Alerts with evidence](docs/images/alerts.png) |
| **Replay** | **AI assistant** |
| ![Replay of a completed stay](docs/images/replay.png) | ![Assistant answer with cited facts](docs/images/assistant.png) |

## Architecture

```mermaid
flowchart LR
    MIMIC[MIMIC-IV Demo files] -->|ingestion| DB[(PostgreSQL)]
    VH[Simulated hospital] --> FHIR[HAPI FHIR R4] -->|idempotent sync| DB
    DB --> R[Replay and live snapshots]
    R --> DQ[Data-quality engine] --> AL[Alert engine]
    R & DQ & AL --> API[FastAPI REST API]
    API --> UI[Next.js frontend]
    API <-.->|optional| LLM[LLM provider]
```

## Tech stack

- **Frontend:** Next.js 16, React 19, TypeScript, Tailwind CSS 4, shadcn/ui, Recharts
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, pandas
- **Data:** PostgreSQL 16, HAPI FHIR R4
- **Tooling:** Docker Compose, GitHub Actions, pytest, ruff, mypy

## Quick start

You need Docker with Compose v2.

```bash
git clone https://github.com/safdarHameed/med-signal.git && cd med-signal
cp .env.example .env                 # then set POSTGRES_PASSWORD
docker compose up -d --build
docker compose exec backend python -m app.devtools.seed     # fictional demo patients
```

Open http://localhost:3000, or http://localhost:8000/docs for the API.

To add the live simulated hospital:

```bash
docker compose --profile virtual-hospital up -d fhir        # about 1 min to become healthy
docker compose exec backend python -m app.virtual_hospital.cli demo --minutes 10
```

## Testing

More than 320 backend tests run against real PostgreSQL, including checks that replay never
leaks future data. CI also runs linting, strict type checks, frontend tests and a production
build. See the [commands](docs/DEVELOPMENT.md#quality-checks).

## Documentation

- **Start here:** [Architecture](docs/ARCHITECTURE.md) · [Development](docs/DEVELOPMENT.md) · [Demo walkthrough](docs/HACKATHON_DEMO_GUIDE.md)
- **Engines:** [Replay](docs/REPLAY_GUIDE.md) · [Data quality](docs/DATA_QUALITY_GUIDE.md) · [Alerts](docs/ALERT_ENGINE_GUIDE.md) · [AI assistant](docs/AI_ASSISTANT_GUIDE.md) · [Analytics](docs/ANALYTICS_EVALUATION_GUIDE.md)
- **Data and API:** [API](docs/API_CONTRACTS.md) · [Data model](docs/DATA_MODEL.md) · [FHIR feed](docs/VIRTUAL_HOSPITAL_FHIR_GUIDE.md) · [MIMIC ingestion](docs/INGESTION_GUIDE.md)

## Limitations

- Not clinically validated. Alert rules are experimental and use published thresholds that
  still need clinical review.
- No authentication, and not set up for production.
- MIMIC-IV data is not included.

See the [full list](docs/LIMITATIONS.md).

## License

[MIT](LICENSE)
