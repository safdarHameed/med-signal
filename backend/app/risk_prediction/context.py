"""Pre-ICU and peri-procedural context from local MIMIC-IV Demo hosp files (aggregate only).

Answers two feasibility questions the ingested ICU data cannot:
* Were vasopressors given *before* ICU admission (hosp/emar, ward administrations)?
  Operating-room anaesthesia records are not part of MIMIC-IV, so intra-operative
  vasopressor exposure remains unobservable.
* Did the stay follow surgery (previous care unit PACU; surgical service at admission),
  which makes early/short phenylephrine courses plausibly peri-procedural?

Reads the raw files locally, joins on backend-only provenance identifiers in memory and
returns counts only. Nothing patient-level is printed, stored or transmitted. Ingestion
is not changed.
"""

import csv
import gzip
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.models import IcuStay
from app.models.enums import SourceDataset
from app.risk_prediction.definition import DEFAULT_DEFINITION, OutcomeDefinition
from app.risk_prediction.feasibility import StayData, load_cohort

VASOPRESSOR_WORDS = ("norepinephrine", "phenylephrine", "vasopressin", "epinephrine", "dopamine")
# eMAR events meaning the drug was (or kept being) given; infusions are charted as
# Started/Confirmed/Restarted rather than Administered.
GIVEN_EVENTS = frozenset({"Administered", "Started", "Confirmed", "Restarted"})
# Local anaesthetic combinations contain epinephrine but are not vasopressor therapy.
EXCLUDED_WORDS = ("lidocaine", "bupivacaine", "articaine")
SURGICAL_SERVICES = frozenset({"SURG", "CSURG", "NSURG", "VSURG", "TSURG", "TRAUM", "ORTHO", "GYN"})


def _rows(path: Path) -> Iterator[dict[str, str]]:
    with gzip.open(path, "rt", newline="") as fh:
        yield from csv.DictReader(fh)


def _ts(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _prev_unit_category(unit: str | None) -> str:
    if not unit:
        return "unknown"
    if unit == "PACU":
        return "pacu_postoperative"
    if unit.startswith("Emergency Department"):
        return "emergency_department"
    if "Intensive Care" in unit or unit.endswith("(CCU)"):
        return "another_icu"
    return "ward_or_other"


def _first_course_category(sd: StayData, d: OutcomeDefinition) -> str:
    if not sd.courses:
        return "no_vasopressor"
    first = min(sd.courses, key=lambda c: c.start)
    if first.start < sd.context.admission:
        return "before_admission"
    if first.start <= sd.context.admission + d.warmup:
        return "within_warmup"
    if first.duration < d.min_course_duration:
        return "short_after_warmup"
    return "qualifying_after_warmup"


def analyse_context(
    session: Session, raw_root: Path, d: OutcomeDefinition = DEFAULT_DEFINITION
) -> dict[str, Any]:
    hosp = raw_root / "hosp"
    required = [hosp / f for f in ("transfers.csv.gz", "services.csv.gz", "emar.csv.gz")]
    if not all(p.exists() for p in required):
        return {"available": False, "reason": "MIMIC-IV Demo hosp files not found locally"}

    cohort = load_cohort(session, SourceDataset.MIMIC_IV_DEMO)
    stays = {
        s.id: s
        for s in session.query(IcuStay).filter(IcuStay.id.in_([c.context.stay_id for c in cohort]))
    }
    # hadm -> list of (stay uuid, naive intime). Times are naive in both sources.
    by_hadm: dict[str, list[tuple[Any, datetime]]] = defaultdict(list)
    for sd in cohort:
        s = stays[sd.context.stay_id]
        if s.source_admission_identifier:
            by_hadm[s.source_admission_identifier].append(
                (s.id, sd.context.admission.replace(tzinfo=None))
            )

    prev_unit: dict[Any, tuple[datetime, str]] = {}
    for r in _rows(hosp / "transfers.csv.gz"):
        out = _ts(r["outtime"])
        for stay_id, intime in by_hadm.get(r["hadm_id"], []):
            if out is None or not r["careunit"] or out > intime + timedelta(minutes=1):
                continue
            # skip the ICU transfer itself (its outtime is after intime)
            if stay_id not in prev_unit or out > prev_unit[stay_id][0]:
                prev_unit[stay_id] = (out, r["careunit"])

    service: dict[Any, tuple[datetime, str]] = {}
    for r in _rows(hosp / "services.csv.gz"):
        t = _ts(r["transfertime"])
        for stay_id, intime in by_hadm.get(r["hadm_id"], []):
            if t is None or t > intime + timedelta(hours=1):
                continue
            if stay_id not in service or t > service[stay_id][0]:
                service[stay_id] = (t, r["curr_service"])

    pre_icu_vaso: set[Any] = set()
    for r in _rows(hosp / "emar.csv.gz"):
        med = (r["medication"] or "").lower()
        if not any(w in med for w in VASOPRESSOR_WORDS) or any(w in med for w in EXCLUDED_WORDS):
            continue
        if r["event_txt"] not in GIVEN_EVENTS:
            continue
        t = _ts(r["charttime"])
        for stay_id, intime in by_hadm.get(r["hadm_id"], []):
            if t is not None and t < intime:
                pre_icu_vaso.add(stay_id)

    cross_prev: Counter[str] = Counter()
    cross_service: Counter[str] = Counter()
    pre_icu_by_cat: Counter[str] = Counter()
    for sd in cohort:
        cat = _first_course_category(sd, d)
        sid = sd.context.stay_id
        cross_prev[f"{cat}|{_prev_unit_category(prev_unit.get(sid, (None, None))[1])}"] += 1
        svc = service.get(sid, (None, None))[1]
        kind = "unknown" if svc is None else ("surgical" if svc in SURGICAL_SERVICES else "medical")
        cross_service[f"{cat}|{kind}"] += 1
        if sid in pre_icu_vaso:
            pre_icu_by_cat[cat] += 1
    return {
        "available": True,
        "note": "Operating-room (anaesthesia) administrations are not in MIMIC-IV; "
        "intra-operative vasopressor exposure is unobservable.",
        "first_course_by_previous_unit": dict(sorted(cross_prev.items())),
        "first_course_by_service_at_admission": dict(sorted(cross_service.items())),
        "stays_with_ward_vasopressor_before_icu": len(pre_icu_vaso),
        "ward_vasopressor_before_icu_by_first_course": dict(sorted(pre_icu_by_cat.items())),
    }
