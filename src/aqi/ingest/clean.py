"""Cleaning rules for hourly PM2.5 (SPEC section 2).

A rejected hour keeps its raw value and gets a reason. Nothing is ever filled in.
"""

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
    result["pm25"] = result["raw_value"].where(result["quality_flag"].isna())
    if result.empty:
        return result

    # A regular hourly grid, so that "previous" really means one hour earlier.
    grid = result["pm25"].asfreq("h")

    # Stuck: exactly the same value for 6 or more hours in a row.
    value = grid.round(3)
    run_id = (value != value.shift()).cumsum()
    stuck = value.groupby(run_id).transform("count") >= STUCK_HOURS

    # Spike: one hour far above BOTH neighbours. Pollution that rises and stays is kept.
    neighbour = pd.concat([grid.shift(1), grid.shift(-1)], axis=1).max(axis=1, skipna=False)
    spike = (grid > SPIKE_RATIO * neighbour) & (grid - neighbour > SPIKE_JUMP)

    for flag, bad in (("stuck", stuck), ("spike", spike)):
        rejected = result.index[bad.reindex(result.index) & result["quality_flag"].isna()]
        result.loc[rejected, "quality_flag"] = flag
        result.loc[rejected, "pm25"] = float("nan")
    return result


def daily_average(pm25: pd.Series) -> pd.Series:
    """Average per Indian calendar day. Missing if fewer than 16 valid hours.

    `pm25` is indexed by hour start in any timezone.
    """
    valid = pm25.dropna()
    groups = valid.groupby(valid.index.tz_convert(IST).date)
    return groups.mean().where(groups.count() >= MIN_HOURS_PER_DAY)
