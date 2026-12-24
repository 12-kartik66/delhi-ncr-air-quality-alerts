"""Simple forecasts that the real model has to beat (SPEC section 5)."""

import numpy as np
import pandas as pd

# Same rule as a daily average: at least 16 of every 24 hours must be valid.
MIN_VALID_SHARE = 16 / 24

BASELINES = {
    "persistence": 24,  # tomorrow equals the average of the last 24 hours
    "seven_day": 7 * 24,  # tomorrow equals the average of the last 7 days
}
LOOKBACK_HOURS = max(BASELINES.values())


def recent_average(known: pd.Series, cutoff: pd.Timestamp, hours: int) -> float:
    """Average of the last `hours` before the cutoff, or NaN if too many are missing."""
    first = known.index.searchsorted(cutoff - pd.Timedelta(hours=hours))
    values = known.to_numpy()[first:]
    values = values[~np.isnan(values)]
    return float(values.mean()) if len(values) >= MIN_VALID_SHARE * hours else float("nan")


def predict(known: pd.Series, cutoff: pd.Timestamp) -> dict[str, float]:
    return {name: recent_average(known, cutoff, hours) for name, hours in BASELINES.items()}
