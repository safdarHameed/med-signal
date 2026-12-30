# Implementation history

What was built in each phase. For an overview, see the [README](../README.md).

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
      (see [docs/DATA_MODEL.md](DATA_MODEL.md))
- [x] Integrity in the database: UUID keys, composite patient/stay FKs, check constraints,
      cascade rules, query-driven indexes, timezone-aware timestamps
- [x] Read-only REST API under `/api/v1` with consistent pagination and errors
      (see [docs/API_CONTRACTS.md](API_CONTRACTS.md))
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
      ([docs/MIMIC_IV_DEMO_INSPECTION.md](MIMIC_IV_DEMO_INSPECTION.md))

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
      ([docs/REPLAY_GUIDE.md](REPLAY_GUIDE.md)), with no future leakage
- [x] Latest values per type **and** measurement method, plus infusion rate segments
- [x] `/replay` page: stay picker, play/pause, 1×–10× speed, seek bar, new-data highlights,
      and loading, empty and error states

**Phase 8 — Data quality & reliability (complete)**

- [x] Explainable rule engine: freshness, completeness, plausibility (unit-aware),
      consistency (same-method only) and provenance
      ([docs/DATA_QUALITY_GUIDE.md](DATA_QUALITY_GUIDE.md))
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
- [x] Reproducible demo: [docs/HACKATHON_DEMO_GUIDE.md](HACKATHON_DEMO_GUIDE.md)

**Out of scope for this prototype:** authentication, a patient directory, a clinical
risk model (blocked on data; see Phase 10), alert notification/escalation, production
deployment. See the
[limitations](LIMITATIONS.md).

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the system design.
