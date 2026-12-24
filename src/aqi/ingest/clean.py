"""Cleaning rules for hourly PM2.5 (SPEC section 2).

A rejected hour keeps its raw value and gets a reason. Nothing is ever filled in.
"""

import numpy as np
import pandas as pd

from aqi.ingest.openaq import IST

TOO_HIGH = 900  # µg/m³
SPIKE_RATIO = 3
SPIKE_JUMP = 150  # µg/m³
STUCK_HOURS = 6
MIN_HOURS_PER_DAY = 16

HOUR = pd.Timedelta(hours=1)


def hourly_raw(measurements: pd.DataFrame) -> pd.DataFrame:
    """Average readings into hours, indexed by the hour's START in Indian time.

    One impossible reading rejects its whole hour: a sensor that sent an error code
    cannot be trusted for the other three quarters either.
    """
    frame = measurements.dropna(subset="raw_value")
    inside = frame["period_end"].dt.tz_convert(IST) - pd.Timedelta(seconds=1)
    groups = frame["raw_value"].groupby(inside.dt.floor("h").rename("hour_start"))
    hours = pd.DataFrame({"raw_value": groups.mean()})
    hours["quality_flag"] = pd.Series(None, index=hours.index, dtype=object)
    hours.loc[groups.min() <= 0, "quality_flag"] = "not_positive"
    hours.loc[groups.max() >= TOO_HIGH, "quality_flag"] = "too_high"
    return hours


def clean(hours: pd.DataFrame) -> pd.DataFrame:
    """Add `pm25`: the value to use, or missing if the hour was rejected.

    The spike rule looks one hour ahead and the stuck rule marks a whole run. When building
    features, pass only the hours known at the forecast cutoff, so neither can see the future.
    """
    result = hours.copy()
    flags = result["quality_flag"].to_numpy(dtype=object, copy=True)
    pm25 = result["raw_value"].to_numpy(dtype=float, copy=True)
    pm25[~pd.isna(flags)] = np.nan
    if len(pm25) == 0:
        return result.assign(pm25=pm25)

    one_hour = HOUR // pd.Timedelta(1, unit=result.index.unit)
    # Backtests call this thousands of times, so it uses NumPy arrays instead of pandas.
    # `next_to_previous[i]` is True when hour i comes exactly one hour after hour i-1.
    next_to_previous = np.diff(result.index.asi8, prepend=result.index.asi8[0]) == one_hour

    # Stuck: exactly the same value for 6 or more hours in a row.
    value = np.round(pm25, 3)
    same = next_to_previous & (value == np.roll(value, 1))
    run_id = np.cumsum(~same) - 1
    stuck = (np.bincount(run_id)[run_id] >= STUCK_HOURS) & ~np.isnan(value)

    # Spike: one hour far above BOTH neighbours. Pollution that rises and stays is kept.
    before = np.where(next_to_previous, np.roll(pm25, 1), np.nan)
    after = np.where(np.append(next_to_previous[1:], False), np.roll(pm25, -1), np.nan)
    neighbour = np.maximum(before, after)  # NaN if either one is missing
    spike = (pm25 > SPIKE_RATIO * neighbour) & (pm25 - neighbour > SPIKE_JUMP) & ~stuck

    flags[stuck], flags[spike] = "stuck", "spike"
    pm25[stuck | spike] = np.nan
    return result.assign(quality_flag=flags, pm25=pm25)


def daily_average(pm25: pd.Series) -> pd.Series:
    """Average per Indian calendar day. Missing if fewer than 16 valid hours.

    `pm25` is indexed by hour start in any timezone.
    """
    valid = pm25.dropna()
    groups = valid.groupby(valid.index.tz_convert(IST).date)
    return groups.mean().where(groups.count() >= MIN_HOURS_PER_DAY)
