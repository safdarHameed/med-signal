"""Data-verification alerts from data-quality findings (pure).

Only WARNING and FAIL findings raise alerts; INFO findings are context. Findings of the
same verification rule and scope (observation type + method) are merged into one match.
Priority: FAIL finding -> rule.priority_on_fail (MEDIUM), WARNING -> priority_on_warning
(LOW). Data-verification alerts are never HIGH and never describe the patient's condition.
"""

from datetime import datetime

from app.alert_engine.clinical import Match, finding_evidence
from app.alert_engine.config import RULESET_VERSION
from app.alert_engine.rules import VerificationRule
from app.data_quality.schemas import DataQualityAssessment, QualityFinding
from app.data_quality.types import Severity
from app.models.enums import EvidenceState


def evaluate_verification(
    rules: tuple[VerificationRule, ...], quality: DataQualityAssessment, at: datetime
) -> list[Match]:
    grouped: dict[tuple[str, str, str], tuple[VerificationRule, list[QualityFinding]]] = {}
    for dim in quality.dimensions:
        for f in dim.findings:
            if f.severity == Severity.INFO:
                continue
            rule = next((r for r in rules if r.matches(dim.dimension, f.rule_id)), None)
            if rule is None:
                continue
            key = (
                rule.rule_id,
                f.observation_type.value if f.observation_type else "*",
                f.measurement_method.value if f.measurement_method else "*",
            )
            grouped.setdefault(key, (rule, []))[1].append(f)
    matches = []
    for key in sorted(grouped):
        rule, findings = grouped[key]
        failed = any(f.severity == Severity.FAIL for f in findings)
        first = findings[0]
        scope = (
            first.observation_type.value.replace("_", " ").lower() if first.observation_type else ""
        )
        title = f"{rule.title}: {scope}" if scope else rule.title
        matches.append(
            Match(
                rule_id=rule.rule_id,
                category=rule.category,
                scope_type=first.observation_type,
                scope_method=first.measurement_method,
                priority=rule.priority_on_fail if failed else rule.priority_on_warning,
                evidence_state=EvidenceState.DATA_PROBLEM,
                title=title,
                summary=" ".join(sorted({f.message for f in findings})),
                evidence={
                    "evaluated_at": at,
                    "quality_findings": [finding_evidence(f) for f in findings],
                    "observation_ids": sorted(
                        {str(i) for f in findings for i in f.observation_ids}
                    ),
                    "evidence_notes": [rule.explanation] if rule.explanation else [],
                },
                rule_version=RULESET_VERSION,
            )
        )
    return matches
