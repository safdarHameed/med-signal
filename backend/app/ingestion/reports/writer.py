"""Write ingestion reports (aggregate counts only) as JSON + Markdown."""

import json
from pathlib import Path
from typing import Any


def _md_dict(title: str, data: dict[str, Any]) -> list[str]:
    lines = [f"### {title}", "", "| key | value |", "|---|---|"]
    for k, v in data.items():
        if isinstance(v, dict) and len(v) > 12:
            v = f"{len(v)} entries (see JSON)"
        lines.append(f"| {k} | {v} |")
    return [*lines, ""]


def render_markdown(report: dict[str, Any]) -> str:
    out = [
        f"# MIMIC-IV demo ingestion report ({report.get('mode')})",
        "",
        f"Generated {report.get('generated_at')} · status **{report.get('status', 'ok')}** · "
        f"database: {report.get('database')} · duration {report.get('duration_seconds')} s",
        "",
        "Aggregate counts only; no patient-level rows or identifiers.",
        "",
    ]
    if "error" in report:
        out += ["## Error", "", f"`{report['error']}`", ""]
    if pre := report.get("preflight"):
        out += ["## Source files", "", "| file | sha256 | verified |", "|---|---|---|"]
        out += [
            f"| {c['file']} | `{(c['sha256'] or '')[:16]}…` | {c['verified']} |"
            for c in pre["checksums"]
        ]
        out.append("")
    for key in ("patients", "icu_stays", "observations", "treatment_events"):
        if key in report:
            out += _md_dict(key.replace("_", " ").title(), report[key])
    if ts := report.get("timestamp_semantics"):
        out += [
            "## Timestamp semantics",
            "",
            f"_{ts['storage_convention']}_",
            "",
            "Stored columns hold the **original source timestamps**. Effective availability "
            "is **derived at query time** and never stored.",
            "",
        ]
        for entity in ("observations", "treatment_events"):
            sem = ts[entity]
            mapping = ", ".join(f"`{s}` → `{d}`" for s, d in sem["source_to_stored"].items())
            out += [
                f"### {entity.replace('_', ' ').title()}",
                "",
                f"- Source → stored: {mapping}",
                f"- Effective availability (derived): `{sem['effective_availability']['rule']}`"
                f" via `{sem['effective_availability']['implementation']}`",
            ]
            out += [
                f"- {k.replace('_', ' ')}: **{v}**" for k, v in sem.items() if isinstance(v, int)
            ]
            out.append("")
    for key in ("reconciliation", "database_validation"):
        if checks := report.get(key):
            out += [
                f"## {key.replace('_', ' ').title()}",
                "",
                "| check | expected | actual | status | note |",
                "|---|---|---|---|---|",
            ]
            out += [
                f"| {c['check']} | {c['expected']} | {c['actual']} | {c['status']} | {c['note']} |"
                for c in checks
            ]
            out.append("")
    return "\n".join(out)


def write_report(report: dict[str, Any], directory: Path, name: str) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    stamp = str(report.get("generated_at", "")).replace(":", "").replace("-", "")
    json_path = directory / f"{name}-{stamp}.json"
    md_path = directory / f"{name}-{stamp}.md"
    payload = json.dumps(report, indent=2, sort_keys=True, default=str) + "\n"
    json_path.write_text(payload)
    md_path.write_text(render_markdown(report))
    (directory / f"latest-{name}.json").write_text(payload)
    (directory / f"latest-{name}.md").write_text(render_markdown(report))
    return json_path, md_path
