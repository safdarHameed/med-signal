"""AI assistant endpoints (read-only; see docs/AI_ASSISTANT_GUIDE.md)."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, status

from app.ai_assistant import service
from app.ai_assistant.config import ProviderConfig, resolve_provider
from app.ai_assistant.conversation import SessionStore, get_store
from app.ai_assistant.schemas import AskRequest, AssistantAnswer, AssistantStatus, SessionRead
from app.api.deps import DbSession, SettingsDep
from app.api.responses import NOT_FOUND
from app.core.errors import NotFoundError

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_provider_config(settings: SettingsDep) -> ProviderConfig:
    return resolve_provider(settings)


ProviderDep = Annotated[ProviderConfig, Depends(get_provider_config)]
StoreDep = Annotated[SessionStore, Depends(get_store)]
SessionId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{16,64}$")]


@router.get("/status", response_model=AssistantStatus, summary="Assistant availability")
def assistant_status(config: ProviderDep) -> AssistantStatus:
    return service.status(config)


@router.post(
    "/ask",
    response_model=AssistantAnswer,
    summary="Ask a question about MedSignal data (read-only, evidence-linked)",
    responses={**NOT_FOUND, 409: {"description": "Session context mismatch or full."}},
)
def ask(body: AskRequest, db: DbSession, config: ProviderDep, store: StoreDep) -> AssistantAnswer:
    return service.ask(db, body, config=config, store=store)


@router.get(
    "/sessions/{session_id}",
    response_model=SessionRead,
    summary="Active conversation (questions and validated answer text only)",
    responses=NOT_FOUND,
)
def get_session(session_id: SessionId, store: StoreDep) -> SessionRead:
    return store.get(session_id, datetime.now(UTC)).read()


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear a conversation",
    responses=NOT_FOUND,
)
def clear_session(session_id: SessionId, store: StoreDep) -> None:
    if not store.clear(session_id):
        raise NotFoundError("This conversation has expired or was already cleared.")
