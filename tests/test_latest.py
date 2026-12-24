from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd

from aqi.ingest import latest, openaq
from aqi.ingest.openaq import STATIONS

DATA = Path(__file__).parent / "data"
SINCE = datetime(2026, 12, 23, tzinfo=UTC)


def fake_api(request: httpx.Request) -> httpx.Response:
    name = "openaq_location" if "/locations/" in request.url.path else "openaq_measurements"
    if name == "openaq_measurements":
        assert "/sensors/12235610/" in request.url.path  # the PM2.5 sensor, not the NO2 one
        assert request.url.params["datetime_from"] == "2026-12-23T00:00:00Z"
    return httpx.Response(200, content=(DATA / f"{name}.json").read_bytes())


def test_fetches_only_pm25_and_uses_the_end_of_each_period():
    client = httpx.Client(transport=httpx.MockTransport(fake_api))
    frame = latest.fetch_station(client, STATIONS[0], SINCE)
    assert len(frame) == 3
    assert frame["period_end"].iloc[0] == pd.Timestamp("2026-12-23T10:45Z")
    assert pd.isna(frame["raw_value"].iloc[-1])


def test_first_hours_are_left_alone_because_they_are_only_partly_visible():
    ends = pd.date_range("2026-12-23T01:00Z", periods=12, freq="h")
    values = [50.0 + i for i in range(12)]
    hours = latest.to_hours(pd.DataFrame({"period_end": ends, "raw_value": values}), SINCE)
    assert hours.index[0] >= pd.Timestamp("2026-12-23T06:00Z")


def test_waits_when_the_api_says_too_many_requests(monkeypatch):
    waits = []
    monkeypatch.setattr(openaq.time, "sleep", waits.append)
    answers = iter(
        [
            httpx.Response(429, headers={"x-ratelimit-reset": "7"}),
            httpx.Response(200, content=b"ok"),
        ]
    )
    client = httpx.Client(transport=httpx.MockTransport(lambda _: next(answers)))
    assert openaq.fetch(client, "https://example.test") == b"ok"
    assert waits == [7]
