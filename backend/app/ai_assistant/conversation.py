"""In-memory conversation sessions (never persisted to the database).

A session is bound to one context (mode + stay). It keeps only what follow-up questions
need: each question, the validated answer text and the replay time it referred to. No
retrieved evidence or provider payload is stored. Sessions expire after inactivity, are
capped in number and turns, and can be cleared at any time. A process restart clears all.

History sent to the provider is bounded (last few turns, truncated). For replay sessions
only turns asked at or before the current replay time are reused, so an answer given at
a later time can never leak into a question about an earlier moment.
"""

import secrets
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.ai_assistant.schemas import AssistantMode, SessionRead, SessionTurn
from app.core.errors import ConflictError, NotFoundError

SESSION_TTL = timedelta(minutes=30)
MAX_SESSIONS = 500
MAX_TURNS = 20
HISTORY_TURNS = 3
HISTORY_CHARS = 600


@dataclass
class Turn:
    turn: int
    question: str
    status: str
    answer: str | None
    elapsed_seconds: int | None
    created_at: datetime


@dataclass
class Session:
    session_id: str
    mode: AssistantMode
    stay_id: uuid.UUID | None
    last_used: datetime
    turns: list[Turn] = field(default_factory=list)

    def expires_at(self) -> datetime:
        return self.last_used + SESSION_TTL

    def history(self, elapsed_seconds: int | None) -> list[tuple[str, str]]:
        usable = [
            t
            for t in self.turns
            if t.answer
            and (
                self.mode != AssistantMode.REPLAY
                or (
                    t.elapsed_seconds is not None
                    and elapsed_seconds is not None
                    and t.elapsed_seconds <= elapsed_seconds
                )
            )
        ]
        return [
            (t.question[:HISTORY_CHARS], (t.answer or "")[:HISTORY_CHARS])
            for t in usable[-HISTORY_TURNS:]
        ]

    def read(self) -> SessionRead:
        return SessionRead(
            session_id=self.session_id,
            mode=self.mode,
            stay_id=self.stay_id,
            turns=[
                SessionTurn(
                    turn=t.turn,
                    question=t.question,
                    status=t.status,
                    answer=t.answer,
                    elapsed_seconds=t.elapsed_seconds,
                    created_at=t.created_at,
                )
                for t in self.turns
            ],
            expires_at=self.expires_at(),
        )


class SessionStore:
    def __init__(self) -> None:
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._lock = threading.Lock()

    def _purge(self, now: datetime) -> None:
        for sid in [s for s, v in self._sessions.items() if v.expires_at() <= now]:
            del self._sessions[sid]
        while len(self._sessions) > MAX_SESSIONS:
            self._sessions.popitem(last=False)

    def open(
        self,
        session_id: str | None,
        mode: AssistantMode,
        stay_id: uuid.UUID | None,
        now: datetime,
    ) -> Session:
        with self._lock:
            self._purge(now)
            if session_id is None:
                session = Session(secrets.token_urlsafe(24), mode, stay_id, now)
                self._sessions[session.session_id] = session
                self._purge(now)
                return session
            session_or_none = self._sessions.get(session_id)
            if session_or_none is None:
                raise NotFoundError("This conversation has expired or was cleared.")
            if (session_or_none.mode, session_or_none.stay_id) != (mode, stay_id):
                raise ConflictError(
                    "This conversation belongs to a different patient context. Clear it or "
                    "start a new conversation."
                )
            if len(session_or_none.turns) >= MAX_TURNS:
                raise ConflictError(
                    f"This conversation reached {MAX_TURNS} questions. Clear it to continue."
                )
            session_or_none.last_used = now
            self._sessions.move_to_end(session_id)
            return session_or_none

    def record(self, session: Session, turn: Turn) -> None:
        with self._lock:
            session.turns.append(turn)

    def get(self, session_id: str, now: datetime) -> Session:
        with self._lock:
            self._purge(now)
            session = self._sessions.get(session_id)
            if session is None:
                raise NotFoundError("This conversation has expired or was cleared.")
            return session

    def clear(self, session_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def __len__(self) -> int:
        return len(self._sessions)


_STORE = SessionStore()


def get_store() -> SessionStore:
    return _STORE
