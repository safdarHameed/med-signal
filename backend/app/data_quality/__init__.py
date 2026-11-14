"""Explainable, rule-based data-quality and measurement-reliability engine.

Principle: **clinical risk and data reliability are separate dimensions.** A
questionable measurement is a data-quality finding, never a statement about the
patient's condition.

Structure:
  config.py        monitoring profiles and every threshold (single source of truth)
  types.py         input view of an observation + statuses
  freshness.py / completeness.py / plausibility.py / consistency.py / provenance.py
                   one module per dimension, small pure functions
  engine.py        orchestration: assess(observations, at, ...) -> DataQualityAssessment
  loader.py        bounded, availability-filtered DB loading for a replay instant
  schemas.py       API response models
  evaluate.py      aggregate evaluation over the local MIMIC-IV demo (no row output)

The engine is a pure function of the observations *available at the assessment
instant*; it is deterministic and never sees future data. Experimental research
prototype: not clinically validated. See docs/DATA_QUALITY_GUIDE.md.
"""
