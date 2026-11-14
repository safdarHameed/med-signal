from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import SettingsDep
from app.db.session import ping_database
from app.schemas.health import HealthResponse, ReadinessResponse
from app.services import health as health_service

router = APIRouter(prefix="/health", tags=["health"])


def get_database_check() -> Callable[[], None]:
    """Overridable in tests."""
    return ping_database


@router.get("", response_model=HealthResponse, summary="Liveness check")
def liveness(settings: SettingsDep) -> HealthResponse:
    return health_service.get_liveness(settings)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness check (includes database connectivity)",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
def readiness(
    response: Response,
    database_check: Annotated[Callable[[], None], Depends(get_database_check)],
) -> ReadinessResponse:
    result = health_service.get_readiness(database_check)
    if result.status != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
