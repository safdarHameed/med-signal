"""Provenance and measurement context.

Findings are aggregated per rule (one finding listing the affected observations) to keep
results readable. INFO findings add context and never change the status.
"""

from collections.abc import Callable
from datetime import datetime

from app.data_quality.findings import finding, result
from app.data_quality.schemas import DimensionResult, QualityFinding
from app.data_quality.types import ObsView, Severity
from app.models.enums import MeasurementMethod, ObservationType, SourceDataset

DIMENSION = "provenance"
BP_TYPES = {
    ObservationType.SYSTOLIC_BLOOD_PRESSURE,
    ObservationType.DIASTOLIC_BLOOD_PRESSURE,
    ObservationType.MEAN_ARTERIAL_PRESSURE,
}
MAX_IDS = 25

Check = tuple[str, Severity, str, Callable[[ObsView], bool]]


def checks(admission: datetime) -> list[Check]:
    return [
        (
            "PROV-UNSPECIFIED-SOURCE",
            Severity.WARNING,
            "{n} value(s) have no recorded source dataset.",
            lambda o: o.source_dataset == SourceDataset.UNSPECIFIED,
        ),
        (
            "PROV-MISSING-SOURCE-REFERENCE",
            Severity.WARNING,
            "{n} imported value(s) lack the source table or item reference.",
            lambda o: (
                o.source_dataset == SourceDataset.MIMIC_IV_DEMO
                and (not o.source_table or not o.source_item_identifier)
            ),
        ),
        (
            "PROV-BP-METHOD-UNKNOWN",
            Severity.WARNING,
            "{n} blood-pressure value(s) have no measurement method, so arterial and cuff "
            "values cannot be told apart.",
            lambda o: (
                o.observation_type in BP_TYPES and o.measurement_method == MeasurementMethod.UNKNOWN
            ),
        ),
        (
            "PROV-AVAILABILITY-INFERRED",
            Severity.WARNING,
            "{n} value(s) had no recording time in the source; availability was inferred "
            "from the charted time.",
            lambda o: o.recorded_at_is_fallback,
        ),
        (
            "PROV-RECORDED-BEFORE-CHARTED",
            Severity.INFO,
            "{n} value(s) were stored before their charted time; they are treated as "
            "available from the charted time.",
            lambda o: o.recorded_at is not None and o.recorded_at < o.charted_at,
        ),
        (
            "PROV-CHARTED-BEFORE-ADMISSION",
            Severity.INFO,
            "{n} value(s) were charted before ICU admission.",
            lambda o: o.charted_at < admission,
        ),
        (
            "PROV-NOT-NORMALIZED",
            Severity.INFO,
            "{n} value(s) have no normalized value; the original unit is used as recorded.",
            lambda o: o.normalized_value is None,
        ),
    ]


def assess_provenance(window: list[ObsView], admission: datetime) -> DimensionResult:
    findings: list[QualityFinding] = []
    for rule_id, severity, template, predicate in checks(admission):
        hits = [o for o in window if predicate(o)]
        if hits:
            findings.append(
                finding(
                    rule_id,
                    DIMENSION,
                    severity,
                    template.format(n=len(hits)),
                    obs=hits[:MAX_IDS],
                    count=len(hits),
                )
            )
    if any(o.source_dataset == SourceDataset.SYNTHETIC_DEMO for o in window):
        findings.append(
            finding(
                "PROV-SYNTHETIC-DATA",
                DIMENSION,
                Severity.INFO,
                "Includes synthetic demonstration records (not real patient data).",
            )
        )
    return result(
        DIMENSION,
        findings,
        len(window),
        empty_summary="No recent measurements to check.",
        good_summary=f"Source, unit and timing information is complete for {len(window)} "
        "recent value(s).",
        issue_summary="Some values have missing or ambiguous source information.",
    )
