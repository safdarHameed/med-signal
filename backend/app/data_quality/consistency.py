"""Consistency: logical relationships between related measurements.

Blood pressure: systolic, diastolic and mean values are grouped into a *set* only when
they share the **same measurement method** and were charted within a small tolerance.
Arterial and non-invasive values are never compared with each other (different
measurements), and sets of unknown method are not paired. Temperature recorded in °F
and °C close together is compared after deterministic conversion.
"""

from datetime import timedelta

from app.data_quality.config import FAHRENHEIT_UNITS, MonitoringProfile
from app.data_quality.findings import finding, result
from app.data_quality.schemas import DimensionResult, QualityFinding
from app.data_quality.types import ObsView, Severity, sort_key
from app.models.enums import MeasurementMethod, ObservationType

DIMENSION = "consistency"
OT = ObservationType


def _closest(target: ObsView, pool: list[ObsView], tolerance: timedelta) -> ObsView | None:
    near = [p for p in pool if abs(p.charted_at - target.charted_at) <= tolerance]
    return (
        min(near, key=lambda p: (abs(p.charted_at - target.charted_at), str(p.id)))
        if near
        else None
    )


def bp_sets(
    window: list[ObsView], tolerance: timedelta
) -> list[tuple[ObsView, ObsView, ObsView | None]]:
    """(systolic, diastolic, mean|None) triples of the same method, deterministic."""
    sets = []
    for method in sorted({o.measurement_method for o in window}, key=str):
        if method == MeasurementMethod.UNKNOWN:
            continue
        same = [o for o in window if o.measurement_method == method]
        dia = [o for o in same if o.observation_type == OT.DIASTOLIC_BLOOD_PRESSURE]
        mean = [o for o in same if o.observation_type == OT.MEAN_ARTERIAL_PRESSURE]
        for sbp in sorted(
            (o for o in same if o.observation_type == OT.SYSTOLIC_BLOOD_PRESSURE), key=sort_key
        ):
            dbp = _closest(sbp, dia, tolerance)
            if dbp is not None:
                sets.append((sbp, dbp, _closest(sbp, mean, tolerance)))
    return sets


def check_bp_set(
    sbp: ObsView, dbp: ObsView, map_: ObsView | None, tol_mmhg: float
) -> list[QualityFinding]:
    method = sbp.measurement_method.value.replace("_", "-").lower()
    out = []
    if dbp.value > sbp.value:
        out.append(
            finding(
                "CONS-DBP-ABOVE-SBP",
                DIMENSION,
                Severity.FAIL,
                f"Diastolic ({dbp.value:g}) exceeds systolic ({sbp.value:g}) in the "
                f"same {method} reading; at least one value is wrong.",
                obs=[sbp, dbp],
                unit="mmHg",
            )
        )
    elif dbp.value == sbp.value:
        out.append(
            finding(
                "CONS-DBP-EQUALS-SBP",
                DIMENSION,
                Severity.WARNING,
                f"Systolic and diastolic are identical ({sbp.value:g}) in the same "
                f"{method} reading; verify.",
                obs=[sbp, dbp],
                unit="mmHg",
            )
        )
    if map_ is not None and not (dbp.value - tol_mmhg <= map_.value <= sbp.value + tol_mmhg):
        out.append(
            finding(
                "CONS-MAP-OUTSIDE-RANGE",
                DIMENSION,
                Severity.WARNING,
                f"Mean pressure {map_.value:g} lies outside the diastolic-systolic "
                f"range {dbp.value:g}-{sbp.value:g} of the same {method} reading.",
                obs=[map_, sbp, dbp],
                value=map_.value,
                unit="mmHg",
                threshold=f"within [DBP - {tol_mmhg:g}, SBP + {tol_mmhg:g}] mmHg",
            )
        )
    return out


def temperature_pairs(window: list[ObsView], tolerance: timedelta) -> list[tuple[ObsView, ObsView]]:
    temps = [o for o in window if o.observation_type == OT.TEMPERATURE]
    f_vals = sorted((o for o in temps if o.unit in FAHRENHEIT_UNITS), key=sort_key)
    c_vals = [o for o in temps if o.unit not in FAHRENHEIT_UNITS]
    pairs = []
    for f in f_vals:
        c = _closest(f, c_vals, tolerance)
        if c is not None:
            pairs.append((f, c))
    return pairs


def assess_consistency(window: list[ObsView], profile: MonitoringProfile) -> DimensionResult:
    sets = bp_sets(window, timedelta(minutes=profile.bp_set_tolerance_min))
    findings: list[QualityFinding] = []
    for sbp, dbp, map_ in sets:
        findings.extend(check_bp_set(sbp, dbp, map_, profile.map_bounds_tolerance_mmhg))

    pairs = temperature_pairs(window, timedelta(minutes=profile.dual_temperature_window_min))
    for f, c in pairs:
        f_in_c = round((f.value - 32.0) * 5.0 / 9.0, 2)
        if abs(f_in_c - c.value) > profile.dual_temperature_tolerance_c:
            findings.append(
                finding(
                    "CONS-TEMPERATURE-UNITS-DISAGREE",
                    DIMENSION,
                    Severity.WARNING,
                    f"Temperatures charted close together disagree: {f.value:g} °F "
                    f"(= {f_in_c:g} °C) vs {c.value:g} {c.unit}.",
                    obs=[f, c],
                    threshold=f"difference > {profile.dual_temperature_tolerance_c:g} °C",
                )
            )

    methods = {
        o.measurement_method
        for o in window
        if o.observation_type in (OT.SYSTOLIC_BLOOD_PRESSURE, OT.DIASTOLIC_BLOOD_PRESSURE)
    }
    if {MeasurementMethod.ARTERIAL, MeasurementMethod.NON_INVASIVE} <= methods:
        findings.append(
            finding(
                "CONS-CROSS-METHOD-NOT-COMPARED",
                DIMENSION,
                Severity.INFO,
                "Arterial and non-invasive pressures are both present; they are different "
                "measurements and are not compared with each other.",
            )
        )
    return result(
        DIMENSION,
        findings,
        len(sets) + len(pairs),
        empty_summary="No same-method blood-pressure sets or paired temperatures to compare.",
        good_summary=f"{len(sets)} blood-pressure set(s) and {len(pairs)} temperature pair(s) "
        "are internally consistent.",
        issue_summary="Some related measurements are inconsistent with each other.",
    )
