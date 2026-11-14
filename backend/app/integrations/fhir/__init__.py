"""HL7 FHIR R4 adapter for the local, synthetic Virtual Hospital.

Layers (each independently testable):
  client.py     HTTP transport, retries, same-server pagination
  timestamps.py strict FHIR instant/dateTime parsing (timezone required)
  codes.py      LOINC / UCUM / method mappings (explicit allow-lists, never guessed)
  mapping.py    pure resource -> normalized-record mapping with typed outcomes
  sync.py       idempotent, restart-safe polling orchestration and ledger
  cli.py        ``python -m app.integrations.fhir.cli sync|poll|status``

Only resources tagged as synthetic test data are accepted (see mapping.SYNTHETIC_TAG).
"""
