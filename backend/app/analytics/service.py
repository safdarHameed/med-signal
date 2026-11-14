"""Entry points used by the API (one function per endpoint)."""

from datetime import datetime

from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import Session

from app.analytics.alerts import build_alerts
from app.analytics.common import Frame, build_frame
from app.analytics.evaluation import build_evaluation
from app.analytics.overview import build_overview
from app.analytics.quality import build_quality
from app.analytics.schemas import (
    AlertAnalytics,
    DataOverview,
    EvaluationSummary,
    QualityAnalytics,
    SourceInventory,
    SourceInventoryItem,
)
from app.analytics.scope import (
    ALLOWED_WINDOWS,
    DEFAULT_WINDOW,
    SOURCE_META,
    AnalyticsSource,
    AnalyticsWindow,
    resolve_scope,
)
from app.analytics.study import is_cached
from app.models import IcuStay, Observation
from app.models.enums import SourceDataset


def _frame(
    session: Session,
    source: AnalyticsSource,
    window: AnalyticsWindow | None,
    now: datetime,
    as_of: datetime | None,
) -> Frame:
    return build_frame(session, resolve_scope(source, window, now, as_of))


def overview(
    session: Session,
    source: AnalyticsSource,
    window: AnalyticsWindow | None,
    now: datetime,
    as_of: datetime | None = None,
) -> DataOverview:
    return build_overview(session, _frame(session, source, window, now, as_of))


def quality(
    session: Session,
    source: AnalyticsSource,
    window: AnalyticsWindow | None,
    now: datetime,
    as_of: datetime | None = None,
) -> QualityAnalytics:
    return build_quality(session, _frame(session, source, window, now, as_of))


def alerts(
    session: Session,
    source: AnalyticsSource,
    window: AnalyticsWindow | None,
    now: datetime,
    as_of: datetime | None = None,
) -> AlertAnalytics:
    return build_alerts(session, _frame(session, source, window, now, as_of))


def evaluation(
    session: Session,
    source: AnalyticsSource,
    window: AnalyticsWindow | None,
    now: datetime,
    as_of: datetime | None = None,
) -> EvaluationSummary:
    frame = _frame(session, source, window, now, as_of)
    return build_evaluation(
        build_overview(session, frame), build_quality(session, frame), build_alerts(session, frame)
    )


def inventory(session: Session, now: datetime) -> SourceInventory:
    stays = {
        ds: (int(p), int(n), int(done))
        for ds, p, n, done in session.execute(
            select(
                IcuStay.source_dataset,
                func.count(distinct(IcuStay.patient_id)),
                func.count(),
                func.count(case((IcuStay.discharge_time.is_not(None), 1))),
            ).group_by(IcuStay.source_dataset)
        ).tuples()
    }
    observations = {
        ds: int(n)
        for ds, n in session.execute(
            select(Observation.source_dataset, func.count()).group_by(Observation.source_dataset)
        ).tuples()
    }
    items = []
    for ds in SourceDataset:
        patients, n_stays, done = stays.get(ds, (0, 0, 0))
        n_obs = observations.get(ds, 0)
        if ds == SourceDataset.UNSPECIFIED and not (n_stays or n_obs):
            continue
        analysed = ds.value in {s.value for s in AnalyticsSource}
        source = AnalyticsSource(ds.value) if analysed else None
        meta = SOURCE_META[ds]
        items.append(
            SourceInventoryItem(
                source=ds,
                label=meta["label"],
                description=meta["kind"],
                simulated=meta["simulated"],
                analysed=analysed,
                patients=patients,
                stays=n_stays,
                completed_stays=done,
                active_stays=n_stays - done,
                observations=n_obs,
                windows=list(ALLOWED_WINDOWS[source]) if source else [],
                default_window=DEFAULT_WINDOW[source] if source else None,
                precomputed=is_cached(session, ds)
                if source == AnalyticsSource.MIMIC_IV_DEMO
                else None,
            )
        )
    return SourceInventory(generated_at=now, sources=items)
