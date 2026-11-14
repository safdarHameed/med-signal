"""Terminology mappings for the FHIR adapter: explicit allow-lists only.

A code that is not listed here is never guessed: the resource is recorded in the
ledger as UNMAPPED with its original system/code preserved, and is not stored as a
normalized observation.

LOINC (http://loinc.org) codes used by the FHIR R4 vital-signs profiles:
  8867-4   Heart rate                                  -> HEART_RATE
  9279-1   Respiratory rate                            -> RESPIRATORY_RATE
  59408-5  Oxygen saturation in arterial blood by pulse oximetry (SpO2)
                                                       -> OXYGEN_SATURATION
  8480-6   Systolic blood pressure                     -> SYSTOLIC_BLOOD_PRESSURE
  8462-4   Diastolic blood pressure                    -> DIASTOLIC_BLOOD_PRESSURE
  8478-0   Mean blood pressure                         -> MEAN_ARTERIAL_PRESSURE
  8310-5   Body temperature                            -> TEMPERATURE
  85354-9  Blood pressure panel (values in components 8480-6 / 8462-4 / 8478-0)

Deliberately *not* mapped: 2708-6 (SaO2, an arterial blood-gas value, not SpO2) and
59417-6 / 2710-2 (other oxygen-saturation variants), because MedSignal's
OXYGEN_SATURATION is the pulse-oximetry measurement.

UCUM (http://unitsofmeasure.org) units accepted per type, with the canonical
normalized unit MedSignal uses elsewhere (same canonical units as MIMIC ingestion).
"""

from dataclasses import dataclass
from typing import Final

from app.ingestion.transformers.units import fahrenheit_to_celsius
from app.models.enums import MeasurementMethod, ObservationType

LOINC_SYSTEM: Final = "http://loinc.org"
UCUM_SYSTEM: Final = "http://unitsofmeasure.org"
# Local (MedSignal-defined) code system for the measurement method. No standard code is
# guessed; a missing or foreign method coding maps to UNKNOWN.
METHOD_SYSTEM: Final = "urn:medsignal:virtual-hospital:measurement-method"
# Optional pseudonym identifier carried on synthetic Patient resources.
PSEUDONYM_SYSTEM: Final = "urn:medsignal:virtual-hospital:pseudonym"
# HL7 v3 ActReason HTEST = "test health data": required on every accepted resource.
SYNTHETIC_TAG_SYSTEM: Final = "http://terminology.hl7.org/CodeSystem/v3-ActReason"
SYNTHETIC_TAG_CODE: Final = "HTEST"

BP_PANEL_CODE: Final = "85354-9"

LOINC_TO_TYPE: Final[dict[str, ObservationType]] = {
    "8867-4": ObservationType.HEART_RATE,
    "9279-1": ObservationType.RESPIRATORY_RATE,
    "59408-5": ObservationType.OXYGEN_SATURATION,
    "8480-6": ObservationType.SYSTOLIC_BLOOD_PRESSURE,
    "8462-4": ObservationType.DIASTOLIC_BLOOD_PRESSURE,
    "8478-0": ObservationType.MEAN_ARTERIAL_PRESSURE,
    "8310-5": ObservationType.TEMPERATURE,
}
TYPE_TO_LOINC: Final = {v: k for k, v in LOINC_TO_TYPE.items()}

LOINC_DISPLAY: Final[dict[str, str]] = {
    "8867-4": "Heart rate",
    "9279-1": "Respiratory rate",
    "59408-5": "Oxygen saturation in Arterial blood by Pulse oximetry",
    "8480-6": "Systolic blood pressure",
    "8462-4": "Diastolic blood pressure",
    "8478-0": "Mean blood pressure",
    "8310-5": "Body temperature",
    BP_PANEL_CODE: "Blood pressure panel with all children optional",
}

BP_COMPONENT_CODES: Final = frozenset({"8480-6", "8462-4", "8478-0"})


@dataclass(frozen=True)
class UnitRule:
    canonical_unit: str  # MedSignal canonical (normalized) unit
    rule: str  # normalization_rule recorded on the observation

    def normalize(self, value: float) -> float:
        if self.rule == "fahrenheit_to_celsius":
            return fahrenheit_to_celsius(value)
        return value


_IDENTITY = "identity"
UCUM_UNITS: Final[dict[ObservationType, dict[str, UnitRule]]] = {
    ObservationType.HEART_RATE: {"/min": UnitRule("bpm", "ucum:/min->bpm")},
    ObservationType.RESPIRATORY_RATE: {"/min": UnitRule("/min", _IDENTITY)},
    ObservationType.OXYGEN_SATURATION: {"%": UnitRule("%", _IDENTITY)},
    ObservationType.SYSTOLIC_BLOOD_PRESSURE: {"mm[Hg]": UnitRule("mmHg", "ucum:mm[Hg]->mmHg")},
    ObservationType.DIASTOLIC_BLOOD_PRESSURE: {"mm[Hg]": UnitRule("mmHg", "ucum:mm[Hg]->mmHg")},
    ObservationType.MEAN_ARTERIAL_PRESSURE: {"mm[Hg]": UnitRule("mmHg", "ucum:mm[Hg]->mmHg")},
    ObservationType.TEMPERATURE: {
        "Cel": UnitRule("°C", "ucum:Cel->°C"),
        "[degF]": UnitRule("°C", "fahrenheit_to_celsius"),
    },
}

METHOD_CODES: Final[dict[str, MeasurementMethod]] = {
    m.value: m for m in MeasurementMethod if m is not MeasurementMethod.UNKNOWN
}
