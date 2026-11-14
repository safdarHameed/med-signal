"""Clinical risk prediction: outcome definition, feasibility and leakage-safe pipelines.

Research foundations only (Phase 10). No model is trained or served: the MIMIC-IV Demo
cohort fails the feasibility gate (see docs/CLINICAL_RISK_FEASIBILITY.md).

  definition.py  versioned candidate outcome (new vasopressor initiation within 6 h)
  courses.py     rate segments -> treatment courses (rate changes are not initiations)
  labels.py      POSITIVE / NEGATIVE / INELIGIBLE / INDETERMINATE labels with reasons
  features.py    features from information available at the assessment time only
  feasibility.py cohort/outcome/predictor analysis and the feasibility gate
  status.py      what MedSignal may claim about clinical risk prediction (nothing yet)
  cli.py         python -m app.risk_prediction.cli feasibility

The candidate outcome is an operational escalation proxy, not a diagnosis of
deterioration. Synthetic (Virtual Hospital, synthetic demo) data is never used.
"""
