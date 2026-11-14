"""Small helpers for paginated SELECTs."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.schemas.common import PaginationParams


def count_rows(session: Session, stmt: Select[Any]) -> int:
    """Count rows of a (filtered) SELECT, ignoring ordering, eager loads and paging."""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    return session.scalar(count_stmt) or 0


def paginate_scalars[T](
    session: Session, stmt: Select[tuple[T]], params: PaginationParams
) -> tuple[Sequence[T], int]:
    total = count_rows(session, stmt)
    items = session.scalars(stmt.limit(params.page_size).offset(params.offset)).all()
    return items, total


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
