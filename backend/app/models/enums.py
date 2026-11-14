"""Domain enumerations shared by ORM models and API schemas.

Values are stable, upper-case strings used in the database and on the wire.
They are categorical labels only; no clinical thresholds are encoded here.
"""

from enum import StrEnum


class ObservationType(StrEnum):
    HEART_RATE = "HEART_RATE"
    RESPIRATORY_RATE = "RESPIRATORY_RATE"
    OXYGEN_SATURATION = "OXYGEN_SATURATION"
    SYSTOLIC_BLOOD_PRESSURE = "SYSTOLIC_BLOOD_PRESSURE"
    DIASTOLIC_BLOOD_PRESSURE = "DIASTOLIC_BLOOD_PRESSURE"
    MEAN_ARTERIAL_PRESSURE = "MEAN_ARTERIAL_PRESSURE"
    TEMPERATURE = "TEMPERATURE"


class QualityStatus(StrEnum):
    """Outcome of one data-quality dimension (freshness, completeness, ...)."""

    PASS = "PASS"
    WARNING = "WARNING"
    FAIL = "FAIL"
    NOT_ASSESSED = "NOT_ASSESSED"


class RiskLevel(StrEnum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    UNKNOWN = "UNKNOWN"


class AlertType(StrEnum):
    URGENT_CLINICAL_REVIEW = "URGENT_CLINICAL_REVIEW"
    # Alert-engine clinical observation rule (software review prompt, not a diagnosis).
    OBSERVATION_REVIEW = "OBSERVATION_REVIEW"
    MEASUREMENT_VERIFICATION = "MEASUREMENT_VERIFICATION"
    OBSERVATION_UPDATE_REQUIRED = "OBSERVATION_UPDATE_REQUIRED"
    INFORMATIONAL = "INFORMATIONAL"


class AlertPriority(StrEnum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class AlertStatus(StrEnum):
    NEW = "NEW"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class AlertEventType(StrEnum):
    CREATED = "CREATED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"
    REOPENED = "REOPENED"
    NOTE_ADDED = "NOTE_ADDED"
    # Alert engine: the rule condition no longer holds (status is not changed by this).
    CONDITION_CLEARED = "CONDITION_CLEARED"


class DataReliability(StrEnum):
    """Dashboard reliability label *derived* from the latest data-quality assessment.

    Not stored; see ``app.services.dashboard.derive_reliability`` for the rule.
    """

    RELIABLE = "RELIABLE"
    STALE = "STALE"
    INCOMPLETE = "INCOMPLETE"
    UNVERIFIED = "UNVERIFIED"
    NOT_ASSESSED = "NOT_ASSESSED"


class SourceDataset(StrEnum):
    """Where a record came from. Never mix or relabel across datasets."""

    SYNTHETIC_DEMO = "SYNTHETIC_DEMO"
    MIMIC_IV_DEMO = "MIMIC_IV_DEMO"
    # Locally generated, simulated hospital published through a local FHIR R4 server.
    VIRTUAL_HOSPITAL = "VIRTUAL_HOSPITAL"
    UNSPECIFIED = "UNSPECIFIED"


class MeasurementMethod(StrEnum):
    """How an observation was measured, where the source states it.

    UNKNOWN means the source does not specify the method (e.g. MIMIC heart-rate item).
    """

    NON_INVASIVE = "NON_INVASIVE"
    ARTERIAL = "ARTERIAL"
    MANUAL = "MANUAL"
    VENTILATOR = "VENTILATOR"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"


class FhirReceiptOutcome(StrEnum):
    """What MedSignal did with one received FHIR resource version (ingestion ledger)."""

    INGESTED = "INGESTED"  # first applicable version, stored in the normalized model
    UPDATED = "UPDATED"  # later version applied (Patient / Encounter only)
    NOT_APPLIED = "NOT_APPLIED"  # later Observation version, recorded but not applied
    UNMAPPED = "UNMAPPED"  # valid resource whose code/unit has no safe mapping
    QUARANTINED = "QUARANTINED"  # failed validation; kept out of the normalized model
    DEFERRED = "DEFERRED"  # depends on a resource not received yet; retried next sync


class FhirSyncStatus(StrEnum):
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class AlertCategory(StrEnum):
    """Alert-engine categories; never mixed or relabelled."""

    CLINICAL_OBSERVATION = "CLINICAL_OBSERVATION"
    DATA_VERIFICATION = "DATA_VERIFICATION"


class EvidenceState(StrEnum):
    """How far the data behind an alert can be relied on (separate from priority)."""

    CLINICAL_CONCERN = "CLINICAL_CONCERN"  # rule met by data without quality problems
    MEASUREMENT_NEEDS_VERIFICATION = "MEASUREMENT_NEEDS_VERIFICATION"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"  # evidence cannot support it
    DATA_PROBLEM = "DATA_PROBLEM"  # data-verification alerts
