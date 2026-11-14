"""Virtual Hospital: a deterministic, fully synthetic ICU scenario published to the
local HAPI FHIR server. Nothing here represents a real patient, hospital or device.

  scenario.py  pure scenario definition (resources + publish times)
  publisher.py idempotent PUT publishing of the resources that are due
  cli.py       ``python -m app.virtual_hospital.cli demo|publish|reset``
"""
