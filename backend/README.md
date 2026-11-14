# MedSignal Backend

FastAPI modular monolith for MedSignal. See the root [README](../README.md) for setup
and [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) for module responsibilities.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
pytest && ruff check . && mypy app
```
