"""Verified item mappings for MIMIC-IV Clinical Database Demo **v2.2 only**.

Source of truth: docs/MIMIC_IV_DEMO_INSPECTION.md (§4, §7). Every mapping is
re-verified against icu/d_items at run time (label, unit, target table); any mismatch
aborts ingestion instead of guessing.

Deliberately NOT ingested (documented exclusions): alarm limits (220046/220047/
223769/223770), ventilator set/measured rates (224688/224689/224690), blood-gas SaO2
(220227), secondary arterial-line items (225309/225310/225312), manual cuff BP
(224167/227243/224643/227242), blood temperature (226329), IABP mean (224322).
"""

from dataclasses import dataclass
from typing import TypedDict

from app.models.enums import MeasurementMethod, ObservationType


@dataclass(frozen=True)
class VitalItem:
    itemid: int
    observation_type: ObservationType
    method: MeasurementMethod
    expected_label: str
    expected_unit: str  # unit in d_items and in chartevents.valueuom


@dataclass(frozen=True)
class MedicationItem:
    itemid: int
    medication_name: str
    expected_label: str
    expected_rate_units: frozenset[str]


OT, MM = ObservationType, MeasurementMethod

VITAL_ITEMS: dict[int, VitalItem] = {
    v.itemid: v
    for v in (
        # Method UNKNOWN: the source does not state how HR/RR/temperature were measured.
        VitalItem(220045, OT.HEART_RATE, MM.UNKNOWN, "Heart Rate", "bpm"),
        VitalItem(220210, OT.RESPIRATORY_RATE, MM.UNKNOWN, "Respiratory Rate", "insp/min"),
        # Pulse oximetry is not one of the method categories, hence OTHER.
        VitalItem(220277, OT.OXYGEN_SATURATION, MM.OTHER, "O2 saturation pulseoxymetry", "%"),
        VitalItem(
            220179,
            OT.SYSTOLIC_BLOOD_PRESSURE,
            MM.NON_INVASIVE,
            "Non Invasive Blood Pressure systolic",
            "mmHg",
        ),
        VitalItem(
            220180,
            OT.DIASTOLIC_BLOOD_PRESSURE,
            MM.NON_INVASIVE,
            "Non Invasive Blood Pressure diastolic",
            "mmHg",
        ),
        VitalItem(
            220181,
            OT.MEAN_ARTERIAL_PRESSURE,
            MM.NON_INVASIVE,
            "Non Invasive Blood Pressure mean",
            "mmHg",
        ),
        VitalItem(
            220050,
            OT.SYSTOLIC_BLOOD_PRESSURE,
            MM.ARTERIAL,
            "Arterial Blood Pressure systolic",
            "mmHg",
        ),
        VitalItem(
            220051,
            OT.DIASTOLIC_BLOOD_PRESSURE,
            MM.ARTERIAL,
            "Arterial Blood Pressure diastolic",
            "mmHg",
        ),
        VitalItem(
            220052, OT.MEAN_ARTERIAL_PRESSURE, MM.ARTERIAL, "Arterial Blood Pressure mean", "mmHg"
        ),
        VitalItem(223761, OT.TEMPERATURE, MM.UNKNOWN, "Temperature Fahrenheit", "°F"),
        VitalItem(223762, OT.TEMPERATURE, MM.UNKNOWN, "Temperature Celsius", "°C"),
    )
}

VASOPRESSOR_ITEMS: dict[int, MedicationItem] = {
    m.itemid: m
    for m in (
        MedicationItem(221906, "Norepinephrine", "Norepinephrine", frozenset({"mcg/kg/min"})),
        MedicationItem(221749, "Phenylephrine", "Phenylephrine", frozenset({"mcg/kg/min"})),
        MedicationItem(222315, "Vasopressin", "Vasopressin", frozenset({"units/hour"})),
        MedicationItem(221289, "Epinephrine", "Epinephrine", frozenset({"mcg/kg/min"})),
        MedicationItem(221662, "Dopamine", "Dopamine", frozenset({"mcg/kg/min"})),
    )
}


# Counts measured by the inspection (docs/MIMIC_IV_DEMO_INSPECTION.md), used only for
# reconciliation. Differences are investigated and reported, never forced to match.
class _Expected(TypedDict):
    patients: int
    icu_stays: int
    chartevents_rows: int
    vital_rows_by_item: dict[int, int]
    vasopressor_rows_by_item: dict[int, int]


INSPECTION_EXPECTED: _Expected = {
    "patients": 100,
    "icu_stays": 140,
    "chartevents_rows": 668_862,
    "vital_rows_by_item": {
        220045: 13_913,
        220210: 13_913,
        220277: 13_540,
        220179: 8_347,
        220180: 8_349,
        220181: 8_342,
        220050: 5_525,
        220051: 5_524,
        220052: 5_560,
        223761: 3_379,
        223762: 391,
    },
    "vasopressor_rows_by_item": {221906: 947, 221749: 625, 222315: 55, 221289: 36, 221662: 28},
}
