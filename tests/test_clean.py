import pandas as pd

from aqi.ingest.clean import clean, daily_average, hourly_raw
from aqi.ingest.openaq import IST


def hours(values, start="2026-01-01"):
    index = pd.date_range(start, periods=len(values), freq="h", tz=IST)
    return pd.DataFrame({"raw_value": values, "quality_flag": None}, index=index, dtype=object)


def flags(values):
    frame = hours(values).astype({"raw_value": float})
    return [None if pd.isna(f) else f for f in clean(frame)["quality_flag"]]


def measurements(*rows):
    frame = pd.DataFrame(rows, columns=["period_end", "raw_value"])
    frame["period_end"] = pd.to_datetime(frame["period_end"], utc=True)
    return frame


def test_impossible_readings_reject_the_hour_but_keep_the_raw_value():
    result = clean(
        hourly_raw(
            measurements(
                ("2026-01-01T00:30:00+05:30", 50),
                ("2026-01-01T01:00:00+05:30", -10),
                ("2026-01-01T02:00:00+05:30", 9999.9),
                ("2026-01-01T03:00:00+05:30", 80),
            )
        )
    )
    assert result["quality_flag"].tolist()[:2] == ["not_positive", "too_high"]
    assert result["raw_value"].tolist() == [20, 9999.9, 80]
    assert result["pm25"].isna().tolist() == [True, True, False]


def test_single_hour_spike_is_rejected():
    assert flags([48, 616, 50]) == [None, "spike", None]


def test_real_pollution_that_rises_and_stays_is_kept():
    assert flags([60, 400, 420, 390, 70]) == [None] * 5


def test_spike_is_not_judged_without_both_neighbours():
    assert flags([48, 616]) == [None, None]


def test_stuck_needs_six_hours():
    assert flags([30, *[80] * 5, 31]) == [None] * 7
    assert flags([30, *[80] * 6, 31]) == [None, *["stuck"] * 6, None]


def test_a_gap_breaks_a_stuck_run():
    frame = hours([80.0] * 7).astype({"raw_value": float})
    assert clean(frame.drop(frame.index[3]))["quality_flag"].isna().all()


def test_day_needs_sixteen_valid_hours():
    index = pd.date_range("2026-01-01", periods=24 + 15, freq="h", tz=IST)
    result = daily_average(pd.Series(100.0, index=index))
    assert result.iloc[0] == 100
    assert pd.isna(result.iloc[1])


def test_midnight_in_india_starts_the_correct_day():
    # 18:30 UTC on 31 December is 00:00 on 1 January in India.
    index = pd.date_range("2025-12-31T18:30", periods=24, freq="h", tz="UTC")
    result = daily_average(pd.Series(100.0, index=index))
    assert [str(day) for day in result.index] == ["2026-01-01"]
