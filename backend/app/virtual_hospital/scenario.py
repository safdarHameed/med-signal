"""Deterministic synthetic ICU scenario (SIMULATED DATA, no real people).

Four fictional beds, identified only by pseudonyms (no names, birth dates or contact
details). Every resource is tagged HTEST (test health data).

Timeline (anchor ``A`` = first round; stored implicitly as BED-01's admission time on the
FHIR server, so a restarted publisher continues the same schedule):

* rounds 0..HISTORY_ROUNDS-1: hourly history before the demo starts
  (A, A+1h, ..., published in one batch, i.e. received late, which is honest);
* then up to LIVE_ROUNDS live rounds every LIVE_ROUND_SECONDS.

Every value is a pure function of (bed, round): re-running produces identical resources,
so re-publishing is a no-op on the server.

Scenario features:
  VH-BED-01  stable; one heart rate is amended later (new version -> NOT_APPLIED);
             two transient SpO2 dips to 89 % (alert, clearing, recurrence)
  VH-BED-02  progressive deterioration (rising HR/RR/temperature, falling SpO2/BP);
             arterial line in addition to cuff pressure; one SaO2 blood-gas value
             (LOINC 2708-6, intentionally unmapped)
  VH-BED-03  data gaps: temperature charted once (in °F), SpO2 missing every third
             round, one BP set entered late, two heart rates of 0 (probe artefacts)
  VH-BED-04  stable; discharged during the live phase (Encounter update)

The deterioration is a scripted demonstration curve, not a clinical model.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.integrations.fhir import codes
from app.integrations.fhir.timestamps import format_fhir_instant

HISTORY_ROUNDS = 6
LIVE_ROUND_SECONDS = 30
LIVE_ROUNDS = 120
MIN_PUBLISH_DELAY_SECONDS = 5
TEMPERATURE_EVERY = 4

BEDS = ("bed01", "bed02", "bed03", "bed04")
PSEUDONYM = {b: f"VH-BED-{b[-2:]}" for b in BEDS}
ADMISSION_OFFSET_MINUTES = {"bed01": 0, "bed02": 15, "bed03": 30, "bed04": 45}
UNIT_NAME = "Virtual ICU"

# Round indices of scripted events (live rounds start at HISTORY_ROUNDS).
L = HISTORY_ROUNDS
AMEND_ROUND, AMEND_AT_ROUND = L + 3, L + 6  # BED-01 HR amended 3 rounds later
LATE_BP_ROUND, LATE_BP_AT_ROUND = L + 2, L + 6  # BED-03 BP entered 4 rounds late
SAO2_ROUND = L + 4  # BED-02 blood gas (unmapped code)
ARTEFACT_ROUND = L + 10  # BED-03 HR 0
DISCHARGE_ROUND = L + 8  # BED-04 discharged
# BED-01 transient SpO2 dips (clinical alert raised, cleared, then recurring) and a second
# BED-03 heart-rate artefact (verification alert recurring after clearing).
SPO2_DIP_ROUNDS = (L + 5, L + 16)
SECOND_ARTEFACT_ROUND = L + 24

TAG = {
    "system": codes.SYNTHETIC_TAG_SYSTEM,
    "code": codes.SYNTHETIC_TAG_CODE,
    "display": "test health data",
}


def patient_id(bed: str) -> str:
    return f"vh-pt-{bed}"


def encounter_id(bed: str) -> str:
    return f"vh-enc-{bed}"


def round_time(anchor: datetime, k: int) -> datetime:
    if k < HISTORY_ROUNDS:
        return anchor + timedelta(hours=k)
    return anchor + timedelta(
        hours=HISTORY_ROUNDS, seconds=(k - HISTORY_ROUNDS) * LIVE_ROUND_SECONDS
    )


def live_start(anchor: datetime) -> datetime:
    return round_time(anchor, HISTORY_ROUNDS)


def anchor_for_new_run(now: datetime) -> datetime:
    """New scenario: the live phase starts now (whole seconds), history lies behind it."""
    return now.replace(microsecond=0) - timedelta(hours=HISTORY_ROUNDS)


def admission_time(anchor: datetime, bed: str) -> datetime:
    return anchor - timedelta(minutes=ADMISSION_OFFSET_MINUTES[bed])


def _unit(seed: str) -> float:
    """Deterministic pseudo-random number in [0, 1)."""
    return int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16) / 0x100000000


def _noise(seed: str, amplitude: float) -> float:
    return (2 * _unit(seed) - 1) * amplitude


def _delay(seed: str) -> timedelta:
    return timedelta(seconds=MIN_PUBLISH_DELAY_SECONDS + int(_unit("delay:" + seed) * 20))


def severity(bed: str, k: int) -> float:
    """0..1 scripted deterioration for BED-02 (0 for everyone else)."""
    if bed != "bed02":
        return 0.0
    return min(1.0, max(0.0, (k - 2) / 30))


BASELINE = {
    "bed01": {"hr": 78, "rr": 15, "spo2": 97, "sys": 124, "dia": 72, "temp": 36.9},
    "bed02": {"hr": 86, "rr": 17, "spo2": 96, "sys": 122, "dia": 70, "temp": 37.2},
    "bed03": {"hr": 92, "rr": 18, "spo2": 95, "sys": 118, "dia": 66, "temp": 37.0},
    "bed04": {"hr": 70, "rr": 14, "spo2": 98, "sys": 130, "dia": 78, "temp": 36.7},
}
# Change at full severity.
DETERIORATION = {"hr": 42, "rr": 12, "spo2": -8, "sys": -38, "dia": -22, "temp": 1.8}


def vitals(bed: str, k: int) -> dict[str, float]:
    s = severity(bed, k)
    v: dict[str, float] = {}
    for key, base in BASELINE[bed].items():
        amp = {"hr": 3, "rr": 1.5, "spo2": 1, "sys": 5, "dia": 4, "temp": 0.15}[key]
        value = base + DETERIORATION[key] * s + _noise(f"{bed}:{k}:{key}", amp)
        v[key] = round(value, 1) if key == "temp" else float(round(value))
    v["spo2"] = min(v["spo2"], 100.0)
    v["map"] = float(round((v["sys"] + 2 * v["dia"]) / 3))
    return v


@dataclass(frozen=True)
class Planned:
    publish_at: datetime
    resource: dict[str, Any]

    @property
    def key(self) -> str:
        return f"{self.resource['resourceType']}/{self.resource['id']}"


def _quantity(value: float, ucum: str, unit: str) -> dict[str, Any]:
    return {"value": value, "unit": unit, "system": codes.UCUM_SYSTEM, "code": ucum}


def _concept(code: str, display: str, system: str = codes.LOINC_SYSTEM) -> dict[str, Any]:
    return {"coding": [{"system": system, "code": code, "display": display}], "text": display}


VITAL_SIGNS = {
    "coding": [
        {
            "system": "http://terminology.hl7.org/CodeSystem/observation-category",
            "code": "vital-signs",
            "display": "Vital Signs",
        }
    ]
}


def _observation(
    bed: str, rid: str, effective: datetime, issued: datetime, code: str, **body: Any
) -> dict[str, Any]:
    resource: dict[str, Any] = {
        "resourceType": "Observation",
        "id": rid,
        "meta": {"tag": [TAG]},
        "status": body.pop("status", "final"),
        "category": [VITAL_SIGNS],
        "code": _concept(code, codes.LOINC_DISPLAY.get(code, body.pop("display", code))),
        "subject": {"reference": f"Patient/{patient_id(bed)}"},
        "encounter": {"reference": f"Encounter/{encounter_id(bed)}"},
        "effectiveDateTime": format_fhir_instant(effective),
        "issued": format_fhir_instant(issued),
    }
    body.pop("display", None)
    resource.update(body)
    return resource


def _method(method: str) -> dict[str, Any]:
    return _concept(method, method.replace("_", " ").title(), codes.METHOD_SYSTEM)


def _bp_panel(
    bed: str, rid: str, t: datetime, issued: datetime, v: dict[str, float], method: str
) -> dict[str, Any]:
    comps = [
        ("8480-6", v["sys"]),
        ("8462-4", v["dia"]),
        ("8478-0", v["map"]),
    ]
    return _observation(
        bed,
        rid,
        t,
        issued,
        codes.BP_PANEL_CODE,
        method=_method(method),
        component=[
            {
                "code": _concept(c, codes.LOINC_DISPLAY[c]),
                "valueQuantity": _quantity(val, "mm[Hg]", "mmHg"),
            }
            for c, val in comps
        ],
    )


def round_observations(anchor: datetime, bed: str, k: int) -> list[Planned]:
    """Observations charted for ``bed`` at round ``k`` (with their publish times)."""
    if bed == "bed04" and k >= DISCHARGE_ROUND:
        return []
    t = round_time(anchor, k)
    v = vitals(bed, k)
    prefix = f"vh-{bed}-r{k:03d}"
    out: list[Planned] = []

    def add(suffix: str, code: str, publish_at: datetime | None = None, **body: Any) -> None:
        rid = f"{prefix}-{suffix}"
        when = publish_at or t + _delay(rid)
        out.append(Planned(when, _observation(bed, rid, t, when, code, **body)))

    artefact = k in (ARTEFACT_ROUND, SECOND_ARTEFACT_ROUND)
    hr = 0.0 if (bed == "bed03" and artefact) else v["hr"]
    if bed == "bed01" and k in SPO2_DIP_ROUNDS:
        v["spo2"] = 89.0
    add("hr", "8867-4", valueQuantity=_quantity(hr, "/min", "beats/minute"))
    add("rr", "9279-1", valueQuantity=_quantity(v["rr"], "/min", "breaths/minute"))
    if not (bed == "bed03" and k % 3 == 1):
        add("spo2", "59408-5", valueQuantity=_quantity(v["spo2"], "%", "%"))
    late = bed == "bed03" and k == LATE_BP_ROUND
    nibp_at = (
        round_time(anchor, LATE_BP_AT_ROUND) + _delay(prefix)
        if late
        else t + _delay(prefix + "-nibp")
    )
    out.append(Planned(nibp_at, _bp_panel(bed, f"{prefix}-nibp", t, nibp_at, v, "NON_INVASIVE")))
    if bed == "bed02" and k >= HISTORY_ROUNDS:
        art = {key: v[key] + (4 if key == "sys" else 2) for key in ("sys", "dia")}
        art["map"] = float(round((art["sys"] + 2 * art["dia"]) / 3))
        at = t + _delay(prefix + "-abp")
        out.append(Planned(at, _bp_panel(bed, f"{prefix}-abp", t, at, art, "ARTERIAL")))
    if bed == "bed03":
        if k == 0:  # the only temperature for this bed, charted in Fahrenheit
            add(
                "temp",
                "8310-5",
                valueQuantity=_quantity(round(v["temp"] * 9 / 5 + 32, 1), "[degF]", "degF"),
            )
    elif k % TEMPERATURE_EVERY == 0:
        add("temp", "8310-5", valueQuantity=_quantity(v["temp"], "Cel", "C"))
    if bed == "bed02" and k == SAO2_ROUND:
        add(
            "sao2",
            "2708-6",
            display="Oxygen saturation in Arterial blood",
            valueQuantity=_quantity(91.0, "%", "%"),
        )
    return out


def amended(anchor: datetime, planned: Planned) -> Planned:
    """BED-01's scripted heart-rate correction (published as a new version)."""
    r = dict(planned.resource)
    r["status"] = "amended"
    r["valueQuantity"] = _quantity(r["valueQuantity"]["value"] - 6, "/min", "beats/minute")
    when = round_time(anchor, AMEND_AT_ROUND) + _delay(r["id"] + ":amend")
    r["issued"] = format_fhir_instant(when)
    return Planned(when, r)


def patient(bed: str) -> dict[str, Any]:
    return {
        "resourceType": "Patient",
        "id": patient_id(bed),
        "meta": {"tag": [TAG]},
        "identifier": [{"system": codes.PSEUDONYM_SYSTEM, "value": PSEUDONYM[bed]}],
        "active": True,
    }


def encounter(anchor: datetime, bed: str, now: datetime) -> dict[str, Any]:
    period: dict[str, str] = {"start": format_fhir_instant(admission_time(anchor, bed))}
    status = "in-progress"
    discharge = round_time(anchor, DISCHARGE_ROUND)
    if bed == "bed04" and now >= discharge:
        status = "finished"
        period["end"] = format_fhir_instant(discharge)
    return {
        "resourceType": "Encounter",
        "id": encounter_id(bed),
        "meta": {"tag": [TAG]},
        "status": status,
        "class": {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": "ACUTE",
            "display": "inpatient acute",
        },
        "subject": {"reference": f"Patient/{patient_id(bed)}"},
        "period": period,
        "location": [{"location": {"display": UNIT_NAME}}],
    }


def due_resources(anchor: datetime, now: datetime) -> list[Planned]:
    """Desired server state at ``now``: every resource whose publish time has come.

    Ordered Patients, Encounters, then Observations by publish time (references must
    exist before they are used). A resource with a later version due (the amendment)
    appears in its latest due form only.
    """
    patients = [Planned(admission_time(anchor, b), patient(b)) for b in BEDS]
    encounters = [Planned(admission_time(anchor, b), encounter(anchor, b, now)) for b in BEDS]
    observations: list[Planned] = []
    last_round = HISTORY_ROUNDS + LIVE_ROUNDS
    for k in range(last_round):
        if round_time(anchor, k) > now:
            break
        for bed in BEDS:
            for p in round_observations(anchor, bed, k):
                if bed == "bed01" and k == AMEND_ROUND and p.resource["id"].endswith("-hr"):
                    fixed = amended(anchor, p)
                    if fixed.publish_at <= now:
                        p = fixed
                if p.publish_at <= now:
                    observations.append(p)
    observations.sort(key=lambda p: (p.publish_at, p.resource["id"]))
    return patients + encounters + observations


def scenario_end(anchor: datetime) -> datetime:
    return round_time(anchor, HISTORY_ROUNDS + LIVE_ROUNDS - 1)
