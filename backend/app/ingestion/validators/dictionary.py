"""Verify the item mappings against the downloaded ``icu/d_items`` dictionary.

Any mismatch (missing item, different label, unit or target table) is a hard failure:
the pipeline stops rather than ingesting data under a possibly wrong meaning.
"""

from typing import Any

import pandas as pd

from app.ingestion.mappings.mimic_iv_demo_v2_2 import VASOPRESSOR_ITEMS, VITAL_ITEMS


def verify_item_dictionary(d_items: pd.DataFrame) -> list[dict[str, Any]]:
    by_id = d_items.set_index("itemid")
    checks: list[dict[str, Any]] = []

    def check(itemid: int, label: str, unit: str | None, linksto: str) -> None:
        problems = []
        if itemid not in by_id.index:
            problems.append("item not in dictionary")
        else:
            row = by_id.loc[itemid]
            if str(row["label"]) != label:
                problems.append(f"label is {row['label']!r}, expected {label!r}")
            if str(row["linksto"]) != linksto:
                problems.append(f"linksto is {row['linksto']!r}, expected {linksto!r}")
            actual_unit = None if pd.isna(row["unitname"]) else str(row["unitname"])
            if unit is not None and actual_unit != unit:
                problems.append(f"unit is {actual_unit!r}, expected {unit!r}")
        checks.append({"itemid": itemid, "label": label, "ok": not problems, "problems": problems})

    for v in VITAL_ITEMS.values():
        check(v.itemid, v.expected_label, v.expected_unit, "chartevents")
    for m in VASOPRESSOR_ITEMS.values():
        # Dictionary unit for drugs is the *amount* unit (mg/units); rate units are checked
        # per row against the mapping's expected rate units.
        check(m.itemid, m.expected_label, None, "inputevents")
    return checks
