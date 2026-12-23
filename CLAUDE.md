# Delhi NCR Air Quality Alerts: Working Rules

Every evening, forecast tomorrow's PM2.5 for monitoring stations across Delhi NCR,
show it on a dashboard, and alert subscribers when the air is likely to be very poor.

Read `SPEC.md` (what to build) and `PLAN.md` (order of work) before writing code.

## How to work with me

1. Work on **one milestone at a time**, in the order in `PLAN.md`.
2. Before each milestone, list the files you will create or change, then wait for my OK.
3. After each milestone, run its "Done when" checks, show me the real output, tick the
   boxes in `PLAN.md`, then **stop and wait** for my confirmation.
4. Act as a teacher. Explain each new concept simply, with a small code example.
   I must be able to explain every part in an interview.
5. If the spec looks wrong or a check fails, tell me. Do not quietly work around it.

## Rules that must not be broken

- **Never invent a metric.** Every number in the README comes from a script in this repo.
- **Use only what was known at forecast time.** Never train on observed weather for the
  day being predicted. Use archived weather *forecasts* (SPEC section 3).
- **Always compare with persistence.** If we cannot beat it, say so.
- **Store times in UTC and convert to `Asia/Kolkata` for day boundaries.**
- **Never fill long gaps with made-up values.** Missing stays missing.
- **Do not call our output the official AQI.** It is a PM2.5 forecast and category.
- No medical advice in alerts. Link to official guidance instead.
- Every scheduled job must be safe to run twice.
- Never commit API keys, bot tokens, phone numbers, chat IDs or `.env`.
- Do not add a tool or library that is not in the spec without asking.

## Stack

Python 3.12, uv, pandas, LightGBM, MLflow, httpx, FastAPI, Pydantic v2, PostgreSQL,
SQLAlchemy, Alembic, React + Vite, Docker Compose, pytest, ruff, GitHub Actions.

I am probably on Windows. Give commands that work in PowerShell, do not use a Makefile,
and run PostgreSQL through Docker.

## Commands (create these as the milestones need them)

```
uv sync
docker compose up -d postgres
uv run python -m aqi.ingest.backfill
uv run python -m aqi.ingest.latest
uv run python -m aqi.model.backtest
uv run python -m aqi.model.train
uv run python -m aqi.jobs.daily_forecast
uv run python -m aqi.jobs.send_alerts --dry-run
uv run uvicorn aqi.api.main:app --reload
uv run pytest
uv run ruff check .
```

## Code style

- Type hints on public functions, small modules, no business logic in notebooks.
- Settings come from environment variables through `pydantic-settings`.
- Tests use saved API responses, never the live APIs.
- Commit after each working step with a clear message.
