"""Needs PostgreSQL. Every test rolls back, so no data is kept."""

import pandas as pd
import pytest
from sqlalchemy import text

from aqi.db import get_engine
from aqi.ingest.backfill import save_readings, save_stations, save_weather
from aqi.ingest.clean import clean
from aqi.ingest.openaq import IST, Station
from aqi.ingest.weather import VARIABLES

pytestmark = pytest.mark.db
TEST = Station(-1, "Test", "Delhi", 28.0, 77.0)


@pytest.fixture
def conn():
    with get_engine().connect() as connection:
        yield connection
        connection.rollback()


def test_saving_twice_keeps_one_row_and_the_newest_value(conn):
    save_stations(conn, [TEST])
    index = pd.date_range("2026-01-01", periods=2, freq="h", tz=IST)
    for value in (50.0, 60.0):
        hours = pd.DataFrame({"raw_value": [value, 0.0], "quality_flag": [None, "not_positive"]})
        save_readings(conn, TEST.id, clean(hours.set_index(index)))
    rows = conn.execute(
        text("SELECT ts_utc, pm25, quality_flag FROM readings WHERE station_id = -1 ORDER BY 1")
    ).all()
    assert [(r.pm25, r.quality_flag) for r in rows] == [(60, None), (None, "not_positive")]
    # Midnight in India is stored as 18:30 UTC on the day before.
    assert rows[0].ts_utc.isoformat() == "2025-12-31T18:30:00+00:00"


def test_weather_saved_twice_keeps_one_row(conn):
    save_stations(conn, [TEST])
    frame = pd.DataFrame(
        {
            "station_id": [-1],
            "valid_ts_utc": pd.to_datetime(["2026-01-01T00:00Z"]),
            **{v: [1.5] for v in VARIABLES},
        }
    )
    save_weather(conn, frame)
    save_weather(conn, frame)
    rows = conn.execute(
        text("SELECT lead_days, values FROM weather_forecasts WHERE station_id = -1")
    ).all()
    assert rows == [(2, dict.fromkeys(VARIABLES, 1.5))]
