# Delhi NCR Air Quality Alerts

Forecasts tomorrow's average PM2.5 for monitoring stations across Delhi NCR and alerts
subscribers when the air is likely to be very poor.

**Status:** in development. There are no results yet.

This is a PM2.5 forecast and category, not the official AQI.

## Run locally (PowerShell)

Needs [uv](https://docs.astral.sh/uv/) and Docker Desktop.

```powershell
Copy-Item .env.example .env
uv sync
docker compose up -d --wait postgres
uv run alembic upgrade head
uv run pytest
```

Without a database, run `uv run pytest -m "not db"`.
