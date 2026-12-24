from datetime import date

import pandas as pd
import pytest

from aqi.ingest.openaq import IST
from aqi.model import baselines
from aqi.model.data import cutoff_for, known_at

TARGET = date(2026, 1, 10)
CUTOFF = cutoff_for(TARGET)


def make_hours():
    """Ten days of slowly changing readings, up to the end of the target day."""
    index = pd.date_range("2026-01-01", "2026-01-10 23:00", freq="h", tz=IST)
    values = [100.0 + i % 7 for i in range(len(index))]
    return pd.DataFrame({"raw_value": values, "quality_flag": None}, index=index)


def forecast(hours):
    return baselines.predict(known_at(hours, CUTOFF, baselines.LOOKBACK_HOURS), CUTOFF)


def test_cutoff_is_18_00_in_india_the_day_before():
    assert CUTOFF.isoformat() == "2026-01-09T18:00:00+05:30"


def test_changing_data_after_the_cutoff_changes_nothing():
    hours = make_hours()
    changed = hours.copy()
    changed.loc[changed.index >= CUTOFF, "raw_value"] = 5.0
    assert forecast(changed) == forecast(hours)


def test_changing_the_last_known_hour_does_change_the_forecast():
    hours = make_hours()
    hours.loc[CUTOFF - pd.Timedelta(hours=1), "raw_value"] = 200.0
    assert forecast(hours) != forecast(make_hours())


def test_cleaning_cannot_use_the_hour_after_the_cutoff():
    # At 18:00 nobody knows yet that the 17:00 jump is a one-hour spike.
    hours = make_hours()
    last_hour = CUTOFF - pd.Timedelta(hours=1)
    hours.loc[last_hour, "raw_value"] = 700.0
    assert known_at(hours, CUTOFF, 24)[last_hour] == 700.0
    assert pd.isna(known_at(hours, CUTOFF + pd.Timedelta(hours=1), 24)[last_hour])


def test_averages_cover_the_right_hours():
    hours = make_hours()
    hours["raw_value"] = [float(i + 1) for i in range(len(hours))]
    known = hours.loc[hours.index < CUTOFF, "raw_value"]
    result = forecast(hours)
    assert result["persistence"] == pytest.approx(known.tail(24).mean())
    assert result["seven_day"] == pytest.approx(known.tail(168).mean())


def test_too_little_recent_data_gives_no_forecast():
    hours = make_hours()
    gap = (hours.index >= CUTOFF - pd.Timedelta(hours=9)) & (hours.index < CUTOFF)
    result = forecast(hours[~gap])  # 15 of the last 24 hours are left
    assert pd.isna(result["persistence"])
    assert result["seven_day"] > 0
