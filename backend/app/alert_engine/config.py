"""EXPERIMENTAL alert ruleset (version below). Requires clinical review before any use.

The project has no locally validated or clinician-approved alert thresholds. Values are
taken from published references where one exists and are labelled as such; anything
without a reference is marked "experimental, no source". A published reference does not
make a value a validated *alerting* threshold for ICU patients:

* NEWS2 (Royal College of Physicians, National Early Warning Score 2, 2017) parameter
  bands were developed for adult *ward/acute* patients, not ICU patients, and are scored
  in combination; here single parameters are used in isolation.
* MAP 65 mmHg (Surviving Sepsis Campaign guidelines 2021, Evans et al., Crit Care Med
  2021) is an initial *treatment target* for septic shock on vasopressors, not an alarm
  threshold.

All values are in the canonical units of the data-quality engine (bpm, /min, %, mmHg, °C).
"""

from datetime import timedelta

from app.alert_engine.rules import (
    ClinicalRule,
    Comparator,
    ThresholdSource,
    VerificationRule,
)
from app.models.enums import AlertPriority as P
from app.models.enums import MeasurementMethod as M
from app.models.enums import ObservationType as OT

RULESET_VERSION = "experimental-0.1"

NEWS2 = "Royal College of Physicians. National Early Warning Score (NEWS) 2. London: RCP, 2017"
SSC = "Evans L, et al. Surviving Sepsis Campaign: international guidelines 2021. Crit Care Med 2021"
NEWS2_LIMITS = (
    "NEWS2 bands were derived for adult ward patients, not ICU patients.",
    "NEWS2 scores parameters in combination; a single band is used here in isolation.",
    "Many ICU patients meet this condition persistently (alarm-fatigue risk).",
)
# Overdue/missing measurements must persist this long before an alert is raised
# (experimental; avoids an alert for every slightly late hourly charting).
OVERDUE_MIN_DURATION = timedelta(minutes=60)
BP_METHODS = frozenset({M.ARTERIAL, M.NON_INVASIVE, M.UNKNOWN})

CLINICAL_RULES: tuple[ClinicalRule, ...] = (
    ClinicalRule(
        rule_id="CLIN-MAP-LOW-SUSTAINED",
        title="Mean arterial pressure below 65 mmHg (sustained)",
        description="The two most recent MAP values of the same method are below 65 mmHg.",
        observation_type=OT.MEAN_ARTERIAL_PRESSURE,
        unit="mmHg",
        comparator=Comparator.LT,
        threshold=65,
        consecutive=2,
        persistence=timedelta(minutes=15),
        applicable_methods=BP_METHODS,
        priority=P.HIGH,
        explanation="MAP below 65 mmHg on consecutive measurements may warrant clinical "
        "review of perfusion.",
        source=ThresholdSource(
            SSC,
            "65 mmHg is the guideline's initial MAP target for septic shock on vasopressors; "
            "the 2-value / 15-min persistence is experimental (no source).",
        ),
        limitations=(
            "A treatment target, not a validated alarm threshold.",
            "Persistence requirement is experimental.",
            "Patient-specific targets (e.g. chronic hypertension) are not considered.",
        ),
    ),
    ClinicalRule(
        rule_id="CLIN-SBP-LOW",
        title="Systolic blood pressure ≤ 90 mmHg",
        description="The latest systolic pressure is at or below 90 mmHg.",
        observation_type=OT.SYSTOLIC_BLOOD_PRESSURE,
        unit="mmHg",
        comparator=Comparator.LE,
        threshold=90,
        applicable_methods=BP_METHODS,
        priority=P.MEDIUM,
        explanation="Low systolic pressure may warrant review.",
        source=ThresholdSource(NEWS2, "NEWS2 systolic BP band scoring 3 (≤ 90 mmHg)."),
        limitations=NEWS2_LIMITS,
    ),
    ClinicalRule(
        rule_id="CLIN-SPO2-LOW",
        title="SpO2 ≤ 91 %",
        description="The latest pulse-oximetry saturation is at or below 91 %.",
        observation_type=OT.OXYGEN_SATURATION,
        unit="%",
        comparator=Comparator.LE,
        threshold=91,
        priority=P.MEDIUM,
        explanation="Low oxygen saturation may warrant review.",
        source=ThresholdSource(NEWS2, "NEWS2 SpO2 scale 1 band scoring 3 (≤ 91 %)."),
        limitations=(
            *NEWS2_LIMITS,
            "Supplemental oxygen and target ranges (e.g. NEWS2 scale 2) are not modelled.",
        ),
    ),
    ClinicalRule(
        rule_id="CLIN-HR-HIGH",
        title="Heart rate ≥ 131 /min",
        description="The latest heart rate is at or above 131 /min.",
        observation_type=OT.HEART_RATE,
        unit="bpm",
        comparator=Comparator.GE,
        threshold=131,
        priority=P.MEDIUM,
        explanation="A very high heart rate may warrant review.",
        source=ThresholdSource(NEWS2, "NEWS2 pulse band scoring 3 (≥ 131 /min)."),
        limitations=NEWS2_LIMITS,
    ),
    ClinicalRule(
        rule_id="CLIN-HR-LOW",
        title="Heart rate ≤ 40 /min",
        description="The latest heart rate is at or below 40 /min.",
        observation_type=OT.HEART_RATE,
        unit="bpm",
        comparator=Comparator.LE,
        threshold=40,
        priority=P.MEDIUM,
        explanation="A very low heart rate may warrant review.",
        source=ThresholdSource(NEWS2, "NEWS2 pulse band scoring 3 (≤ 40 /min)."),
        limitations=NEWS2_LIMITS,
    ),
    ClinicalRule(
        rule_id="CLIN-RR-HIGH",
        title="Respiratory rate ≥ 25 /min",
        description="The latest respiratory rate is at or above 25 /min.",
        observation_type=OT.RESPIRATORY_RATE,
        unit="/min",
        comparator=Comparator.GE,
        threshold=25,
        priority=P.MEDIUM,
        explanation="A high respiratory rate may warrant review.",
        source=ThresholdSource(NEWS2, "NEWS2 respiration band scoring 3 (≥ 25 /min)."),
        limitations=(*NEWS2_LIMITS, "Ventilator-set rates are not distinguished from spontaneous."),
    ),
    ClinicalRule(
        rule_id="CLIN-RR-LOW",
        title="Respiratory rate ≤ 8 /min",
        description="The latest respiratory rate is at or below 8 /min.",
        observation_type=OT.RESPIRATORY_RATE,
        unit="/min",
        comparator=Comparator.LE,
        threshold=8,
        priority=P.MEDIUM,
        explanation="A very low respiratory rate may warrant review.",
        source=ThresholdSource(NEWS2, "NEWS2 respiration band scoring 3 (≤ 8 /min)."),
        limitations=(*NEWS2_LIMITS, "Ventilator-set rates are not distinguished from spontaneous."),
    ),
    ClinicalRule(
        rule_id="CLIN-TEMP-HIGH",
        title="Temperature ≥ 39.1 °C",
        description="The latest temperature is at or above 39.1 °C.",
        observation_type=OT.TEMPERATURE,
        unit="°C",
        comparator=Comparator.GE,
        threshold=39.1,
        priority=P.LOW,
        explanation="A high temperature may warrant review.",
        source=ThresholdSource(NEWS2, "NEWS2 temperature band scoring 2 (≥ 39.1 °C)."),
        limitations=NEWS2_LIMITS,
    ),
    ClinicalRule(
        rule_id="CLIN-TEMP-LOW",
        title="Temperature ≤ 35.0 °C",
        description="The latest temperature is at or below 35.0 °C.",
        observation_type=OT.TEMPERATURE,
        unit="°C",
        comparator=Comparator.LE,
        threshold=35.0,
        priority=P.LOW,
        explanation="A low temperature may warrant review.",
        source=ThresholdSource(NEWS2, "NEWS2 temperature band scoring 3 (≤ 35.0 °C)."),
        limitations=(*NEWS2_LIMITS, "Targeted temperature management is not modelled."),
    ),
    ClinicalRule(
        rule_id="CLIN-MAP-FALLING",
        title="Mean arterial pressure falling",
        description="The latest MAP is at least 20 mmHg below the highest MAP of the same "
        "method in the previous 2 hours.",
        observation_type=OT.MEAN_ARTERIAL_PRESSURE,
        unit="mmHg",
        trend_drop=20,
        trend_window=timedelta(hours=2),
        applicable_methods=BP_METHODS,
        priority=P.LOW,
        explanation="A marked fall in MAP may warrant review even above 65 mmHg.",
        source=ThresholdSource(
            "Experimental, no source", "20 mmHg / 2 h chosen as a conservative example only."
        ),
        limitations=(
            "No published source; example value only.",
            "Sensitive to single artefactual readings.",
        ),
    ),
)

VERIFICATION_RULES: tuple[VerificationRule, ...] = (
    VerificationRule(
        rule_id="DV-IMPLAUSIBLE",
        title="Implausible measurement",
        description="A value lies outside the plausibility bounds of the data-quality engine.",
        dimension="plausibility",
        explanation="Verify the measurement (e.g. probe position, unit, transcription) "
        "before relying on it.",
        limitations=("Bounds are screening limits, not clinical reference ranges.",),
    ),
    VerificationRule(
        rule_id="DV-STALE",
        title="Measurement overdue",
        description="The latest value of a measurement is older than the profile expects.",
        dimension="freshness",
        min_duration=OVERDUE_MIN_DURATION,
        explanation="The value may no longer reflect the patient's current state.",
        limitations=("Expected intervals come from the ICU charting profile, not orders.",),
    ),
    VerificationRule(
        rule_id="DV-MISSING",
        title="Expected measurement missing",
        description="An expected measurement type was not charted within its window.",
        dimension="completeness",
        min_duration=OVERDUE_MIN_DURATION,
        explanation="Absence of a measurement is not evidence that the patient is stable.",
        limitations=("The expected set is a generic profile, not patient-specific orders.",),
    ),
    VerificationRule(
        rule_id="DV-INCONSISTENT",
        title="Inconsistent measurements",
        description="Related measurements contradict each other (e.g. diastolic ≥ systolic).",
        dimension="consistency",
        explanation="At least one of the related values is likely wrong.",
    ),
    VerificationRule(
        rule_id="DV-METHOD-AMBIGUOUS",
        title="Measurement method not stated",
        description="Blood-pressure values without a method cannot be told apart (arterial "
        "vs cuff).",
        dimension="provenance",
        finding_rule_ids=frozenset({"PROV-BP-METHOD-UNKNOWN"}),
    ),
    VerificationRule(
        rule_id="DV-PROVENANCE",
        title="Incomplete provenance",
        description="Source, unit or timing information is missing or unreliable.",
        dimension="provenance",
        excluded_finding_rule_ids=frozenset({"PROV-BP-METHOD-UNKNOWN"}),
    ),
)

CLINICAL_RULES_BY_ID = {r.rule_id: r for r in CLINICAL_RULES}
MIN_DURATION = {r.rule_id: r.min_duration for r in VERIFICATION_RULES}
VERIFICATION_RULES_BY_ID = {r.rule_id: r for r in VERIFICATION_RULES}

# Engine timing (also experimental).
EVALUATION_GRID = timedelta(minutes=15)  # in addition to every data-availability instant
