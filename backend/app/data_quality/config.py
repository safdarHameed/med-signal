"""All data-quality thresholds and monitoring profiles, in one place.

Nothing here is a clinical reference range. Limits are **data-validity screening
bounds**: values outside the FAIL bounds cannot be a correct recording of the stated
quantity/unit; values outside the REVIEW bounds are possible but unusual enough to
deserve verification. Schedules describe *charting* expectations (MIMIC-IV ICU vitals
are charted roughly hourly; temperature about every 4 h), not monitoring requirements.
"""

from dataclasses import dataclass, field

from app.models.enums import ObservationType

OT = ObservationType


@dataclass(frozen=True)
class FreshnessRule:
    expected_interval_min: int  # typical charting interval
    warning_after_min: int  # older than this -> WARNING (stale)
    fail_after_min: int  # older than this -> FAIL (very stale)


@dataclass(frozen=True)
class PlausibilityRule:
    unit: str  # canonical unit the bounds are expressed in
    fail_below: float | None  # value < fail_below -> FAIL (invalid recording)
    fail_above: float | None  # value > fail_above -> FAIL
    review_below: float | None  # value < review_below -> WARNING (verify)
    review_above: float | None  # value > review_above -> WARNING
    rationale: str


@dataclass(frozen=True)
class MonitoringProfile:
    name: str
    description: str
    freshness: dict[ObservationType, FreshnessRule]
    # Types expected in the completeness window; others are "not expected".
    expected_types: tuple[ObservationType, ...]
    completeness_window_min: dict[ObservationType, int]
    # Completeness is not judged until this long after admission (start-up grace).
    completeness_grace_min: int = 60
    # Observations charted within this window before the assessment instant are
    # checked for plausibility/consistency/provenance.
    review_window_min: int = 240
    # Same-method S/D/M values charted within this tolerance form one set.
    bp_set_tolerance_min: int = 5
    # MAP may lie outside [DBP, SBP] by at most this many mmHg before a WARNING.
    map_bounds_tolerance_mmhg: float = 5.0
    # °F and °C temperatures within this many minutes are compared ...
    dual_temperature_window_min: int = 15
    # ... and disagree if they differ by more than this (°C) after conversion.
    dual_temperature_tolerance_c: float = 1.0
    plausibility: dict[ObservationType, PlausibilityRule] = field(default_factory=dict)


HOURLY = FreshnessRule(expected_interval_min=60, warning_after_min=120, fail_after_min=240)
FOUR_HOURLY = FreshnessRule(expected_interval_min=240, warning_after_min=360, fail_after_min=480)

PLAUSIBILITY: dict[ObservationType, PlausibilityRule] = {
    OT.HEART_RATE: PlausibilityRule(
        "bpm",
        0,
        300,
        20,
        250,
        "Negative or >300 bpm cannot be a valid heart-rate recording; 0 or <20 and >250 are "
        "possible (e.g. asystole charted as 0, artefact) and need verification.",
    ),
    OT.RESPIRATORY_RATE: PlausibilityRule(
        "/min",
        0,
        150,
        1,
        80,
        "Negative or >150/min is not a valid recording; 0 (apnoea or not breathing "
        "spontaneously on a ventilator) and >80/min need verification.",
    ),
    OT.OXYGEN_SATURATION: PlausibilityRule(
        "%",
        0,
        100,
        50,
        None,
        "Saturation is a percentage: <0 or >100 % is invalid; <50 % is possible but often "
        "a probe/signal issue and needs verification.",
    ),
    OT.SYSTOLIC_BLOOD_PRESSURE: PlausibilityRule(
        "mmHg",
        0.01,
        400,
        40,
        300,
        "≤0 or >400 mmHg systolic is not a valid recording; <40 or >300 needs verification "
        "(e.g. arterial-line damping, flush, transducer level).",
    ),
    OT.DIASTOLIC_BLOOD_PRESSURE: PlausibilityRule(
        "mmHg",
        0,
        300,
        10,
        200,
        "Negative or >300 mmHg diastolic is invalid; <10 or >200 needs verification.",
    ),
    OT.MEAN_ARTERIAL_PRESSURE: PlausibilityRule(
        "mmHg",
        0.01,
        350,
        20,
        250,
        "≤0 or >350 mmHg mean pressure is not a valid recording (e.g. line flush/zeroing "
        "artefacts); <20 or >250 needs verification.",
    ),
    OT.TEMPERATURE: PlausibilityRule(
        "°C",
        15,
        47,
        25,
        44,
        "Assessed in °C. <15 °C or >47 °C cannot be a valid body temperature (often a unit "
        "entry error, e.g. °F recorded as °C); <25 or >44 °C needs verification.",
    ),
}

# Unit spellings accepted as the canonical unit (no conversion needed).
UNIT_ALIASES: dict[str, frozenset[str]] = {
    "bpm": frozenset({"bpm", "beats/min", "/min"}),
    "/min": frozenset({"insp/min", "breaths/min", "/min", "rpm"}),
    "%": frozenset({"%"}),
    "mmHg": frozenset({"mmHg", "mm Hg", "mm[Hg]"}),  # mm[Hg] = UCUM (FHIR)
    "°C": frozenset({"°C", "C", "degC", "Cel"}),  # Cel = UCUM
}
FAHRENHEIT_UNITS = frozenset({"°F", "F", "degF", "[degF]"})  # [degF] = UCUM

ICU_CHARTED_VITALS = MonitoringProfile(
    name="icu_charted_vitals",
    description="ICU vital signs charted by nursing staff (hourly; temperature ~4-hourly), "
    "calibrated to MIMIC-IV charting patterns. Not a continuous-monitoring profile.",
    freshness={
        OT.HEART_RATE: HOURLY,
        OT.RESPIRATORY_RATE: HOURLY,
        OT.OXYGEN_SATURATION: HOURLY,
        OT.SYSTOLIC_BLOOD_PRESSURE: HOURLY,
        OT.DIASTOLIC_BLOOD_PRESSURE: HOURLY,
        OT.MEAN_ARTERIAL_PRESSURE: HOURLY,
        OT.TEMPERATURE: FOUR_HOURLY,
    },
    expected_types=tuple(OT),
    completeness_window_min={**{t: 120 for t in OT}, OT.TEMPERATURE: 480},
    plausibility=PLAUSIBILITY,
)

PROFILES: dict[str, MonitoringProfile] = {ICU_CHARTED_VITALS.name: ICU_CHARTED_VITALS}
DEFAULT_PROFILE = ICU_CHARTED_VITALS
