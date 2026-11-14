"""Descriptive analytics & system evaluation (Phase 13).

Answers: what data MedSignal received, how complete, fresh and plausible it is, what the
experimental alert rules produced and how much activity that is — one source at a time
(MIMIC-IV Demo replay or the simulated Virtual Hospital), never combined. It reuses the
existing engines (data-quality engine, alert-engine timeline, persisted live alerts) and
introduces no new clinical or quality definitions.

  scope.py       sources, windows, per-stay cutoffs (replay horizon / live window)
  study.py       per-stay compact records from the existing engines (cached for replay)
  common.py      in-scope stay frame, buckets, labels, distributions
  overview.py    A. data overview (SQL aggregation)
  quality.py     B. data-quality breakdown
  alerts.py      C. alert analytics (reconstructed replay vs persisted live)
  evaluation.py  D. traceable summary + metrics that cannot be measured
  service.py     endpoint entry points + source inventory

Descriptive only: no prediction, no performance metrics (no ground truth exists). See
docs/ANALYTICS_EVALUATION_GUIDE.md.
"""
