# Limitations and data handling

For an overview, see the [README](../README.md).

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

## Data handling

- MIMIC-IV is **never downloaded automatically**. You place the files under
  `data/raw/` yourself, under the PhysioNet terms. See [`data/README.md`](../data/README.md).
- Datasets, derived data, credentials and `.env` files are git-ignored.
- Synthetic or illustrative data must be labelled as such and never presented as real
  patient observations.
