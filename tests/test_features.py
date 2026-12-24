from datetime import date

import numpy as np
import pandas as pd
import pytest

from aqi.features.build import (
    CALENDAR,
    POLLUTION,
    RELATIVE,
    WEATHER,
    build_table,
    calendar_features,
    weather_features,
)
from aqi.ingest.openaq import IST, STATIONS
from aqi.ingest.weather import VARIABLES
from aqi.model.data import cutoff_for

TARGET = date(2026, 1, 10)
CUTOFF = cutoff_for(TARGET)
IDS = [s.id for s in STATIONS[:3]]


def make_hours(level):
    index = pd.date_range("2026-01-01", "2026-01-10 23:00", freq="h", tz=IST)
    values = [level + i % 7 for i in range(len(index))]
    return pd.DataFrame({"raw_value": values, "quality_flag": None}, index=index)


def make_weather():
    index = pd.date_range("2026-01-08", "2026-01-12", freq="h", tz="UTC")
    frame = pd.DataFrame({v: np.arange(len(index), dtype=float) for v in VARIABLES})
    frame["valid_ts_utc"] = index
    return pd.concat([frame.assign(station_id=i) for i in IDS], ignore_index=True)


def features(hours, weather=None):
    weather = make_weather() if weather is None else weather
    table = build_table(hours, weather, [TARGET])
    return table[["station_id", *POLLUTION, *RELATIVE, *CALENDAR, *WEATHER]]


@pytest.fixture
def hours():
    return {i: make_hours(level) for i, level in zip(IDS, (100.0, 200.0, 300.0), strict=True)}


def test_changing_any_reading_after_18_00_changes_no_feature(hours):
    changed = {i: h.copy() for i, h in hours.items()}
    for h in changed.values():
        h.loc[h.index >= CUTOFF, "raw_value"] = 5.0
    before = features(hours)
    assert before.notna().all(axis=None)  # otherwise this test could pass by accident
    pd.testing.assert_frame_equal(before, features(changed))


def test_changing_the_last_known_hour_does_change_features(hours):
    before = features(hours)
    hours[IDS[0]].loc[CUTOFF - pd.Timedelta(hours=1), "raw_value"] = 150.0
    after = features(hours)
    assert after["mean_6h"][0] != before["mean_6h"][0]
    assert after["neighbours_24h"][1] != before["neighbours_24h"][1]


def test_neighbours_leave_out_the_station_itself(hours):
    row = build_table(hours, make_weather(), [TARGET])
    assert row["neighbours_24h"][0] == pytest.approx((row["mean_24h"][1] + row["mean_24h"][2]) / 2)


def test_weather_uses_only_the_indian_target_day(hours):
    weather = make_weather()
    day = weather["valid_ts_utc"].dt.tz_convert(IST).dt.date
    assert (day == TARGET).sum() == 24 * len(IDS)
    changed = weather.copy()
    changed.loc[day != TARGET, VARIABLES] = 999.0
    pd.testing.assert_frame_equal(features(hours, weather), features(hours, changed))


def test_a_day_with_a_missing_weather_hour_is_left_out():
    weather = make_weather()
    day = weather["valid_ts_utc"].dt.tz_convert(IST).dt.date
    weather.loc[
        weather.index[(day == TARGET) & (weather["station_id"] == IDS[0])][0], VARIABLES
    ] = np.nan
    result = weather_features(weather)
    assert set(result.loc[result["target_date"] == TARGET, "station_id"]) == set(IDS[1:])


def test_days_to_diwali():
    assert calendar_features(date(2026, 11, 7))["days_to_diwali"] == -1
    assert calendar_features(date(2025, 10, 23))["days_to_diwali"] == 3
    assert abs(calendar_features(date(2026, 5, 1))["days_to_diwali"]) == 30
    with pytest.raises(ValueError):
        calendar_features(date(2029, 1, 1))


def test_relative_features_ignore_the_overall_level(hours):
    tripled = {i: h.assign(raw_value=h["raw_value"] * 3) for i, h in hours.items()}
    before, after = features(hours), features(tripled)
    pd.testing.assert_frame_equal(before[RELATIVE], after[RELATIVE])
    assert after["mean_24h"][0] == pytest.approx(3 * before["mean_24h"][0])
