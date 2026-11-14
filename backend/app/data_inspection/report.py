"""Render a compact Markdown summary from aggregate inspection results."""

from typing import Any

# Columns whose values are fractions (0..1) and should render as percentages.
PERCENT_HEADERS = {"coverage", "gaps >60 min", "availability missing"}


def _fmt(v: Any, *, percent: bool = False) -> str:
    if v is None:
        return "—"
    if percent and isinstance(v, int | float):
        return f"{v:.2%}"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    pct = [h in PERCENT_HEADERS for h in headers]
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += [
        "| " + " | ".join(_fmt(c, percent=p) for c, p in zip(r, pct, strict=True)) + " |"
        for r in rows
    ]
    return "\n".join(lines)


def render_summary(results: dict[str, Any], *, dataset: str) -> str:
    out = [
        "# MIMIC-IV Demo — automated inspection summary",
        "",
        f"Dataset: `{dataset}`. Aggregate statistics only; regenerate with "
        "`python -m app.data_inspection`.",
        "",
    ]
    if profiles := results.get("profile"):
        out += ["## Tables", ""]
        out.append(
            _table(
                ["table", "rows", "columns", "subjects", "admissions", "stays"],
                [
                    [
                        p["table"],
                        p.get("rows"),
                        len(p.get("columns", [])),
                        p.get("distinct_ids", {}).get("subject_id"),
                        p.get("distinct_ids", {}).get("hadm_id"),
                        p.get("distinct_ids", {}).get("stay_id"),
                    ]
                    for p in profiles
                    if p.get("present")
                ],
            )
        )
        out.append("")
    if (vitals := results.get("vitals")) and vitals.get("available"):
        out += ["## Vital-sign items", ""]
        out.append(
            _table(
                ["vital", "itemid", "role", "label", "unit", "obs", "stays", "coverage"],
                [
                    [
                        i["vital"],
                        i["itemid"],
                        i["role"],
                        i["label"],
                        i["dictionary_unit"],
                        i["observations"],
                        i["distinct_stays"],
                        i["stay_coverage"],
                    ]
                    for i in vitals["items"]
                ],
            )
        )
        out += ["", "## Vital-sign coverage (primary items)", ""]
        out.append(
            _table(
                ["vital", "stays with any", "coverage", "median min between obs", "gaps >60 min"],
                [
                    [
                        k,
                        v["stays_with_any"],
                        v["stay_coverage"],
                        v["minutes_between_observations"].get("median"),
                        v["gaps_over_60_min_fraction"],
                    ]
                    for k, v in vitals["coverage"].items()
                ],
            )
        )
        out.append("")
    if (vaso := results.get("vasopressors")) and vaso.get("available"):
        s = vaso["vasopressor_summary"]
        out += [
            "## Vasopressors (feasibility counts)",
            "",
            f"- Stays with any vasopressor infusion: {s['stays_with_any_vasopressor']} of "
            f"{s['stays_total']}",
            f"- Exposure episodes (rows merged with 1 h gap): "
            f"{s['exposure_episodes_gap_merged_1h']}",
            "",
        ]
        out.append(
            _table(
                ["baseline window", "in ICU", "vasopressor-free", "first start after window"],
                [
                    [
                        k,
                        v["stays_in_icu_at_time"],
                        v["vasopressor_free_at_time"],
                        v["first_vasopressor_start_after_time"],
                    ]
                    for k, v in vaso["baseline_window_exploration"].items()
                ],
            )
        )
        out.append("")
    if ts := results.get("timestamps"):
        out += ["## Availability lag (availability time minus event time)", ""]
        out.append(
            _table(
                [
                    "table",
                    "rows",
                    "availability missing",
                    "median lag min",
                    "p95 lag min",
                    "negative lag rows",
                ],
                [
                    [
                        t["table"],
                        t.get("rows"),
                        t.get("availability_missing_fraction"),
                        t.get("lag_minutes", {}).get("median"),
                        t.get("lag_minutes", {}).get("p95"),
                        t.get("negative_lag_rows"),
                    ]
                    for t in ts["availability_lag"]
                    if t.get("present") and "rows" in t
                ],
            )
        )
        out.append("")
    return "\n".join(out)
