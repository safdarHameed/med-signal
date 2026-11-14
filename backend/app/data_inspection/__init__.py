"""Local, read-only inspection of the MIMIC-IV Clinical Database Demo.

Run with ``python -m app.data_inspection --help``.

Guarantees:
  * Source files are only ever *read* (gzip-compressed CSV, processed in chunks).
  * Nothing is written to PostgreSQL; MedSignal models are not touched.
  * Reports contain aggregate statistics, schemas and item dictionaries only;
    no patient-level rows or identifiers are emitted.
  * Missing files or columns are reported, not fatal.
"""
