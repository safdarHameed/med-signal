"""Pure mapping from FHIR R4 resources (parsed JSON) to normalized records.

No I/O, no database: every function either returns a mapped record or raises
``Rejected`` carrying the ledger outcome, a machine-readable reason and non-identifying
details (codes, units, statuses; never names, values of free-text fields or the
resource body).

Timestamp semantics (see docs/VIRTUAL_HOSPITAL_FHIR_GUIDE.md):
  effective[DateTime|Instant] -> charted_at   (clinically relevant time)
  meta.lastUpdated            -> recorded_at  (when this version became retrievable
                                               from the source system)
  issued                      -> kept as context only (when the result was released;
                                               a version cannot be read before it is
                                               stored, so it never sets availability)
  page receipt time           -> received_at  (when MedSignal actually received it)
Availability = max(charted_at, recorded_at, received_at).
"""

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.integrations.fhir import codes
from app.integrations.fhir.timestamps import TimestampError, parse_fhir_datetime
from app.models.enums import FhirReceiptOutcome, MeasurementMethod, ObservationType

ACCEPTED_OBSERVATION_STATUSES = frozenset({"final", "amended", "corrected"})
KNOWN_OBSERVATION_STATUSES = ACCEPTED_OBSERVATION_STATUSES | {
    "registered",
    "preliminary",
    "cancelled",
    "entered-in-error",
    "unknown",
}
ACCEPTED_ENCOUNTER_STATUSES = frozenset(
    {"planned", "arrived", "in-progress", "onleave", "finished"}
)
REJECTED_ENCOUNTER_STATUSES = frozenset({"cancelled", "entered-in-error", "unknown", "triaged"})
_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")
_PSEUDONYM = re.compile(r"^VH-[A-Z0-9-]{1,20}$")
_UNIT_NAME = re.compile(r"^[A-Za-z0-9 ()\-/.,]{1,64}$")
DEFAULT_UNIT_NAME = "Virtual ICU"


class Rejected(Exception):
    def __init__(
        self,
        outcome: FhirReceiptOutcome,
        reason: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(reason)
        self.outcome = outcome
        self.reason = reason
        self.details = details or {}


def _quarantine(reason: str, **details: Any) -> Rejected:
    return Rejected(FhirReceiptOutcome.QUARANTINED, reason, details)


@dataclass(frozen=True)
class ResourceMeta:
    resource_type: str
    resource_id: str
    version_id: str
    last_updated: datetime | None


@dataclass(frozen=True)
class PatientRecord:
    resource_id: str
    pseudonym: str | None
    ignored_fields: tuple[str, ...]


@dataclass(frozen=True)
class EncounterRecord:
    resource_id: str
    patient_resource_id: str
    status: str
    admission_time: datetime
    discharge_time: datetime | None
    unit_name: str


@dataclass(frozen=True)
class ObservationValue:
    observation_type: ObservationType
    loinc: str
    value: float
    ucum: str
    unit_text: str
    rule: codes.UnitRule
    is_component: bool

    @property
    def normalized_value(self) -> float:
        return self.rule.normalize(self.value)


@dataclass(frozen=True)
class ObservationRecord:
    resource_id: str
    patient_resource_id: str
    encounter_resource_id: str
    status: str
    charted_at: datetime
    recorded_at: datetime
    issued: datetime | None
    method: MeasurementMethod
    values: tuple[ObservationValue, ...]
    context: dict[str, Any] = field(default_factory=dict)


# --- shared --------------------------------------------------------------------------


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def read_meta(resource: dict[str, Any]) -> ResourceMeta:
    rtype, rid = resource.get("resourceType"), resource.get("id")
    meta = _obj(resource.get("meta"))
    vid = meta.get("versionId")
    if not isinstance(rtype, str) or not isinstance(rid, str) or not _ID.match(rid):
        raise _quarantine("invalid_resource_identity")
    if not isinstance(vid, str) or not _ID.match(vid):
        raise _quarantine("missing_version_id", resource_type=rtype)
    last_updated: datetime | None
    try:
        last_updated = parse_fhir_datetime(meta.get("lastUpdated"))
    except TimestampError:
        last_updated = None
    return ResourceMeta(rtype, rid, vid, last_updated)


def is_synthetic(resource: dict[str, Any]) -> bool:
    meta = resource.get("meta")
    tags = meta.get("tag") if isinstance(meta, dict) else None
    return any(
        isinstance(t, dict)
        and t.get("system") == codes.SYNTHETIC_TAG_SYSTEM
        and t.get("code") == codes.SYNTHETIC_TAG_CODE
        for t in tags or []
    )


def require_synthetic(resource: dict[str, Any]) -> None:
    """This integration accepts synthetic test data only (meta.tag HTEST)."""
    if not is_synthetic(resource):
        raise _quarantine("not_tagged_as_synthetic_test_data")


def parse_reference(value: Any, expected_type: str) -> str:
    """``{"reference": "Type/id"}`` -> id. Only relative same-server references."""
    ref = value.get("reference") if isinstance(value, dict) else None
    if not isinstance(ref, str):
        raise _quarantine(f"missing_{expected_type.lower()}_reference")
    parts = ref.split("/")
    if len(parts) not in {2, 4} or parts[0] != expected_type or not _ID.match(parts[1]):
        raise _quarantine("unsupported_reference", expected=expected_type)
    if len(parts) == 4 and parts[2] != "_history":
        raise _quarantine("unsupported_reference", expected=expected_type)
    return parts[1]


def _time(value: Any, field_name: str) -> datetime:
    try:
        return parse_fhir_datetime(value)
    except TimestampError as exc:
        raise _quarantine(exc.reason, field=field_name) from None


# --- Patient -------------------------------------------------------------------------

# Fields that could identify a real person. They are never stored; their presence is
# only noted (by name) in the ledger. Synthetic resources should not carry them at all.
IDENTIFYING_FIELDS = ("name", "birthDate", "telecom", "address", "photo", "contact")


def map_patient(resource: dict[str, Any]) -> PatientRecord:
    meta = read_meta(resource)
    require_synthetic(resource)
    pseudonym = None
    for ident in resource.get("identifier") or []:
        if isinstance(ident, dict) and ident.get("system") == codes.PSEUDONYM_SYSTEM:
            value = ident.get("value")
            if isinstance(value, str) and _PSEUDONYM.match(value):
                pseudonym = value
            else:
                raise _quarantine("invalid_pseudonym")
    ignored = tuple(f for f in IDENTIFYING_FIELDS if resource.get(f))
    return PatientRecord(meta.resource_id, pseudonym, ignored)


# --- Encounter -----------------------------------------------------------------------


def _unit_name(resource: dict[str, Any]) -> str:
    for loc in resource.get("location") or []:
        display = (loc.get("location") or {}).get("display") if isinstance(loc, dict) else None
        if isinstance(display, str) and _UNIT_NAME.match(display.strip()):
            return display.strip()
    return DEFAULT_UNIT_NAME


def map_encounter(resource: dict[str, Any]) -> EncounterRecord:
    meta = read_meta(resource)
    require_synthetic(resource)
    status = resource.get("status")
    if status in REJECTED_ENCOUNTER_STATUSES:
        raise Rejected(FhirReceiptOutcome.NOT_APPLIED, f"encounter_status_{status}")
    if status not in ACCEPTED_ENCOUNTER_STATUSES:
        raise _quarantine("invalid_encounter_status")
    patient_id = parse_reference(resource.get("subject"), "Patient")
    period = _obj(resource.get("period"))
    admission = _time(period.get("start"), "period.start")
    discharge = _time(period["end"], "period.end") if period.get("end") is not None else None
    if discharge is not None and discharge < admission:
        raise _quarantine("discharge_before_admission")
    if status == "finished" and discharge is None:
        raise _quarantine("finished_without_end")
    return EncounterRecord(
        meta.resource_id, patient_id, status, admission, discharge, _unit_name(resource)
    )


# --- Observation ---------------------------------------------------------------------


def _loinc(concept: Any) -> str | None:
    for coding in _obj(concept).get("coding") or []:
        if isinstance(coding, dict) and coding.get("system") == codes.LOINC_SYSTEM:
            code = coding.get("code")
            if isinstance(code, str):
                return code
    return None


def _codings(concept: Any) -> list[dict[str, str]]:
    """Original codings (system/code only) for the ledger when unmapped."""
    out = []
    for coding in _obj(concept).get("coding") or []:
        if isinstance(coding, dict):
            out.append(
                {
                    "system": str(coding.get("system", ""))[:100],
                    "code": str(coding.get("code", ""))[:40],
                }
            )
    return out[:5]


def _method(resource: dict[str, Any]) -> MeasurementMethod:
    concept = resource.get("method")
    for coding in _obj(concept).get("coding") or []:
        if isinstance(coding, dict) and coding.get("system") == codes.METHOD_SYSTEM:
            method = codes.METHOD_CODES.get(str(coding.get("code")))
            if method is not None:
                return method
    return MeasurementMethod.UNKNOWN


def _quantity(
    element: dict[str, Any], otype: ObservationType, loinc: str, *, component: bool
) -> ObservationValue:
    if element.get("dataAbsentReason") is not None and element.get("valueQuantity") is None:
        absent = _codings(element.get("dataAbsentReason"))
        raise Rejected(
            FhirReceiptOutcome.NOT_APPLIED,
            "data_absent",
            {"loinc": loinc, "data_absent_reason": absent[0]["code"] if absent else None},
        )
    qty = element.get("valueQuantity")
    if not isinstance(qty, dict):
        raise Rejected(FhirReceiptOutcome.UNMAPPED, "unsupported_value_type", {"loinc": loinc})
    value = qty.get("value")
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise _quarantine("invalid_numeric_value", loinc=loinc)
    system, ucum = qty.get("system"), qty.get("code")
    rule = (
        codes.UCUM_UNITS[otype].get(ucum)
        if system == codes.UCUM_SYSTEM and isinstance(ucum, str)
        else None
    )
    if rule is None:
        raise Rejected(
            FhirReceiptOutcome.UNMAPPED,
            "unsupported_unit",
            {"loinc": loinc, "unit_system": str(system)[:100], "unit_code": str(ucum)[:20]},
        )
    assert isinstance(ucum, str)  # guaranteed by the rule lookup above
    unit = qty.get("unit")
    unit_text = unit if isinstance(unit, str) else ucum
    return ObservationValue(otype, loinc, float(value), ucum, unit_text[:32], rule, component)


def map_observation(
    resource: dict[str, Any],
    *,
    received_at: datetime,
    future_tolerance: timedelta,
) -> ObservationRecord:
    meta = read_meta(resource)
    require_synthetic(resource)
    status = resource.get("status")
    if status not in KNOWN_OBSERVATION_STATUSES:
        raise _quarantine("invalid_observation_status")
    if status not in ACCEPTED_OBSERVATION_STATUSES:
        raise Rejected(FhirReceiptOutcome.NOT_APPLIED, f"status_{status}")
    if meta.last_updated is None:
        raise _quarantine("missing_last_updated")

    loinc = _loinc(resource.get("code"))
    values: list[ObservationValue]
    if loinc == codes.BP_PANEL_CODE:
        components = [c for c in resource.get("component") or [] if isinstance(c, dict)]
        values = []
        for comp in components:
            c_code = _loinc(comp.get("code"))
            if c_code not in codes.BP_COMPONENT_CODES:
                raise Rejected(
                    FhirReceiptOutcome.UNMAPPED,
                    "unmapped_component_code",
                    {"codings": _codings(comp.get("code"))},
                )
            values.append(_quantity(comp, codes.LOINC_TO_TYPE[c_code], c_code, component=True))
        if not values:
            raise Rejected(
                FhirReceiptOutcome.UNMAPPED, "panel_without_components", {"loinc": loinc}
            )
        if len({v.loinc for v in values}) != len(values):
            raise _quarantine("duplicate_component", loinc=loinc)
    elif loinc in codes.LOINC_TO_TYPE:
        values = [_quantity(resource, codes.LOINC_TO_TYPE[loinc], loinc, component=False)]
    else:
        raise Rejected(
            FhirReceiptOutcome.UNMAPPED,
            "unmapped_code",
            {"codings": _codings(resource.get("code"))},
        )

    patient_id = parse_reference(resource.get("subject"), "Patient")
    encounter_id = parse_reference(resource.get("encounter"), "Encounter")
    if "effectiveDateTime" in resource:
        charted = _time(resource.get("effectiveDateTime"), "effectiveDateTime")
    elif "effectiveInstant" in resource:
        charted = _time(resource.get("effectiveInstant"), "effectiveInstant")
    elif "effectivePeriod" in resource:
        raise _quarantine("effective_period_not_supported")
    else:
        raise _quarantine("missing_effective_time")
    if charted > received_at + future_tolerance:
        raise _quarantine(
            "effective_time_in_future",
            ahead_seconds=int((charted - received_at).total_seconds()),
        )
    issued = None
    context: dict[str, Any] = {"status": status}
    if resource.get("issued") is not None:
        issued = _time(resource.get("issued"), "issued")
        context["issued_after_effective_seconds"] = int((issued - charted).total_seconds())
    context["stored_after_effective_seconds"] = int((meta.last_updated - charted).total_seconds())
    context["received_after_effective_seconds"] = int((received_at - charted).total_seconds())
    return ObservationRecord(
        resource_id=meta.resource_id,
        patient_resource_id=patient_id,
        encounter_resource_id=encounter_id,
        status=status,
        charted_at=charted,
        recorded_at=meta.last_updated,
        issued=issued,
        method=_method(resource),
        values=tuple(values),
        context=context,
    )
