"""What MedSignal may claim about clinical risk prediction (currently: nothing).

The values below record the outcome of the Phase 10 feasibility analysis
(``python -m app.risk_prediction.cli feasibility``; docs/CLINICAL_RISK_FEASIBILITY.md).
They are not computed per request and contain no patient-level information. No model
exists, so no risk score is ever produced or displayed.
"""

from typing import Literal

from pydantic import Field

from app.risk_prediction.definition import DEFAULT_DEFINITION
from app.risk_prediction.feasibility import (
    MIN_CANDIDATE_PARAMETERS,
    MIN_EVENTS_PER_PARAMETER,
    MIN_VALIDATION_EVENTS,
)
from app.schemas.common import ApiModel

FEASIBILITY_DATASET = "MIMIC_IV_DEMO"
FEASIBILITY_INDEPENDENT_EVENTS = 23  # patients with a qualifying first initiation (v0.1)
FEASIBILITY_RUN_DATE = "2026-11-14"


class FeasibilitySummary(ApiModel):
    dataset: str
    run_date: str
    independent_events: int = Field(description="Patients with a qualifying event.")
    required_events: int
    gate_passed: bool


class RiskModelStatus(ApiModel):
    available: bool
    status: Literal["NOT_AVAILABLE"]
    message: str
    explanation: str
    candidate_outcome: str
    outcome_definition_id: str
    feasibility: FeasibilitySummary
    documentation: str


def get_status() -> RiskModelStatus:
    required = MIN_EVENTS_PER_PARAMETER * MIN_CANDIDATE_PARAMETERS + MIN_VALIDATION_EVENTS
    return RiskModelStatus(
        available=False,
        status="NOT_AVAILABLE",
        message="Clinical prediction model not available — insufficient validated training data.",
        explanation=(
            "MedSignal does not provide a clinical risk score. A candidate outcome (new "
            "vasopressor initiation within 6 hours) was evaluated on the MIMIC-IV Demo, which "
            f"contains only {FEASIBILITY_INDEPENDENT_EVENTS} independent events; at least "
            f"{required} are needed to develop and validate even a minimal model. Data "
            "reliability indicators describe measurements, not the patient's risk."
        ),
        candidate_outcome="New vasopressor initiation within 6 hours (operational escalation "
        "proxy, not a diagnosis of deterioration)",
        outcome_definition_id=DEFAULT_DEFINITION.id,
        feasibility=FeasibilitySummary(
            dataset=FEASIBILITY_DATASET,
            run_date=FEASIBILITY_RUN_DATE,
            independent_events=FEASIBILITY_INDEPENDENT_EVENTS,
            required_events=required,
            gate_passed=required <= FEASIBILITY_INDEPENDENT_EVENTS,
        ),
        documentation="docs/CLINICAL_RISK_FEASIBILITY.md",
    )
