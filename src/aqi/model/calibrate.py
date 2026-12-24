"""Check the 80% range, and make it wider or narrower if needed (SPEC section 5).

The method is called conformal calibration. Look at recent forecasts that already have an
answer, measure how far outside (or inside) the range the answers fell, and move both
ends by the amount that would have covered 80% of them.
"""

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

COVERAGE = 0.8
WINDOW_DAYS = 90
MIN_FORECASTS = 100


def width_adjustment(forecasts: pd.DataFrame, last_known: date) -> float:
    """How far to move both ends, on a log scale. Positive means wider.

    Uses only forecasts whose real value was known by `last_known`.
    """
    first = last_known - timedelta(days=WINDOW_DAYS - 1)
    recent = forecasts[forecasts["target_date"].between(first, last_known)]
    recent = recent.dropna(subset=["actual", "p10", "p90"])
    n = len(recent)
    if n < MIN_FORECASTS:
        return 0.0
    actual = np.log(recent["actual"])
    # Above 0: the answer fell outside the range. Below 0: it was inside.
    miss = np.maximum(np.log(recent["p10"]) - actual, actual - np.log(recent["p90"]))
    return float(np.sort(miss)[min(n, math.ceil((n + 1) * COVERAGE)) - 1])


def adjust(forecasts: pd.DataFrame, amount: float) -> pd.DataFrame:
    """Move p10 and p90 by `amount`, never past the middle forecast."""
    return forecasts.assign(
        p10=np.minimum(forecasts["p10"] * math.exp(-amount), forecasts["p50"]),
        p90=np.maximum(forecasts["p90"] * math.exp(amount), forecasts["p50"]),
    )


def coverage(forecasts: pd.DataFrame) -> float:
    """Share of real values inside the range, in percent."""
    return 100 * forecasts["actual"].between(forecasts["p10"], forecasts["p90"]).mean()
