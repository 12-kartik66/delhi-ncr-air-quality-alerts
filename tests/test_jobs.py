"""Needs PostgreSQL. Every test rolls back, so no data is kept."""

from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from aqi.db import get_engine
from aqi.ingest.backfill import save_readings, save_stations, save_weather
from aqi.ingest.clean import clean
from aqi.ingest.openaq import IST, Station
from aqi.ingest.weather import VARIABLES
from aqi.jobs import daily_forecast, score_yesterday
from aqi.jobs.daily_forecast import Outcome, check_coverage, target_for
from aqi.model.registry import load_current

A = Station(-1, "Test A", "Delhi", 28.0, 77.0)
B = Station(-2, "Test B", "Delhi", 28.1, 77.1)
TARGET = date(2031, 1, 10)
EVENING = datetime(2031, 1, 9, 12, 50, tzinfo=UTC)  # 18:20 in India


@pytest.fixture(scope="module")
def model():
    return load_current()


@pytest.fixture
def conn(monkeypatch):
    # The tests use a far future date, so real rows can never get in the way.
    monkeypatch.setattr("aqi.features.build.DIWALI", [date(2030, 10, 26), date(2031, 11, 14)])
    with get_engine().connect() as connection:
        save_stations(connection, [A, B])
        index = pd.date_range("2031-01-01", "2031-01-12", freq="h", tz="UTC")
        for station in (A, B):
            frame = pd.DataFrame({v: 5.0 for v in VARIABLES}, index=range(len(index)))
            save_weather(connection, frame.assign(station_id=station.id, valid_ts_utc=index))
        yield connection
        connection.rollback()


def add_readings(conn, station, end, start="2031-01-02"):
    """Hourly readings whose last hour starts one hour before `end` (Indian time)."""
    index = pd.date_range(start, end, freq="h", tz=IST, inclusive="left")
    values = 100 + 10 * np.sin(np.arange(len(index)))
    hours = pd.DataFrame({"raw_value": values, "quality_flag": None}, index=index)
    save_readings(conn, station.id, clean(hours))


def stored(conn):
    query = text("SELECT * FROM forecasts WHERE station_id < 0 ORDER BY station_id DESC")
    return conn.execute(query).all()


def statuses(outcomes):
    return [o.status for o in outcomes]


@pytest.mark.parametrize(
    ("utc", "target"),
    [
        ("2026-12-24T12:29", date(2026, 12, 24)),  # 17:59 in India: still yesterday's forecast
        ("2026-12-24T12:30", date(2026, 12, 25)),  # 18:00
        ("2026-12-24T19:00", date(2026, 12, 25)),  # 00:30 the next day: a late run
    ],
)
def test_target_day(utc, target):
    assert target_for(pd.Timestamp(utc, tz="UTC").to_pydatetime()) == target


@pytest.mark.parametrize("made", [0, 1, 4])
def test_job_fails_when_most_stations_have_no_forecast(made):
    outcomes = [Outcome(A, "saved" if i < made else "skipped", "") for i in range(10)]
    with pytest.raises(SystemExit, match=f"Only {made} of 10"):
        check_coverage(outcomes)


def test_job_succeeds_when_half_the_stations_have_one():
    # "kept" counts too: an earlier run already made that forecast.
    check_coverage([Outcome(A, s, "") for s in ["saved", "kept", "skipped", "skipped"]])


@pytest.mark.db
def test_second_run_creates_no_duplicates_and_changes_nothing(conn, model):
    for station in (A, B):
        add_readings(conn, station, "2031-01-09 18:00")
    assert statuses(daily_forecast.run(conn, model, EVENING, [A, B])) == ["saved", "saved"]
    first = stored(conn)
    later = datetime(2031, 1, 9, 17, 40, tzinfo=UTC)
    assert statuses(daily_forecast.run(conn, model, later, [A, B])) == ["kept", "kept"]
    assert stored(conn) == first
    assert [(r.target_date, r.stale) for r in first] == [(TARGET, False)] * 2
    assert first[0].data_cutoff.isoformat() == "2031-01-09T12:30:00+00:00"


@pytest.mark.db
def test_a_late_run_ignores_readings_after_18_00(conn, model):
    add_readings(conn, A, "2031-01-09 18:00")
    daily_forecast.run(conn, model, EVENING, [A])
    on_time = stored(conn)[0]
    conn.execute(text("DELETE FROM forecasts WHERE station_id < 0"))
    late = pd.date_range("2031-01-09 18:00", periods=5, freq="h", tz=IST)
    extra = pd.DataFrame({"raw_value": 600.0 + np.arange(5), "quality_flag": None}, index=late)
    save_readings(conn, A.id, clean(extra))
    daily_forecast.run(conn, model, datetime(2031, 1, 9, 18, 0, tzinfo=UTC), [A])
    assert stored(conn)[0].p50 == on_time.p50


@pytest.mark.db
def test_old_readings_make_it_stale_until_fresh_ones_arrive(conn, model):
    add_readings(conn, A, "2031-01-09 11:00")  # 7 hours before the cutoff
    daily_forecast.run(conn, model, EVENING, [A])
    assert stored(conn)[0].stale
    add_readings(conn, A, "2031-01-09 18:00")
    assert statuses(daily_forecast.run(conn, model, EVENING, [A])) == ["saved"]
    assert not stored(conn)[0].stale


@pytest.mark.db
def test_six_hours_old_is_still_fresh(conn, model):
    add_readings(conn, A, "2031-01-09 12:00")
    daily_forecast.run(conn, model, EVENING, [A])
    assert not stored(conn)[0].stale


@pytest.mark.db
def test_too_little_data_gives_no_forecast_instead_of_a_guess(conn, model):
    add_readings(conn, A, "2031-01-09 18:00")
    add_readings(conn, B, "2031-01-09 02:00")  # only 8 of the last 24 hours
    assert statuses(daily_forecast.run(conn, model, EVENING, [A, B])) == ["saved", "skipped"]
    assert len(stored(conn)) == 1


@pytest.mark.db
def test_no_weather_gives_no_forecast(conn, model):
    add_readings(conn, A, "2031-01-09 18:00")
    conn.execute(text("DELETE FROM weather_forecasts WHERE station_id < 0"))
    assert statuses(daily_forecast.run(conn, model, EVENING, [A])) == ["skipped"]


@pytest.mark.db
def test_scoring_waits_for_the_day_to_end_and_can_run_twice(conn, model):
    add_readings(conn, A, "2031-01-09 18:00")
    daily_forecast.run(conn, model, EVENING, [A])
    add_readings(conn, A, "2031-01-10 20:00")
    assert score_yesterday.run(conn, datetime(2031, 1, 10, 15, 0, tzinfo=UTC)) == 0
    assert stored(conn)[0].actual is None
    next_evening = datetime(2031, 1, 11, 12, 50, tzinfo=UTC)
    assert score_yesterday.run(conn, next_evening) == 1
    assert stored(conn)[0].actual == pytest.approx(100, abs=5)
    assert score_yesterday.run(conn, next_evening) == 0
