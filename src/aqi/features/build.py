"""Build model features for one evening's forecast (SPEC section 4).

Everything here uses only what was known at 18:00 IST the day before the target day.
"""

import math
from collections.abc import Iterable
from datetime import date

import numpy as np
import pandas as pd

from aqi.ingest.openaq import IST, STATIONS
from aqi.model import baselines
from aqi.model.data import cutoff_for, daily_targets, known_at

POLLUTION = ["mean_6h", "mean_24h", "mean_72h", "max_24h", "change_24h", "neighbours_24h"]
RELATIVE = ["ratio_6h", "ratio_72h", "ratio_max", "ratio_day_before", "ratio_neighbours"]
WEATHER = ["wind_speed", "wind_sin", "wind_cos", "temperature", "humidity", "rain"]
CALENDAR = ["year_sin", "year_cos", "weekday", "days_to_diwali"]
STATION = ["station"]

DIWALI = [
    date(2024, 10, 31),
    date(2025, 10, 20),
    date(2026, 11, 8),
    date(2027, 10, 29),
    date(2028, 10, 17),
]
DIWALI_WINDOW = 30


def pollution_features(known: pd.Series, cutoff: pd.Timestamp) -> dict[str, float]:
    day = pd.Timedelta(hours=24)
    mean_24h = baselines.recent_average(known, cutoff, 24)
    day_before = baselines.recent_average(known[known.index < cutoff - day], cutoff - day, 24)
    return {
        "mean_6h": baselines.recent_average(known, cutoff, 6),
        "mean_24h": mean_24h,
        "mean_72h": baselines.recent_average(known, cutoff, 72),
        "max_24h": known[known.index >= cutoff - day].max(),
        "change_24h": mean_24h - day_before,
    }


def calendar_features(target: date) -> dict[str, float]:
    if target.year > DIWALI[-1].year:
        raise ValueError(f"Add the Diwali date for {target.year}")
    angle = 2 * math.pi * target.timetuple().tm_yday / 365.25
    nearest = min(((target - d).days for d in DIWALI), key=abs)
    return {
        # Sine and cosine put 31 December next to 1 January.
        "year_sin": math.sin(angle),
        "year_cos": math.cos(angle),
        "weekday": target.weekday(),
        # Negative before Diwali, positive after. Far from Diwali it stops changing.
        "days_to_diwali": max(-DIWALI_WINDOW, min(DIWALI_WINDOW, nearest)),
    }


def weather_features(weather: pd.DataFrame) -> pd.DataFrame:
    """Average the archived hourly forecasts over each Indian day.

    `weather` holds only `previous_day2` values. Even for the last hour of tomorrow, that
    forecast was made before 18:00 today. Days without all 24 hours are left out.
    """
    direction = np.deg2rad(weather["wind_direction_10m"])
    hourly = pd.DataFrame(
        {
            "station_id": weather["station_id"],
            "target_date": weather["valid_ts_utc"].dt.tz_convert(IST).dt.date,
            "wind_speed": weather["wind_speed_10m"],
            "wind_sin": np.sin(direction),
            "wind_cos": np.cos(direction),
            "temperature": weather["temperature_2m"],
            "humidity": weather["relative_humidity_2m"],
            "rain": weather["precipitation"],
        }
    ).dropna()
    groups = hourly.groupby(["station_id", "target_date"])
    daily = groups[WEATHER].mean()
    daily["rain"] = groups["rain"].sum()
    return daily[groups.size() == 24].reset_index()


def station_rows(station_id: int, hours: pd.DataFrame, days: Iterable[date]) -> pd.DataFrame:
    """One row per target day. `actual` is the answer, never a feature."""
    targets = daily_targets(hours)
    rows = []
    for day in days:
        cutoff = cutoff_for(day)
        known = known_at(hours, cutoff, baselines.LOOKBACK_HOURS)
        rows.append(
            {
                "station_id": station_id,
                "target_date": day,
                "actual": targets.get(day, float("nan")),
                **baselines.predict(known, cutoff),
                **pollution_features(known, cutoff),
                **calendar_features(day),
            }
        )
    return pd.DataFrame(rows)


def add_neighbours(table: pd.DataFrame) -> pd.DataFrame:
    """Average of the OTHER stations over the same last 24 hours."""
    by_day = table.groupby("target_date")["mean_24h"]
    total, count = by_day.transform("sum"), by_day.transform("count")
    own = table["mean_24h"]
    others = count - own.notna()
    return table.assign(neighbours_24h=(total - own.fillna(0)) / others.where(others > 0))


def add_relative(table: pd.DataFrame) -> pd.DataFrame:
    """Pollution features divided by the last 24 hours' average.

    "The last 6 hours were 1.3 times the daily average" means the same in summer and
    winter. "200 µg/m³" does not.
    """
    level = table["mean_24h"]
    return table.assign(
        ratio_6h=table["mean_6h"] / level,
        ratio_72h=table["mean_72h"] / level,
        ratio_max=table["max_24h"] / level,
        ratio_day_before=(level - table["change_24h"]) / level,
        ratio_neighbours=table["neighbours_24h"] / level,
    )


def build_table(
    hours_by_station: dict[int, pd.DataFrame], weather: pd.DataFrame, days: list[date]
) -> pd.DataFrame:
    """Features, baselines and real values for every station and target day."""
    parts = [station_rows(i, hours, days) for i, hours in hours_by_station.items()]
    table = add_relative(add_neighbours(pd.concat(parts, ignore_index=True)))
    table = table.merge(weather_features(weather), on=["station_id", "target_date"], how="left")
    table[WEATHER] = table[WEATHER].astype(float)  # not numeric if no weather matched at all
    ids = [s.id for s in STATIONS]
    known = table["station_id"].where(table["station_id"].isin(ids))
    table["station"] = pd.Categorical(known, categories=ids)
    return table
