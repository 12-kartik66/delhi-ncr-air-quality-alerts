from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pytest

from aqi.ingest import openaq
from aqi.ingest.coverage import summarise

SAMPLE = Path(__file__).parent / "data" / "openaq_235_20261218.csv"  # real archive rows


def measurements(*rows):
    frame = pd.DataFrame(rows, columns=["period_end", "raw_value"])
    frame["period_end"] = pd.to_datetime(frame["period_end"], utc=True)
    return frame


def test_parses_only_pm25_from_a_real_file():
    frame = openaq.parse_measurements(SAMPLE.read_text(encoding="utf-8"))
    assert len(frame) == 8
    # 00:45 in India is 19:15 UTC on the day before.
    assert frame["period_end"].iloc[0] == pd.Timestamp("2026-12-17T19:15Z")


def test_midnight_reading_belongs_to_the_day_that_just_ended():
    hourly = openaq.to_hourly(
        measurements(("2026-01-02T00:00:00+05:30", 10), ("2026-01-02T00:15:00+05:30", 20))
    )
    assert [str(t)[:16] for t in hourly.index] == ["2026-01-01 23:00", "2026-01-02 00:00"]


def test_quarter_hours_are_averaged_and_bad_values_ignored():
    hourly = openaq.to_hourly(
        measurements(
            ("2026-01-01T00:15:00+05:30", 10),
            ("2026-01-01T00:30:00+05:30", -999),
            ("2026-01-01T00:45:00+05:30", None),
            ("2026-01-01T01:00:00+05:30", 30),
        )
    )
    assert hourly.tolist() == [20]


def test_coverage_counts_missing_days():
    # Day 1 has 24 hours, days 2 and 3 have none, day 4 has 16.
    ist = openaq.IST
    index = pd.date_range("2026-01-01", periods=24, freq="h", tz=ist).append(
        pd.date_range("2026-01-04", periods=16, freq="h", tz=ist)
    )
    result = summarise(pd.Series(1.0, index=index), date(2026, 1, 1), date(2026, 1, 4))
    assert result["hours_pct"] == pytest.approx(100 * 40 / 96)
    assert result["usable_days"] == 2
    assert result["longest_gap_days"] == 2


def test_cut_short_listing_is_an_error():
    with pytest.raises(RuntimeError):
        openaq.parse_listing("<IsTruncated>true</IsTruncated>")


def test_fetch_retries_then_fails_loudly(monkeypatch):
    monkeypatch.setattr(openaq.time, "sleep", lambda _: None)
    answers = iter([503, 200])
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(next(answers), content=b"ok"))
    )
    assert openaq.fetch(client, "https://example.test") == b"ok"
    always_down = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    with pytest.raises(RuntimeError):
        openaq.fetch(always_down, "https://example.test")
