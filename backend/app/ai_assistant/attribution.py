"""Source attribution: map validated references back to evidence items.

The model only ever sees short references (O1, A2 ...). The server owns the mapping to
MedSignal entities (``EvidenceItem.link``), so a reference in an answer can only point to
evidence that was actually retrieved; links are never taken from model output.
"""

from app.ai_assistant.context import BuiltContext
from app.ai_assistant.schemas import EvidenceItem

MAX_EVIDENCE = 80


def attach(ctx: BuiltContext, cited: set[str]) -> list[EvidenceItem]:
    """All retrieved evidence (bounded), cited items first, each flagged ``cited``."""
    items = [i.model_copy(update={"cited": i.ref in cited}) for i in ctx.items]
    items.sort(key=lambda i: not i.cited)  # stable: keeps context order within groups
    return items[:MAX_EVIDENCE]
