"""Descriptive analytics & system evaluation (one source at a time; never clinical
validation). See docs/ANALYTICS_EVALUATION_GUIDE.md."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.analytics import service
from app.analytics.schemas import (
    AlertAnalytics,
    DataOverview,
    EvaluationSummary,
    QualityAnalytics,
    SourceInventory,
)
from app.analytics.scope import AnalyticsSource, AnalyticsWindow
from app.api.deps import DbSession

router = APIRouter(prefix="/analytics", tags=["analytics"])

Source = Annotated[
    AnalyticsSource,
    Query(description="Data source to analyse. Sources are never combined."),
]
Window = Annotated[
    AnalyticsWindow | None,
    Query(
        description="MIMIC_IV_DEMO: replay horizon since admission (6h, 24h, 72h, 7d, full; "
        "default full). VIRTUAL_HOSPITAL: wall-clock window ending now (1h, 6h, 24h, 72h, "
        "7d; default 24h)."
    ),
]


AsOf = Annotated[
    datetime | None,
    Query(
        description="Optional snapshot instant (timezone-aware, within the last hour). Use the "
        "same value for every request of one page so all figures share one time boundary; "
        "default: now."
    ),
]


def _now() -> datetime:
    return datetime.now(UTC)


@router.get("/sources", response_model=SourceInventory, summary="Data sources, listed separately")
def get_sources(db: DbSession) -> SourceInventory:
    return service.inventory(db, _now())


@router.get("/overview", response_model=DataOverview, summary="What data MedSignal received")
def get_overview(
    db: DbSession, source: Source, window: Window = None, as_of: AsOf = None
) -> DataOverview:
    return service.overview(db, source, window, _now(), as_of)


@router.get(
    "/data-quality",
    response_model=QualityAnalytics,
    summary="Data-quality engine results aggregated over hourly checkpoints",
)
def get_quality(
    db: DbSession, source: Source, window: Window = None, as_of: AsOf = None
) -> QualityAnalytics:
    return service.quality(db, source, window, _now(), as_of)


@router.get(
    "/alerts", response_model=AlertAnalytics, summary="Experimental alert activity and burden"
)
def get_alerts(
    db: DbSession, source: Source, window: Window = None, as_of: AsOf = None
) -> AlertAnalytics:
    return service.alerts(db, source, window, _now(), as_of)


@router.get(
    "/evaluation",
    response_model=EvaluationSummary,
    summary="Traceable summary of system behaviour and of what cannot be measured",
)
def get_evaluation(
    db: DbSession, source: Source, window: Window = None, as_of: AsOf = None
) -> EvaluationSummary:
    return service.evaluation(db, source, window, _now(), as_of)
