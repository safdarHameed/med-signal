"""Data-quality-aware, rule-based early-warning and alert engine (Phase 11).

Explainable software review prompts, not clinical diagnoses or triage. No prediction model
is used (none exists; see docs/CLINICAL_RISK_FEASIBILITY.md).

  rules.py        rule types (clinical observation, data verification)
  config.py       versioned EXPERIMENTAL ruleset with documented threshold sources
  clinical.py     clinical observation rule evaluation (+ data-quality-aware evidence)
  verification.py data-verification alerts from data-quality findings
  priority.py     transparent priority assignment
  episodes.py     deduplication, episodes, clearing and recurrence
  timeline.py     deterministic evaluation over availability instants (replay-safe)
  lifecycle.py    persistence of live episodes + acknowledge / resolve
  replay.py       alerts as they would have existed at a replay time
  schemas.py      API schemas
  cli.py          python -m app.alert_engine.cli sync-live|rules
"""
