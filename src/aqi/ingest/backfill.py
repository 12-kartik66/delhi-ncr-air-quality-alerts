"""Load stations, past readings and archived weather forecasts into PostgreSQL.

Run with: uv run python -m aqi.ingest.backfill
Safe to run twice: existing rows are updated, never duplicated.
"""

import json
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import Connection, text

from aqi.db import get_engine
from aqi.ingest import openaq, weather
from aqi.ingest.clean import clean, hourly_raw

START = date(2025, 3, 1)


def upsert(
    conn: Connection, table: str, columns: list[str], keys: list[str], rows: Iterable[tuple]
) -> None:
    """Insert rows, or update them if the key already exists.

    COPY into a temporary table is much faster than one INSERT per row. Table and column
    names come only from this file, never from user input.
    """
    names = ", ".join(columns)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c not in keys)
    with conn.connection.cursor() as cur:
        cur.execute(
            f"CREATE TEMP TABLE incoming ON COMMIT DROP AS SELECT {names} FROM {table} LIMIT 0"
        )
        with cur.copy(f"COPY incoming ({names}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
        cur.execute(
            f"INSERT INTO {table} ({names}) SELECT {names} FROM incoming"
            f" ON CONFLICT ({', '.join(keys)}) DO UPDATE SET {updates}"
        )
        cur.execute("DROP TABLE incoming")


def none_if_nan(value: float) -> float | None:
    return None if pd.isna(value) else float(value)


def save_stations(conn: Connection, stations: Iterable[openaq.Station]) -> None:
    rows = [(s.id, s.name, s.city, s.lat, s.lon) for s in stations]
    upsert(conn, "stations", ["id", "name", "city", "lat", "lon"], ["id"], rows)


def save_readings(conn: Connection, station_id: int, hours: pd.DataFrame) -> None:
    rows = (
        (
            station_id,
            ts.to_pydatetime(),
            none_if_nan(r.pm25),
            float(r.raw_value),
            None if pd.isna(r.quality_flag) else r.quality_flag,
        )
        for ts, r in zip(hours.index.tz_convert("UTC"), hours.itertuples(), strict=True)
    )
    columns = ["station_id", "ts_utc", "pm25", "raw_value", "quality_flag"]
    upsert(conn, "readings", columns, ["station_id", "ts_utc"], rows)


def save_weather(conn: Connection, frame: pd.DataFrame) -> None:
    rows = (
        (
            r.station_id,
            r.valid_ts_utc.to_pydatetime(),
            weather.LEAD_DAYS,
            json.dumps({v: none_if_nan(getattr(r, v)) for v in weather.VARIABLES}),
        )
        for r in frame.itertuples()
    )
    keys = ["station_id", "valid_ts_utc", "lead_days"]
    upsert(conn, "weather_forecasts", [*keys, "values"], keys, rows)


def main() -> None:
    ids = [s.id for s in openaq.STATIONS]
    with openaq.make_client() as client:
        files = openaq.list_files(client, ids, START)
        new = openaq.download(client, [k for keys in files.values() for k in keys])
    print(f"Archive: {sum(map(len, files.values()))} files, {new} newly downloaded", flush=True)

    # India's 1 March starts at 18:30 UTC on 28 February, so begin one UTC day early.
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    forecasts = weather.load_history(openaq.STATIONS, START - timedelta(days=1), yesterday)

    first_hour = pd.Timestamp(START, tz=openaq.IST)
    # One transaction: either everything is saved or nothing is.
    with get_engine().begin() as conn:
        save_stations(conn, openaq.STATIONS)
        for station_id in ids:
            hours = clean(hourly_raw(openaq.read_station(files[station_id])))
            save_readings(conn, station_id, hours[hours.index >= first_hour])
        save_weather(conn, forecasts)

    with get_engine().connect() as conn:
        for table in ("stations", "readings", "weather_forecasts"):
            print(f"{table}: {conn.scalar(text(f'SELECT count(*) FROM {table}'))} rows")
        flags = conn.execute(
            text(
                "SELECT coalesce(quality_flag, 'ok'), count(*) FROM readings GROUP BY 1 ORDER BY 1"
            )
        )
        print("Hours by quality flag:", {flag: count for flag, count in flags})


if __name__ == "__main__":
    main()
