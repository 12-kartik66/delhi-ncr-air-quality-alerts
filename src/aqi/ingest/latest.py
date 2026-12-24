"""Fetch the newest readings and weather forecasts.

Run with: uv run python -m aqi.ingest.latest
Safe to run twice. It always reloads the last 10 days, so late readings and missed runs
are caught up automatically, and an empty database fills itself.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pandas as pd

from aqi.config import get_settings
from aqi.db import get_engine
from aqi.ingest import weather
from aqi.ingest.backfill import save_readings, save_stations, save_weather
from aqi.ingest.clean import STUCK_HOURS, clean, hourly_raw
from aqi.ingest.openaq import STATIONS, Station, fetch

API_URL = "https://api.openaq.org/v3"
PM25 = 2  # OpenAQ's ID for PM2.5
DAYS = 10
PAGE = 1000


def make_client() -> httpx.Client:
    key = get_settings().openaq_api_key
    if key is None or not key.get_secret_value():
        raise SystemExit("OPENAQ_API_KEY is not set")
    return httpx.Client(timeout=20, headers={"X-API-Key": key.get_secret_value()})


def pm25_sensors(location: dict) -> list[int]:
    sensors = location["results"][0]["sensors"]
    return [s["id"] for s in sensors if s["parameter"]["id"] == PM25]


def parse_measurements(results: list[dict]) -> pd.DataFrame:
    """Same columns as the archive reader: `period_end` (UTC) and `raw_value`."""
    rows = [(r["period"]["datetimeTo"]["utc"], r["value"]) for r in results]
    frame = pd.DataFrame(rows, columns=["period_end", "raw_value"])
    frame["period_end"] = pd.to_datetime(frame["period_end"], utc=True)
    frame["raw_value"] = pd.to_numeric(frame["raw_value"], errors="coerce")
    return frame


def fetch_station(client: httpx.Client, station: Station, since: datetime) -> pd.DataFrame:
    """All PM2.5 readings of one station since a moment in time."""
    # Look the sensor up every time: OpenAQ gives a station a new sensor ID now and then.
    location = json.loads(fetch(client, f"{API_URL}/locations/{station.id}"))
    results: list[dict] = []
    for sensor in pm25_sensors(location):
        page = 1
        while True:
            query = httpx.QueryParams(
                datetime_from=since.strftime("%Y-%m-%dT%H:%M:%SZ"), limit=PAGE, page=page
            )
            url = f"{API_URL}/sensors/{sensor}/measurements?{query}"
            found = json.loads(fetch(client, url))["results"]
            results += found
            if len(found) < PAGE:
                break
            page += 1
    frame = parse_measurements(results)
    return frame.drop_duplicates("period_end", keep="last").sort_values("period_end")


def to_hours(measurements: pd.DataFrame, since: datetime) -> pd.DataFrame:
    """Cleaned hours, without the first few.

    A stuck run or an hour that began before `since` is only partly visible here, so those
    hours keep whatever was stored earlier.
    """
    hours = clean(hourly_raw(measurements))
    return hours[hours.index >= pd.Timestamp(since) + pd.Timedelta(hours=STUCK_HOURS)]


def main() -> None:
    now = datetime.now(UTC)
    since = now.replace(minute=0, second=0, microsecond=0) - timedelta(days=DAYS)
    with get_engine().begin() as conn:
        save_stations(conn, STATIONS)

    def one(station: Station) -> pd.DataFrame | None:
        try:
            return fetch_station(client, station, since)
        except (httpx.HTTPError, RuntimeError) as error:
            print(f"  {station.name}: FAILED ({type(error).__name__})")
            return None

    with make_client() as client, ThreadPoolExecutor(3) as pool:
        fetched = dict(zip(STATIONS, pool.map(one, STATIONS), strict=True))

    # Each station is saved separately, so one bad station cannot block the others.
    for station, measurements in fetched.items():
        if measurements is None or measurements.empty:
            continue
        with get_engine().begin() as conn:
            save_readings(conn, station.id, to_hours(measurements, since))
        age = (now - measurements["period_end"].iloc[-1]).total_seconds() / 3600
        print(f"  {station.name}: newest reading is {age:.1f} hours old")

    with weather.make_client() as client:
        url = weather.request_url(STATIONS, since.date(), now.date() + timedelta(days=2))
        forecasts = weather.parse(json.loads(fetch(client, url)), STATIONS)
    with get_engine().begin() as conn:
        save_weather(conn, forecasts)
    print(f"  Weather: {len(forecasts)} station-hours")

    if all(m is None for m in fetched.values()):
        raise SystemExit("No station could be fetched from OpenAQ")


if __name__ == "__main__":
    main()
