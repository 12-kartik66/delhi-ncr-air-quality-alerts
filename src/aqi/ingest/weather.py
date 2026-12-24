"""Archived weather forecasts from the Open-Meteo Previous Runs API.

`previous_day2` is the forecast made about 48 hours before each hour. It was always
available at 18:00 the day before. `previous_day1` would leak (SPEC section 3).

Check that tomorrow's values are available live: uv run python -m aqi.ingest.weather
"""

import json
import os
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd

from aqi.ingest.openaq import IST, STATIONS, Station, fetch

URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
CACHE_DIR = Path("data/open_meteo")
LEAD_DAYS = 2
VARIABLES = [
    "temperature_2m",
    "wind_speed_10m",
    "wind_direction_10m",
    "relative_humidity_2m",
    "precipitation",
]


def make_client() -> httpx.Client:
    return httpx.Client(timeout=120)  # this API can be slow for past months


def request_url(stations: Sequence[Station], start: date, end: date) -> str:
    params = {
        "latitude": ",".join(str(s.lat) for s in stations),
        "longitude": ",".join(str(s.lon) for s in stations),
        "hourly": ",".join(f"{v}_previous_day{LEAD_DAYS}" for v in VARIABLES),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": "GMT",
        "wind_speed_unit": "ms",
    }
    return str(httpx.URL(URL, params=params))


def parse(payload: list | dict, stations: Sequence[Station]) -> pd.DataFrame:
    """Return one row per station and hour. Hours without any value are left out."""
    places = payload if isinstance(payload, list) else [payload]
    frames = []
    for station, place in zip(stations, places, strict=True):
        hourly = place["hourly"]
        frame = pd.DataFrame({v: hourly[f"{v}_previous_day{LEAD_DAYS}"] for v in VARIABLES})
        frame = frame.astype(float)
        frame.insert(0, "valid_ts_utc", pd.to_datetime(hourly["time"], utc=True))
        frame.insert(0, "station_id", station.id)
        frames.append(frame.dropna(subset=VARIABLES, how="all"))
    return pd.concat(frames, ignore_index=True)


def month_ranges(start: date, end: date) -> list[tuple[date, date]]:
    ranges = []
    while start <= end:
        next_month = (start.replace(day=1) + timedelta(days=32)).replace(day=1)
        ranges.append((start, min(end, next_month - timedelta(days=1))))
        start = next_month
    return ranges


def load_history(
    stations: Sequence[Station], start: date, end: date, cache: Path = CACHE_DIR
) -> pd.DataFrame:
    """Download month by month. Finished months are cached, so a rerun is quick."""
    cache.mkdir(parents=True, exist_ok=True)
    ids = "-".join(str(s.id) for s in stations)

    def one(span: tuple[date, date]) -> pd.DataFrame:
        first, last = span
        path = cache / f"{first}_{last}_{ids}.json"
        if path.exists():
            return parse(json.loads(path.read_bytes()), stations)
        body = fetch(client, request_url(stations, first, last))
        frame = parse(json.loads(body), stations)
        if last < datetime.now(UTC).date() - timedelta(days=5):
            partial = path.with_suffix(".part")
            partial.write_bytes(body)
            os.replace(partial, path)
        print(f"  weather {first} to {last}", flush=True)
        return frame

    with make_client() as client, ThreadPoolExecutor(4) as pool:
        return pd.concat(pool.map(one, month_ranges(start, end)), ignore_index=True)


def main() -> None:
    """Check that every field exists for all 24 hours of tomorrow in India."""
    tomorrow = pd.Timestamp.now(tz=IST).normalize() + pd.Timedelta(days=1)
    day_after = tomorrow + pd.Timedelta(days=1)
    with make_client() as client:
        url = request_url(STATIONS, tomorrow.tz_convert("UTC").date(), day_after.date())
        frame = parse(json.loads(fetch(client, url)), STATIONS)
    ts = frame["valid_ts_utc"]
    frame = frame[(ts >= tomorrow) & (ts < day_after)]
    counts = frame.groupby("station_id")[VARIABLES].count()
    print(f"Hours available for {tomorrow.date()} (India), out of 24:\n{counts}")
    if len(counts) != len(STATIONS) or not (counts == 24).all(axis=None):
        raise SystemExit("Some live weather values are missing")


if __name__ == "__main__":
    main()
