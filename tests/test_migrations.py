"""Checks on the real PostgreSQL schema.

Run `uv run alembic upgrade head` first. Every test rolls back, so no data is kept.
"""

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from aqi.db import get_engine

pytestmark = pytest.mark.db


@pytest.fixture
def conn():
    with get_engine().connect() as connection:
        yield connection
        connection.rollback()


@pytest.fixture
def station(conn):
    conn.execute(
        text("INSERT INTO stations (id, name, city, lat, lon) VALUES (-1, 'Test', 'Delhi', 28, 77)")
    )


def test_all_tables_exist(conn):
    expected = {
        "stations", "readings", "weather_forecasts", "forecasts", "subscribers", "alerts",
    }  # fmt: skip
    assert expected <= set(inspect(conn).get_table_names())


def test_session_uses_utc(conn):
    assert conn.scalar(text("SHOW timezone")).upper() == "UTC"


def test_same_reading_cannot_be_stored_twice(conn, station):
    insert = text(
        "INSERT INTO readings (station_id, ts_utc, pm25) VALUES (-1, '2026-01-01T00:00Z', 90)"
    )
    conn.execute(insert)
    with pytest.raises(IntegrityError):
        conn.execute(insert)


def test_same_alert_cannot_be_stored_twice(conn, station):
    subscriber_id = conn.scalar(
        text(
            "INSERT INTO subscribers (channel, address, station_id, level)"
            " VALUES ('telegram', 'test', -1, 'likely') RETURNING id"
        )
    )
    insert = text(
        "INSERT INTO alerts (subscriber_id, station_id, target_date) VALUES (:id, -1, '2026-01-01')"
    )
    conn.execute(insert, {"id": subscriber_id})
    with pytest.raises(IntegrityError):
        conn.execute(insert, {"id": subscriber_id})
