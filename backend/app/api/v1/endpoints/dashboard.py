from fastapi import APIRouter

from app.api.deps import DbSession, SettingsDep
from app.schemas.dashboard import DashboardOverview
from app.services import dashboard as dashboard_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get(
    "/overview",
    response_model=DashboardOverview,
    summary="Overview dashboard data in a single consistent response",
)
def get_overview(db: DbSession, settings: SettingsDep) -> DashboardOverview:
    return dashboard_service.build_overview(db, settings)
