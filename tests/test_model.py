from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from aqi.features.build import CALENDAR, POLLUTION
from aqi.model.calibrate import adjust, coverage, width_adjustment
from aqi.model.train import fit, predict

FEATURES = [*POLLUTION, *CALENDAR]


def make_table(rows=600, level=100.0):
    rng = np.random.default_rng(0)
    table = pd.DataFrame(rng.normal(size=(rows, len(FEATURES))), columns=FEATURES)
    table["mean_24h"] = level
    table["actual"] = level * np.exp(0.5 * np.tanh(table["mean_6h"]) + rng.normal(0, 0.1, rows))
    return table


def test_model_learns_a_simple_pattern_and_quantiles_never_cross():
    table = make_table()
    forecast = predict(fit(table[:400], FEATURES), table[400:], FEATURES)
    assert (forecast["p10"] <= forecast["p50"]).all()
    assert (forecast["p50"] <= forecast["p90"]).all()
    model_error = (forecast["p50"] - table["actual"][400:]).abs().mean()
    assert model_error < 0.5 * (table["mean_24h"] - table["actual"])[400:].abs().mean()


def test_model_can_forecast_above_every_training_value():
    summer, winter = make_table(level=50.0), make_table(level=300.0)
    forecast = predict(fit(summer, FEATURES), winter, FEATURES)
    assert forecast["p50"].max() > summer["actual"].max()


def test_no_forecast_without_recent_readings():
    table = make_table()
    models = fit(table, FEATURES)
    table.loc[0, "mean_24h"] = np.nan
    forecast = predict(models, table, FEATURES)
    assert forecast.loc[0].isna().all()
    assert forecast.loc[1:].notna().all(axis=None)


def make_forecasts(low, high, days=50, per_day=10):
    rng = np.random.default_rng(1)
    dates = np.repeat([date(2026, 1, 1) + timedelta(days=d) for d in range(days)], per_day)
    return pd.DataFrame(
        {
            "target_date": dates,
            "actual": 100 * np.exp(rng.normal(0, 0.3, len(dates))),
            "p10": low,
            "p50": 100.0,
            "p90": high,
        }
    )


@pytest.mark.parametrize(("low", "high"), [(95.0, 105.0), (20.0, 500.0)])
def test_adjusting_fixes_a_range_that_is_too_narrow_or_too_wide(low, high):
    forecasts = make_forecasts(low, high)
    fixed = adjust(forecasts, width_adjustment(forecasts, date(2026, 12, 31) - timedelta(300)))
    assert coverage(fixed) == pytest.approx(80, abs=1)


def test_adjustment_ignores_results_that_were_not_known_yet():
    forecasts = make_forecasts(95.0, 105.0)
    last_known = date(2026, 1, 20)
    changed = forecasts.copy()
    changed.loc[changed["target_date"] > last_known, "actual"] = 9999.0
    assert width_adjustment(changed, last_known) == width_adjustment(forecasts, last_known)


def test_adjustment_needs_enough_forecasts():
    assert width_adjustment(make_forecasts(95.0, 105.0, days=5), date(2026, 1, 31)) == 0
