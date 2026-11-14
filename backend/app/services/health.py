"""System health checks (kept out of route handlers so they are testable)."""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime

from app.core.config import Settings
from app.schemas.health import ComponentCheck, HealthResponse, ReadinessResponse

logger = logging.getLogger(__name__)


def get_liveness(settings: Settings) -> HealthResponse:
    return HealthResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
    )


def check_component(check: Callable[[], None], *, name: str) -> ComponentCheck:
    start = time.perf_counter()
    try:
        check()
    except Exception as exc:
        logger.warning(
            "Health check failed", extra={"component": name, "error": type(exc).__name__}
        )
        return ComponentCheck(status="unavailable", detail=f"{name} is unreachable.")
    return ComponentCheck(status="ok", latency_ms=round((time.perf_counter() - start) * 1000, 2))


def get_readiness(database_check: Callable[[], None]) -> ReadinessResponse:
    checks = {"database": check_component(database_check, name="database")}
    ready = all(c.status == "ok" for c in checks.values())
    return ReadinessResponse(
        status="ready" if ready else "not_ready",
        checks=checks,
        timestamp=datetime.now(UTC),
    )
