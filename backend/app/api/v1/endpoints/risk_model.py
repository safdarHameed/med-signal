"""Clinical risk model status (no model exists; no scores are produced)."""

from fastapi import APIRouter

from app.risk_prediction.status import RiskModelStatus, get_status

router = APIRouter(prefix="/risk-model", tags=["risk-model"])


@router.get("/status", response_model=RiskModelStatus, summary="Clinical prediction model status")
def risk_model_status() -> RiskModelStatus:
    return get_status()
