"""Clinical data ingestion (MIMIC-IV Clinical Database Demo v2.2).

Entry point: ``python -m app.ingestion.cli --help``. See docs/INGESTION_GUIDE.md.

Principles: read-only access to source files, chunked processing, idempotent writes
keyed on source-record identity, explicit provenance, original values and units
preserved, no clinical logic (no scoring, labelling or alerting).
"""
