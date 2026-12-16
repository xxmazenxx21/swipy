# Swipe Backend

FastAPI + PostgreSQL backend for Swipe. Business context and conventions are in [CLAUDE.md](CLAUDE.md).

**Requires:** [uv](https://docs.astral.sh/uv/) and Docker.

## Run

```bash
cp .env.example .env               # first time only
docker compose up -d --wait        # PostgreSQL on localhost:5433
uv sync                            # install dependencies
uv run alembic upgrade head        # apply migrations
uv run uvicorn app.main:app --reload
```

- Health: http://localhost:8000/api/v1/health
- API docs: http://localhost:8000/docs

If port 5433 is already in use, change it in `.env` in both `POSTGRES_PORT` and `DATABASE_URL`.
