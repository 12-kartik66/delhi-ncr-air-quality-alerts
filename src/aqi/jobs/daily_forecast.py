"""Forecast PM2.5 for the next day and store it.

Run with: uv run python -m aqi.jobs.daily_forecast
Safe to run twice: a good forecast is never replaced. Only a stale one is, if fresher
readings have arrived since.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import Connection, text

from aqi.db import get_engine
from aqi.features.build import WEATHER, build_table
from aqi.ingest.openaq import IST, STATIONS, Station
from aqi.model.data import CUTOFF_HOUR, cutoff_for, known_at, load_hours, load_weather
from aqi.model.registry import LiveModel, load_current

STALE_HOURS = 6
HISTORY_DAYS = 10

SAVE = text(
    """
    INSERT INTO forecasts (station_id, target_date, model_version, p10, p50, p90,
                           stale, issued_at, data_cutoff)
    VALUES (:station_id, :target_date, :model_version, :p10, :p50, :p90,
            :stale, :issued_at, :data_cutoff)
    ON CONFLICT (station_id, target_date, model_version) DO UPDATE
    SET p10 = EXCLUDED.p10, p50 = EXCLUDED.p50, p90 = EXCLUDED.p90, stale = EXCLUDED.stale,
        issued_at = EXCLUDED.issued_at, data_cutoff = EXCLUDED.data_cutoff
    WHERE forecasts.stale AND NOT EXCLUDED.stale
    """
)


@dataclass(frozen=True)
class Outcome:
    station: Station
    status: str  # "saved", "kept" or "skipped"
    detail: str


def target_for(now: datetime) -> date:
    """The day to forecast: the one after the most recent 18:00 in India.

    A run that starts late, even after midnight, still forecasts the day it was meant for,
    from the same 18:00 data. Days that are already over are never forecast.
    """
    local = pd.Timestamp(now).tz_convert(IST)
    return (local - pd.Timedelta(hours=CUTOFF_HOUR)).date() + timedelta(days=1)


def reading_age(hours: pd.DataFrame, cutoff: pd.Timestamp) -> float:
    """Hours between the end of the last valid reading and the cutoff."""
    known = known_at(hours, cutoff, 24 * HISTORY_DAYS).dropna()
    if known.empty:
        return float("inf")
    return (cutoff - known.index[-1]) / pd.Timedelta(hours=1) - 1


def run(
    conn: Connection, model: LiveModel, now: datetime, stations: Sequence[Station] = STATIONS
) -> list[Outcome]:
    target = target_for(now)
    cutoff = cutoff_for(target)
    since = (cutoff - pd.Timedelta(days=HISTORY_DAYS)).to_pydatetime()
    ids = {s.id for s in stations}
    hours = {i: h for i, h in load_hours(conn, since).items() if i in ids}
    if not hours:
        return [Outcome(s, "skipped", "no recent readings") for s in stations]

    table = build_table(hours, load_weather(conn, since), [target])
    table = table.join(model.forecast(table)).set_index("station_id")
    outcomes = []
    for station in stations:
        if station.id not in hours:
            outcomes.append(Outcome(station, "skipped", "no recent readings"))
            continue
        row = table.loc[station.id]
        age = reading_age(hours[station.id], cutoff)
        if pd.isna(row["mean_24h"]):
            detail = f"fewer than 16 valid hours, newest is {age:.0f} hours before 18:00"
            outcomes.append(Outcome(station, "skipped", detail))
            continue
        if row[WEATHER].isna().any():
            outcomes.append(Outcome(station, "skipped", "no weather forecast"))
            continue
        stale = age > STALE_HOURS
        result = conn.execute(
            SAVE,
            {
                "station_id": station.id,
                "target_date": target,
                "model_version": model.name,
                **{q: float(row[q]) for q in ("p10", "p50", "p90")},
                "stale": stale,
                "issued_at": now,
                "data_cutoff": cutoff.to_pydatetime(),
            },
        )
        detail = f"{row['p50']:.0f} µg/m³, range {row['p10']:.0f}-{row['p90']:.0f}"
        detail += ", STALE" if stale else ""
        outcomes.append(Outcome(station, "saved" if result.rowcount else "kept", detail))
    return outcomes


def check_coverage(outcomes: Sequence[Outcome]) -> None:
    """Fail when fewer than half of the stations have a forecast.

    Skipping stations is correct when a feed is down, but it must not look like success.
    Call this after saving, so the forecasts that were made are kept.
    """
    made = sum(o.status != "skipped" for o in outcomes)
    if made < len(outcomes) / 2:
        raise SystemExit(f"Only {made} of {len(outcomes)} stations have a forecast")


def main() -> None:
    now = datetime.now(UTC)
    model = load_current()
    print(f"Forecast for {target_for(now)}, model {model.name}")
    with get_engine().begin() as conn:
        outcomes = run(conn, model, now)
    for o in outcomes:
        print(f"  {o.station.name}, {o.station.city}: {o.status} ({o.detail})")
    check_coverage(outcomes)


if __name__ == "__main__":
    main()
