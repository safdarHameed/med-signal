# MedSignal Architecture

> MedSignal is a research and hackathon prototype, not a clinically validated medical
> device. It produces decision-support signals for clinicians. It never diagnoses
> patients or recommends treatment.

## 1. Overview

MedSignal is a **modular monolith**: one backend deployable, split internally into
domain modules with clear boundaries, plus a separate frontend application. The two
communicate only over a versioned REST API.

```
┌──────────────────────────┐        HTTPS / JSON         ┌──────────────────────────────────┐
│  Frontend (Next.js)      │  ───────────────────────▶   │  Backend API (FastAPI)           │
│  - App Router UI         │      /api/v1/*              │  ┌────────────────────────────┐  │
│  - Feature modules       │  ◀───────────────────────   │  │ api/  (routers, deps)      │  │
│  - Typed API client      │                             │  ├────────────────────────────┤  │
└──────────────────────────┘                             │  │ services / domain modules  │  │
                                                         │  │ ingestion · simulation ·   │  │
                                                         │  │ data_quality · risk_engine │  │
                                                         │  │ agents · alerts · analytics│  │
                                                         │  ├────────────────────────────┤  │
                                                         │  │ db/ (SQLAlchemy, Alembic)  │  │
                                                         │  └─────────────┬──────────────┘  │
                                                         └────────────────┼─────────────────┘
                                                                          │
                                         ┌────────────────────────────────┼───────────────────┐
                                         ▼                                ▼                   ▼
                                ┌─────────────────┐            ┌───────────────────┐  ┌──────────────┐
                                │  PostgreSQL     │            │ LLM provider      │  │ data/raw     │
                                │  (system state) │            │ (optional)        │  │ MIMIC-IV     │
                                └─────────────────┘            └───────────────────┘  │ (local only) │
                                                                                      └──────────────┘
                                         ▲ polls FHIR R4 (HTTP, localhost only)
                                ┌────────┴────────────────────────┐
                                │ HAPI FHIR server (optional,     │◀── virtual_hospital publisher
                                │ own H2 DB; SIMULATED data only) │    (synthetic scenario)
                                └─────────────────────────────────┘
```

**Why a modular monolith?** A hackathon team needs fast iteration, one deployment and
simple debugging. Strict module boundaries keep the code organised and leave room to
extract a service later if it is ever justified. Microservices, message brokers and
Kubernetes are deliberately left out.

## 2. Frontend responsibilities

The frontend is a Next.js 16 (App Router) application in TypeScript strict mode.

- **Presentation only.** Business rules, risk calculation and AI calls stay on the
  backend. The frontend renders results and collects user actions.
- **Structure**
  - `app/`: routes, root layout, metadata, global styles and design tokens.
  - `components/ui/`: shadcn/ui primitives (Base UI under the hood).
  - `components/layout/`: the application shell.
  - `features/<feature>/`: self-contained feature modules (components plus any
    feature-specific hooks). The first one is `system-status`.
  - `services/`: one module per backend resource, built on the shared API client.
  - `lib/api-client.ts`: a typed `fetch` wrapper with timeouts, abort support and
    parsing of the backend error envelope into `ApiError`.
  - `lib/env.ts`: validates the public environment (`NEXT_PUBLIC_API_BASE_URL`).
  - `lib/site.ts`: the single source of brand identity (name, tagline, disclaimer).
- **Branding.** Navy, white and teal design tokens are CSS variables in
  `app/globals.css` (`--brand-navy`, `--brand-teal`, and the shadcn semantic tokens).
  The final logo and design system will replace these tokens without touching
  components.
- **Application shell.** `AppSidebar` (shadcn sidebar: icons only when collapsed on
  desktop, a slide-over sheet on mobile) and `AppHeader` live in the root layout. Routes
  are listed once in `lib/navigation.ts`, which drives the sidebar, the breadcrumbs and
  the page titles.
- **Design system.** Semantic status tokens (`--status-critical|warning|ok|neutral` plus
  `-soft` and `-foreground` variants) and a `--surface` canvas sit alongside the brand
  tokens. Risk, reliability and alert-category styling is defined once in
  `features/*/status-meta.ts` and `features/alerts/alert-category.ts`. Every status pairs
  its colour with an icon and a text label.
- **Data flow.** The frontend holds no clinical records. The Overview fetches
  `GET /dashboard/overview` through `services/dashboard.ts`, which validates the response
  structure; endpoint paths are defined once in `lib/api-routes.ts`. Components receive
  API data as props and show explicit loading, error-with-retry and empty states. On a
  failed refresh, the last successful snapshot stays visible with a warning; the UI never
  falls back to invented values. Demonstration data lives in the database, created by
  `python -m app.devtools.seed`.
- **Charts.** Recharts via shadcn's `ChartContainer`. Colours come from CSS tokens.
  Entry animations are disabled for a calm, clinical feel.
- **Resilience.** API status (header indicator, Settings card) is fetched client-side,
  so an unavailable API changes only those indicators and never blocks the page.

## 3. Backend responsibilities

The backend is a FastAPI application built by an app factory (`app/main.py:create_app`).

| Layer / module   | Responsibility                                                                 |
| ---------------- | ------------------------------------------------------------------------------ |
| `api/`           | HTTP only: routing, request validation, dependency injection, status codes. Versioned under `/api/v1`. No business logic. |
| `schemas/`       | Pydantic models for every request and response; the API contract.             |
| `services/`      | Application services that coordinate domain modules and own transactions.      |
| `models/`        | SQLAlchemy 2.x ORM models (typed `Mapped[...]` style).                         |
| `db/`            | Declarative base with a constraint naming convention, plus lazy engine and session management. |
| `core/`          | Cross-cutting concerns: settings, logging, errors, middleware.                 |

### Cross-cutting foundations

- **Configuration** (`core/config.py`): `pydantic-settings` reads from environment
  variables and `.env`, and validation runs at startup. The DB URL is built from its
  parts with credentials URL-encoded, or supplied whole as `DATABASE_URL`. Secrets use
  `SecretStr` and never appear in `repr`.
- **Logging** (`core/logging.py`): stdlib logging with `console` or `json` formatters.
  Context passed via `extra=` becomes structured fields. Uvicorn's own access log is
  replaced by a request middleware that logs method, path, status, duration and
  request ID.
- **Request correlation** (`core/middleware.py`): accepts or generates an
  `X-Request-ID`, stores it on the request, and returns it in the response and in error
  bodies.
- **Error handling** (`core/errors.py`): domain code raises `AppError` subclasses
  (`NotFoundError`, `ConflictError`, `ServiceUnavailableError`, ...). Global handlers
  turn these, HTTP errors, validation errors and unexpected exceptions into a single
  envelope. Internal details of unexpected errors are logged but never returned.
- **Database sessions** (`db/session.py`): a synchronous SQLAlchemy 2.x engine with
  `pool_pre_ping`, created lazily so imports and tests need no live database. The
  `get_db` dependency yields one session per request and rolls back on error. Services
  commit explicitly. Sync access was chosen because pandas and scikit-learn workloads
  are synchronous; FastAPI runs sync endpoints in a threadpool. Moving to the async
  engine later only requires changing the `db/` layer.
- **Migrations**: Alembic reads the URL from application settings (never from
  `alembic.ini`) and targets `Base.metadata`. New models must be imported in
  `app/models/__init__.py` so autogenerate can see them.
- **Health**: `/api/v1/health` is liveness. `/api/v1/health/ready` is readiness,
  including a DB round-trip, and returns 503 when a dependency is down. Docker Compose
  uses liveness for the backend healthcheck.

### Clinical data layer (implemented in Phase 3)

The persistent domain model (`models/`), read-only services (`services/patients.py`,
`observations.py`, `assessments.py`, `alerts.py`) and `/api/v1` routes are documented in
[DATA_MODEL.md](DATA_MODEL.md) and [API_CONTRACTS.md](API_CONTRACTS.md). Services are
plain functions that take a `Session`, so they can be tested directly. There is no
repository abstraction. Tests run against a dedicated `<db>_test` PostgreSQL database
built from the real Alembic migrations, with one rolled-back transaction per test.

### MIMIC-IV demo ingestion (implemented in Phase 6)

`app/ingestion/` is a modular, read-only-on-source pipeline. Its parts, in data-flow
order:
- `readers/`: chunked gzip CSV reads, tagged with row numbers, plus checksums;
- `mappings/`: the verified v2.2 item map;
- `transformers/`: units, timestamps, cohort, observations and treatments;
- `validators/`: dictionary verification, reconciliation and database validation;
- `services/`: the idempotent `ON CONFLICT` loader and the pipeline;
- `reports/`: JSON and Markdown output.

The CLI (`python -m app.ingestion.cli inspect | ingest --dry-run | ingest --execute |
validate`) runs a single all-or-nothing transaction per execute, writes aggregate-only
reports, and never deletes data. See [INGESTION_GUIDE.md](INGESTION_GUIDE.md).

The read-only dataset profiler from Phase 5 lives in `app/data_inspection/`.

### Historical replay (implemented in Phase 7)

`app/replay/` replays completed ICU stays on an admission-relative timeline (elapsed
seconds):
- `timeline.py`: stay validation, the replay boundary and elapsed conversion;
- `queries.py`: stay-bounded, indexed queries using the model availability expressions;
- `service.py`: stays, metadata, snapshot and events;
- `schemas.py`: response models.

It is read-only, deterministic and source-independent: it uses only the normalised model,
so a future FHIR or virtual-hospital feed is replayable unchanged. The frontend `/replay`
page fetches one snapshot per playback step and never preloads a stay. See
[REPLAY_GUIDE.md](REPLAY_GUIDE.md).

### Data quality & reliability (implemented in Phase 8)

`app/data_quality/` is an explainable, rule-based engine:
- `config.py`: profiles and thresholds;
- one module per dimension: freshness, completeness, plausibility, consistency and
  provenance;
- `engine.py`: a pure orchestration function;
- `loader.py`: two bounded, availability-filtered queries;
- `evaluate.py`: aggregate MIMIC evaluation.

It assesses only data available at the requested instant, so results are deterministic
and free of future data. Results are embedded in replay snapshots and kept strictly
separate from clinical risk: shield icons in the UI, never the risk indicators. See
[DATA_QUALITY_GUIDE.md](DATA_QUALITY_GUIDE.md).

### Virtual Hospital & FHIR R4 integration (implemented in Phase 9)

A local, fully synthetic integration that exercises a real interoperability path:

- **`app/integrations/fhir/`**, the source-specific adapter:
  - `client.py`: standard-library HTTP, retries and backoff, same-server pagination,
    injectable transport;
  - `timestamps.py`: strict parsing, timezone required;
  - `codes.py`: LOINC, UCUM and method allow-lists;
  - `mapping.py`: pure resource-to-record mapping with typed outcomes;
  - `sync.py`: idempotent polling into the normalized model, with a version ledger and a
    restart-safe cursor;
  - `status.py`: aggregate feed status;
  - `cli.py`.
- **`app/virtual_hospital/`**:
  - a deterministic scenario of four fictional beds, including a deteriorating patient and
    missing, late, amended and unmapped data;
  - a publisher that writes with fixed-id PUTs and recovers its schedule from the server;
  - a finite demo CLI;
  - live views that reuse the replay snapshot builder.

The FHIR server (HAPI, pinned) is an optional compose profile with its own storage. It
never touches MedSignal's PostgreSQL. MedSignal records its own receipt time
(`observations.received_at`), so a value is never available before MedSignal could have
received it. Everything downstream (replay, data quality) is unchanged and
source-independent. See [VIRTUAL_HOSPITAL_FHIR_GUIDE.md](VIRTUAL_HOSPITAL_FHIR_GUIDE.md).

### Clinical risk prediction: feasibility only (Phase 10)

`app/risk_prediction/` holds the research foundations for a future prediction model:
- `definition.py`: versioned candidate outcome (new vasopressor initiation within 6 h, an
  escalation proxy);
- `courses.py`: rate segments become courses;
- `labels.py`: POSITIVE, NEGATIVE, INELIGIBLE or INDETERMINATE with reasons;
- `features.py`: leakage-safe features using the replay availability rule, with no
  imputation;
- `feasibility.py` and `context.py`: aggregate cohort analysis and the gate;
- `status.py`.

The MIMIC-IV Demo fails the feasibility gate (23 independent events, 240 required), so
**no model is trained and no risk score is produced**. `GET /risk-model/status` reports
this and the UI shows an honest "not available" state. Clinical risk and data reliability
stay separate. See [CLINICAL_RISK_FEASIBILITY.md](CLINICAL_RISK_FEASIBILITY.md).

### Alert engine (Phase 11)

`app/alert_engine/` is an explainable, rule-based engine:
- **Rules and config:** `rules.py` defines rule types; `config.py` holds the versioned
  *experimental* ruleset with documented threshold sources.
- **Evaluation:**
  - `clinical.py` evaluates clinical observation rules, with an evidence state derived
    from data quality;
  - `verification.py` raises data-verification alerts from data-quality findings;
  - `priority.py` assigns priorities;
  - `episodes.py` handles deduplication, clearing, recurrence and transient suppression;
  - `timeline.py` evaluates deterministically over availability instants.
- **Integration:** `replay.py` reconstructs alerts at T; `lifecycle.py` persists live
  Virtual Hospital alerts and handles acknowledge and resolve.

**Design rules:**
- Replay alerts are computed on demand, so lifecycle state never leaks backwards.
- Only the live Virtual Hospital feed is persisted, into the existing `alerts` and
  `alert_events` tables.
- Data quality is a separate input that never changes priority.
- No model is used.

See [ALERT_ENGINE_GUIDE.md](ALERT_ENGINE_GUIDE.md).

### AI clinical assistant (Phase 12)

`app/ai_assistant/` is a grounded, read-only explanation layer over existing services:
- **Pipeline:** question screening (`safety.py`) → intents (`intents.py`) → bounded
  context from `replay.service.build_snapshot`, the alert-engine timeline,
  `services.alerts` and the risk-model status (`context.py`) → privacy gate (`privacy.py`)
  → one provider call (`providers/`) → validation of references, values and output
  safety (`validation.py`) → attribution to MedSignal links (`attribution.py`).
- **Provider-neutral:** `providers/base.py` defines the interface;
  `openai_compatible.py` is the only adapter. Configured via `AI_*` variables; no
  fallback provider.
- **Privacy:** external providers receive synthetic Virtual Hospital context only.
  MIMIC-derived context reaches a provider only if it is verified local (loopback) and
  explicitly opted in. Otherwise the answer is the retrieved evidence only.
- **No persistence:** conversations are in-memory, bounded and expiring. Logs carry
  metadata only.
- **No tools, no writes:** model output is parsed and validated, never executed.

See [AI_ASSISTANT_GUIDE.md](AI_ASSISTANT_GUIDE.md).

### Analytics & evaluation (Phase 13)

`app/analytics/` gives descriptive system analytics, one source at a time (MIMIC-IV Demo
replay or the simulated Virtual Hospital; never combined):
- **Reuse, no new definitions:** per-stay records come from
  `alert_engine.timeline.build_timeline`. An optional `on_assessment` observer exposes the
  data-quality assessment it already computes at each instant, kept at hourly
  checkpoints. Live alerts and lifecycle come from the persisted `alerts` and
  `alert_events`. Counts, distributions and delay percentiles are SQL aggregations.
- **Replay-time correctness:** every figure is limited to data available by each stay's
  cutoff (end of the replay horizon or discharge), using the replay availability rule.
- **Bounded:** observations are streamed per stay. Replay results are cached in-process
  per data version. There is a stay cap and a bucket cap.
- **Boundaries:** no performance metrics (no model, no ground truth). Unavailable metrics
  are listed with reasons.

See [ANALYTICS_EVALUATION_GUIDE.md](ANALYTICS_EVALUATION_GUIDE.md).

### Domain module status

| Module          | Status |
| --------------- | ---------------------- |
| `ingestion/`    | **Implemented (Phase 6)** for MIMIC-IV demo v2.2: patients, stays, vital observations and vasopressor segments, with full provenance. Never downloads data. |
| `simulation/`   | Superseded by `app/replay/` (Phase 7) for historical replay. Reserved for future scenario simulation. |
| `data_quality/` | **Implemented (Phase 8).** Freshness, completeness, plausibility, consistency and provenance assessment at a point in time. |
| `risk_engine/`  | Reserved for serving a model **only after** it passes the Phase 10 feasibility gate and patient-level validation (`app/risk_prediction/`). Transparent baselines and penalised logistic regression come first; no complex models or explainability before a defensible model exists. |
| `agents/`       | Superseded by `app/ai_assistant/` (Phase 12): grounded, read-only explanations of observations, data quality and alerts. |
| `alerts/`       | Superseded by `app/alert_engine/` (Phase 11): rule-based clinical observation and data-verification alerts with episodes and lifecycle. No risk model input. |
| `analytics/`    | **Implemented (Phase 13).** Descriptive analytics per source: data received, data-quality results, experimental alert activity and a traceable evaluation summary. No model performance (none exists). |

**Dependency rule:** route handlers → services → domain modules → `db/`. Domain modules
never import from `api/`. Modules talk to each other through plain Python interfaces
and Pydantic types, so each can be unit-tested on its own.

## 4. Database responsibilities

PostgreSQL stores MedSignal's **operational state**:

- normalised, de-identified observations ingested for replay,
- replay session state,
- data-quality assessments and risk assessments, versioned by algorithm or model,
- alerts and their lifecycle events.

AI assistant conversations are deliberately **not** stored in the database (in-memory,
expiring sessions; see AI_ASSISTANT_GUIDE.md).

Raw MIMIC-IV files stay on local disk under `data/raw/` (git-ignored) and are imported
selectively. Schema changes always go through Alembic migrations. In development, the
database runs in Docker Compose with a persistent named volume.

## 5. AI integration (implemented in Phase 12)

- **Provider-independent interface** (`app/ai_assistant/providers/`): role/content
  messages in, text out. One adapter for OpenAI-compatible APIs, which covers both
  external providers and local servers such as Ollama. The provider is chosen by
  configuration; no provider types leak outside the adapter.
- **Controlled context instead of tool calling.** The model gets a bounded,
  pre-assembled context built by MedSignal's own read services. It has no tools and never
  queries the database. This keeps every answer reproducible from a known context and
  removes model-initiated data access entirely.
- **Structured outputs** (a JSON object) are validated. Invalid output is never shown;
  unsupported claims are labelled; unsafe text is withheld.
- **Safety boundaries:** explanations only, with no diagnosis, treatment advice,
  prediction or record changes. Every alert traces to the deterministic rule engine.
- **Data governance:** external providers receive synthetic Virtual Hospital context
  only; MIMIC-derived data stays local, in line with its data use agreement. No
  identifiers or demographics are sent.
- **Observability:** metadata-only logs (status, intents, dataset, latency). Prompts and
  replies are not logged or stored, to avoid retaining clinical context.

## 6. Implemented data workflow

```
 MIMIC-IV Demo files (data/raw, local only)        Virtual Hospital publisher (SIMULATED)
        │ ingestion (provenance, units)                    │ PUT ─▶ HAPI FHIR R4 (local)
        ▼                                                  ▼ poll ─ idempotent FHIR sync
 PostgreSQL: patients · icu_stays · observations (charted / recorded / received times)
        │
        ├─▶ replay (elapsed time; only what was available at T) ─┐
        │                                                        ▼
        ├─▶ data_quality engine (5 dimensions) ──▶ alert_engine (experimental rules,
        │                                           episodes; persisted for the live feed only)
        ├─▶ ai_assistant (cited MedSignal facts + optional, validated AI text; read-only)
        └─▶ analytics (descriptive, one source at a time)
                              │
                              ▼
                REST API (/api/v1) ──▶ Next.js frontend
```

There is **no risk engine in this flow.** The Phase 10 feasibility gate failed, so no
risk score is computed (`risk_engine/` is reserved and empty). Data quality and alerts
are separate signals: a data-verification alert says nothing about the patient's
condition.

## 7. Deployment (development)

`docker-compose.yml` runs three services, plus an optional fourth:

- `db`: PostgreSQL 16 with a healthcheck (`pg_isready`) and a named volume.
- `backend`: runs migrations on start and hot-reloads. It starts only after `db` is
  healthy and has its own HTTP healthcheck.
- `frontend`: `next dev` with source mounted. It starts after `backend` is healthy.
- `fhir`: optional (`--profile virtual-hospital`). The pinned HAPI FHIR R4 server runs on
  its own H2 volume, is bound to `127.0.0.1:8090` and has a `/metadata` healthcheck. A
  one-shot `fhir-volume-init` makes the volume writable for its non-root user.

Credentials come only from `.env`. Host ports are configurable. The backend Dockerfile
and the frontend `runner` stage (Next.js `standalone` output) are the starting point for
production images.
