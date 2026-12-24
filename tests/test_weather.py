import json
from datetime import date
from pathlib import Path

import pytest

from aqi.ingest import weather
from aqi.ingest.openaq import STATIONS

SAMPLE = Path(__file__).parent / "data" / "open_meteo_2_stations.json"  # real API response


@pytest.fixture
def payload():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def test_parses_one_row_per_station_and_hour(payload):
    frame = weather.parse(payload, STATIONS[:2])
    assert frame["station_id"].tolist() == [STATIONS[0].id] * 3 + [STATIONS[1].id] * 3
    assert str(frame["valid_ts_utc"].iloc[0]) == "2026-12-01 00:00:00+00:00"
    assert frame[weather.VARIABLES].notna().all(axis=None)


def test_hours_without_any_forecast_stay_missing(payload):
    for values in payload[0]["hourly"].values():
        values[1] = None if values is not payload[0]["hourly"]["time"] else values[1]
    assert len(weather.parse(payload, STATIONS[:2])) == 5


def test_station_count_must_match(payload):
    with pytest.raises(ValueError):
        weather.parse(payload, STATIONS[:3])


def test_only_the_leak_free_forecast_is_requested():
    url = weather.request_url(STATIONS, date(2026, 1, 1), date(2026, 1, 2))
    assert "previous_day2" in url
    assert "previous_day1" not in url


def test_month_ranges_cover_every_day_once():
    assert weather.month_ranges(date(2025, 12, 30), date(2026, 2, 3)) == [
        (date(2025, 12, 30), date(2025, 12, 31)),
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 3)),
    ]
