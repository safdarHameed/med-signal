"""Transparent software review priority (NOT clinical triage).

* Clinical observation alerts: the priority configured on the rule (config.py), unchanged
  by data quality: poor data never downgrades a possible concern; the evidence state
  states the uncertainty instead.
* Data-verification alerts: MEDIUM when the underlying finding is a FAIL, otherwise LOW.
  Never HIGH.
* Neither the data-quality reliability index nor any model score is used. CRITICAL is
  never assigned by the engine (it exists only on legacy seeded alerts).
"""

from app.models.enums import AlertCategory, AlertPriority

PRIORITY_RANK = {
    AlertPriority.CRITICAL: 0,
    AlertPriority.HIGH: 1,
    AlertPriority.MEDIUM: 2,
    AlertPriority.LOW: 3,
}
# Clinical before verification at equal priority (a sorting convention only).
CATEGORY_RANK = {AlertCategory.CLINICAL_OBSERVATION: 0, AlertCategory.DATA_VERIFICATION: 1}

ENGINE_PRIORITIES = frozenset({AlertPriority.HIGH, AlertPriority.MEDIUM, AlertPriority.LOW})


def review_order(priority: AlertPriority, category: AlertCategory | None) -> tuple[int, int]:
    return PRIORITY_RANK[priority], CATEGORY_RANK.get(category, 2) if category else 2
