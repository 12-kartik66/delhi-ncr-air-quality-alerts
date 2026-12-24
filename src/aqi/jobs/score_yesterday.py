"""Write what really happened next to past forecasts.

Run with: uv run python -m aqi.jobs.score_yesterday
Safe to run twice. It checks the last 10 days, because readings can arrive late.
"""

from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import Connection, text

from aqi.db import get_engine
from aqi.ingest.clean import daily_average
from aqi.ingest.openaq import IST

DAYS = 10


def real_averages(conn: Connection, first: date, today: date) -> dict[tuple[int, date], float]:
    """Daily averages from `first` up to yesterday. Days with too few hours are left out."""
    query = text(
        "SELECT station_id, ts_utc, pm25 FROM readings"
        " WHERE ts_utc >= :start AND ts_utc < :end ORDER BY 1, 2"
    )
    start, end = (pd.Timestamp(d, tz=IST).to_pydatetime() for d in (first, today))
    frame = pd.read_sql(query, conn, params={"start": start, "end": end})
    frame["ts_utc"] = pd.to_datetime(frame["ts_utc"], utc=True)
    return {
        (int(station_id), day): float(value)
        for station_id, group in frame.groupby("station_id")
        for day, value in daily_average(group.set_index("ts_utc")["pm25"]).dropna().items()
    }


def run(conn: Connection, now: datetime) -> int:
    """Fill in or correct real values. Returns how many forecasts changed."""
    today = pd.Timestamp(now).tz_convert(IST).date()
    update = text(
        "UPDATE forecasts SET actual = :actual WHERE station_id = :station_id"
        " AND target_date = :day AND actual IS DISTINCT FROM :actual"
    )
    changed = 0
    averages = real_averages(conn, today - timedelta(days=DAYS), today)
    for (station_id, day), actual in averages.items():
        values = {"station_id": station_id, "day": day, "actual": actual}
        changed += conn.execute(update, values).rowcount
    return changed


def main() -> None:
    with get_engine().begin() as conn:
        changed = run(conn, datetime.now(UTC))
        waiting = conn.scalar(
            text("SELECT count(*) FROM forecasts WHERE actual IS NULL AND target_date < :today"),
            {"today": pd.Timestamp.now(tz=IST).date()},
        )
    print(f"Real values added or corrected: {changed}. Past forecasts without one: {waiting}")


if __name__ == "__main__":
    main()
