"""Deterministic historical replay of completed ICU stays.

Source-independent: replay works on MedSignal's normalized model (ICU stays,
observations, treatment events) and the model availability expressions, not on
MIMIC-specific tables. Any source that feeds that model (MIMIC today; a virtual
hospital / FHIR feed later) can be replayed.

Timeline: t = 0 is ICU admission, t = duration is discharge, in elapsed seconds.
Calendar dates are never returned (MIMIC dates are shifted and not real).
See docs/REPLAY_GUIDE.md.
"""
