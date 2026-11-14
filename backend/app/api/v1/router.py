"""Aggregates all /api/v1 routers. Add new feature routers here."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    alerts,
    analytics,
    assistant,
    dashboard,
    health,
    patients,
    replay,
    risk_model,
    stays,
    virtual_hospital,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(patients.router)
api_router.include_router(stays.router)
api_router.include_router(alerts.router)
api_router.include_router(dashboard.router)
api_router.include_router(replay.router)
api_router.include_router(virtual_hospital.router)
api_router.include_router(risk_model.router)
api_router.include_router(assistant.router)
api_router.include_router(analytics.router)
