"""Load readings, and answer one question safely: what was known at 18:00?"""

from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import Connection, text

from aqi.ingest.clean import STUCK_HOURS, clean, daily_average
from aqi.ingest.openaq import IST
from aqi.ingest.weather import LEAD_DAYS, VARIABLES

CUTOFF_HOUR = 18

# These rules judge an hour on its own. "spike" and "stuck" also look at later hours, so
# their stored flags must not be used when building a forecast.
SINGLE_HOUR_FLAGS = ["not_positive", "too_high"]


LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)


def load_hours(conn: Connection, since: datetime = LONG_AGO) -> dict[int, pd.DataFrame]:
    """Hourly readings per station, indexed by hour start in Indian time."""
    query = text(
        "SELECT station_id, ts_utc, raw_value, quality_flag FROM readings"
        " WHERE ts_utc >= :since ORDER BY 1, 2"
    )
    frame = pd.read_sql(query, conn, params={"since": since})
    frame["hour_start"] = pd.to_datetime(frame["ts_utc"], utc=True).dt.tz_convert(IST)
    frame["quality_flag"] = frame["quality_flag"].where(
        frame["quality_flag"].isin(SINGLE_HOUR_FLAGS), None
    )
    return {
        int(station_id): group.set_index("hour_start")[["raw_value", "quality_flag"]]
        for station_id, group in frame.groupby("station_id")
    }


def load_weather(conn: Connection, since: datetime = LONG_AGO) -> pd.DataFrame:
    """Archived forecasts, one row per station and hour. Only the leak-free lead time."""
    columns = ", ".join(f"(values->>'{v}')::float AS {v}" for v in VARIABLES)
    query = text(
        f"SELECT station_id, valid_ts_utc, {columns} FROM weather_forecasts"
        " WHERE lead_days = :lead AND valid_ts_utc >= :since"
    )
    frame = pd.read_sql(query, conn, params={"lead": LEAD_DAYS, "since": since})
    frame["valid_ts_utc"] = pd.to_datetime(frame["valid_ts_utc"], utc=True)
    return frame


def cutoff_for(target: date) -> pd.Timestamp:
    """18:00 in India on the day before the target day."""
    return pd.Timestamp(target - timedelta(days=1), tz=IST) + pd.Timedelta(hours=CUTOFF_HOUR)


def known_at(hours: pd.DataFrame, cutoff: pd.Timestamp, lookback_hours: int) -> pd.Series:
    """Cleaned PM2.5 for the hours that had finished by the cutoff.

    Later hours are removed BEFORE cleaning, so no cleaning rule can see the future.
    """
    start = cutoff - pd.Timedelta(hours=lookback_hours)
    # A few extra hours let the stuck and spike rules judge the first hours properly.
    first = hours.index.searchsorted(start - pd.Timedelta(hours=STUCK_HOURS))
    last = hours.index.searchsorted(cutoff)  # the hour starting at the cutoff is excluded
    pm25 = clean(hours.iloc[first:last])["pm25"]
    return pm25[pm25.index >= start]


def daily_targets(hours: pd.DataFrame) -> pd.Series:
    """What really happened: the daily averages we try to predict."""
    return daily_average(clean(hours)["pm25"])
