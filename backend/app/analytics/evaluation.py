"""D. System evaluation summary: short statements, each traceable to a computed metric
(``basis`` names the response fields) or to a documented limitation.

No statement claims clinical effectiveness, accuracy, sensitivity, specificity or any
effect on patients. Performance metrics that cannot be measured are listed with reasons.
"""

from app.analytics.schemas import (
    AlertAnalytics,
    DataOverview,
    EvaluationSummary,
    QualityAnalytics,
    Statement,
    Unavailable,
)
from app.data_quality.types import QualityLevel
from app.models.enums import AlertCategory, EvidenceState
from app.risk_prediction.status import get_status

NO_GROUND_TRUTH = (
    "MedSignal has no validated ground-truth labels of clinical deterioration linked to its "
    "alerts or data, and no trained prediction model."
)
NOT_MEASURED = [
    Unavailable(metric="AUROC / AUPRC", reason=f"No prediction model exists. {NO_GROUND_TRUTH}"),
    Unavailable(
        metric="Sensitivity / specificity",
        reason=f"Would require knowing which patients truly deteriorated. {NO_GROUND_TRUTH}",
    ),
    Unavailable(
        metric="Precision, recall or F1 for clinical deterioration",
        reason=f"Alerts are rule matches, not labelled events. {NO_GROUND_TRUTH}",
    ),
    Unavailable(
        metric="Calibration or predictive accuracy",
        reason="MedSignal produces no risk scores or probabilities to calibrate (Task 10 "
        "feasibility gate not passed).",
    ),
    Unavailable(
        metric="False-positive or false-negative alert rates",
        reason="No reference standard says which alerts were warranted or which events "
        "were missed.",
    ),
    Unavailable(
        metric="Clinical outcome improvement",
        reason="MedSignal has never been used in care; no outcome data or study exists.",
    ),
    Unavailable(
        metric="Whether alerts correctly identify deteriorating patients",
        reason="Not evaluable with the available data; alerts only show that an experimental "
        "rule condition was met.",
    ),
]


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def build_evaluation(
    overview: DataOverview, quality: QualityAnalytics, alerts: AlertAnalytics
) -> EvaluationSummary:
    scope = overview.scope
    s: list[Statement] = []

    if overview.observations:
        s.append(
            Statement(
                id="data-volume",
                kind="OBSERVATION",
                text=f"{scope.source_label}: {overview.observations:,} observations from "
                f"{overview.stays} stays ({overview.patients} patients) over "
                f"{scope.exposure_stay_days:,.1f} ICU stay-days in this scope.",
                basis=[
                    "overview.observations",
                    "overview.stays",
                    "overview.patients",
                    "scope.exposure_stay_days",
                ],
            )
        )
    else:
        s.append(
            Statement(
                id="data-volume",
                kind="OBSERVATION",
                text=f"{scope.source_label}: no observations are available in this scope, "
                "so no data-quality or alert behaviour can be described.",
                basis=["overview.observations"],
            )
        )

    if quality.checkpoints:
        by = {c.status: c for c in quality.overall}
        flagged = by[QualityLevel.WARNING].count + by[QualityLevel.FAIL].count
        s.append(
            Statement(
                id="quality-status",
                kind="OBSERVATION",
                text=f"Data-quality checks reported WARNING or FAIL in at least one dimension "
                f"at {_pct(flagged / quality.checkpoints)} of {quality.checkpoints:,} assessed "
                f"stay-hours; {_pct(by[QualityLevel.GOOD].share)} were GOOD.",
                basis=["quality.overall", "quality.checkpoints"],
            )
        )
        if quality.top_flagged:
            top = quality.top_flagged[0]
            s.append(
                Statement(
                    id="quality-top-finding",
                    kind="OBSERVATION",
                    text=f'The most frequent finding was "{top.label}" for '
                    f"{top.observation_type.value.replace('_', ' ').lower()} "
                    f"({top.checkpoints:,} stay-hours). Findings mark data for review; "
                    "they do not establish that a measurement was wrong.",
                    basis=["quality.top_flagged"],
                )
            )
    else:
        s.append(
            Statement(
                id="quality-status",
                kind="OBSERVATION",
                text="No hourly data-quality checkpoint falls inside this scope.",
                basis=["quality.checkpoints"],
            )
        )
    sc = quality.screening
    if sc.screened:
        s.append(
            Statement(
                id="quality-screening",
                kind="OBSERVATION",
                text=f"Plausibility screening flagged {sc.flagged:,} of {sc.screened:,} "
                f"observations ({_pct(sc.flagged / sc.screened)}) for verification.",
                basis=["quality.screening"],
            )
        )

    cat = {i.key: i.count for i in alerts.by_category.items}
    if alerts.total:
        rate = "" if alerts.per_stay_day is None else f" ({alerts.per_stay_day} per stay-day)"
        s.append(
            Statement(
                id="alert-volume",
                kind="OBSERVATION",
                text=f"Experimental rules raised {alerts.total:,} alerts{rate}: "
                f"{cat.get(AlertCategory.CLINICAL_OBSERVATION.value, 0):,} clinical-observation "
                f"and {cat.get(AlertCategory.DATA_VERIFICATION.value, 0):,} data-verification "
                "alerts.",
                basis=["alerts.total", "alerts.per_stay_day", "alerts.by_category"],
            )
        )
        top_rule = alerts.by_rule[0]
        s.append(
            Statement(
                id="alert-top-rule",
                kind="OBSERVATION",
                text=f"The most frequent rule was {top_rule.rule_id} ({top_rule.title}) with "
                f"{top_rule.count:,} alerts ({_pct(top_rule.count / alerts.total)} of all).",
                basis=["alerts.by_rule"],
            )
        )
        ev = {i.key: i.count for i in alerts.by_evidence_state.items}
        weak = ev.get(EvidenceState.MEASUREMENT_NEEDS_VERIFICATION.value, 0) + ev.get(
            EvidenceState.INSUFFICIENT_INFORMATION.value, 0
        )
        clinical = cat.get(AlertCategory.CLINICAL_OBSERVATION.value, 0)
        if clinical:
            s.append(
                Statement(
                    id="alert-evidence",
                    kind="OBSERVATION",
                    text=f"{weak:,} alerts rested on evidence that needs verification or is "
                    "insufficient, as labelled by the data-quality-aware engine.",
                    basis=["alerts.by_evidence_state"],
                )
            )
        if alerts.recurrences:
            s.append(
                Statement(
                    id="alert-recurrence",
                    kind="OBSERVATION",
                    text=f"{alerts.recurrences:,} alerts repeated an earlier alert of the same "
                    f"rule and scope, in {alerts.stays_with_recurrence} stays.",
                    basis=["alerts.recurrences", "alerts.stays_with_recurrence"],
                )
            )
        if not scope.simulated:
            s.append(
                Statement(
                    id="alert-burden",
                    kind="LIMITATION",
                    text="Task 11 measured 16.7 raised alerts per patient-day over complete "
                    "MIMIC-IV Demo stays and documented this as a high alert burden: the "
                    "experimental thresholds need clinical review before any use.",
                    basis=["alerts.per_stay_day", "docs/ALERT_ENGINE_GUIDE.md#9"],
                )
            )
    elif overview.observations:
        s.append(
            Statement(
                id="alert-volume",
                kind="OBSERVATION",
                text="No alert was raised in this scope.",
                basis=["alerts.total"],
            )
        )

    lc = alerts.lifecycle
    if lc.available:
        s.append(
            Statement(
                id="alert-lifecycle",
                kind="OBSERVATION",
                text=f"{lc.acknowledged or 0} alerts were acknowledged and {lc.resolved or 0} "
                "resolved by demo users; these are simulation actions, not clinical response "
                "times.",
                basis=["alerts.lifecycle"],
            )
        )
    else:
        s.append(
            Statement(
                id="alert-lifecycle",
                kind="LIMITATION",
                text="Replayed alerts have no acknowledgement or resolution history, so "
                "response-time metrics are not computed for this source.",
                basis=["alerts.lifecycle"],
            )
        )

    status = get_status()
    s.append(
        Statement(
            id="no-model",
            kind="LIMITATION",
            text=f"No clinical prediction model is available: the Task 10 feasibility analysis "
            f"found {status.feasibility.independent_events} independent outcome events in the "
            f"MIMIC-IV Demo where at least {status.feasibility.required_events} are needed.",
            basis=["risk_model.feasibility", "docs/CLINICAL_RISK_FEASIBILITY.md"],
        )
    )
    s.append(
        Statement(
            id="no-performance",
            kind="LIMITATION",
            text="Alert accuracy cannot be measured: without ground-truth deterioration labels, "
            "sensitivity, specificity, precision and false-alarm rates are not computed.",
            basis=["not_measured"],
        )
    )
    if scope.simulated:
        s.append(
            Statement(
                id="simulated",
                kind="LIMITATION",
                text="SIMULATED data: these figures describe the simulator and MedSignal's "
                "pipeline, not real patients or hospital behaviour.",
                basis=["scope.simulated"],
            )
        )
    else:
        s.append(
            Statement(
                id="dataset-size",
                kind="LIMITATION",
                text=f"The MIMIC-IV Demo is a small subset ({overview.patients} patients in "
                "this scope) from a single centre; patterns may not generalise.",
                basis=["overview.patients"],
            )
        )
    return EvaluationSummary(
        scope=scope, statements=s, not_measured=list(NOT_MEASURED), risk_model=status
    )
