from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ComponentStatus = Literal["ok", "unavailable"]


class HealthResponse(BaseModel):
    """Liveness: the API process is up and serving requests."""

    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str
    timestamp: datetime


class ComponentCheck(BaseModel):
    status: ComponentStatus
    latency_ms: float | None = Field(default=None, description="Check round-trip time.")
    detail: str | None = None


class ReadinessResponse(BaseModel):
    """Readiness: the API and its dependencies can serve traffic."""

    status: Literal["ready", "not_ready"]
    checks: dict[str, ComponentCheck]
    timestamp: datetime
