"""The forecast model: LightGBM with three quantiles (SPEC section 5).

Train on all data, and record the run in MLflow: uv run python -m aqi.model.train
See the runs with: uv run mlflow ui --backend-store-uri sqlite:///mlflow.db
"""

import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from aqi.features.build import CALENDAR, POLLUTION, RELATIVE, STATION, WEATHER

QUANTILES = {"p10": 0.1, "p50": 0.5, "p90": 0.9}

# Careful settings for a small dataset.
PARAMS = {
    "objective": "quantile",
    "n_estimators": 300,
    "learning_rate": 0.03,
    "num_leaves": 15,
    "min_child_samples": 40,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "random_state": 42,
    "deterministic": True,
    "force_row_wise": True,
    "n_jobs": 4,
    "verbose": -1,
}

SIMPLER = {"num_leaves": 7, "min_child_samples": 100}
NO_SEASON = [c for c in CALENDAR if c not in ("year_sin", "year_cos")]


@dataclass(frozen=True)
class Version:
    """One set of features and settings that we considered."""

    description: str
    features: list[str]
    params: dict = field(default_factory=dict)


# Written down before any of the new versions was scored. backtest.py compares them.
VERSIONS = {
    "levels": Version(
        "First model: raw pollution levels", [*POLLUTION, *CALENDAR, *STATION, *WEATHER]
    ),
    "relative": Version("Relative pollution features", [*RELATIVE, *CALENDAR, *STATION, *WEATHER]),
    "relative_simple": Version(
        "Relative, with simpler trees", [*RELATIVE, *CALENDAR, *STATION, *WEATHER], SIMPLER
    ),
    "relative_no_season": Version(
        "Relative, without day of year", [*RELATIVE, *NO_SEASON, *STATION, *WEATHER]
    ),
    "relative_no_season_simple": Version(
        "Relative, without day of year, simpler trees",
        [*RELATIVE, *NO_SEASON, *STATION, *WEATHER],
        SIMPLER,
    ),
}
CHOSEN = "relative_simple"  # lowest error on Oct 2025 to Aug 2026, see reports/model.md

TRACKING_URI = "sqlite:///mlflow.db"
EXPERIMENT = "delhi-ncr-pm25"

Models = dict[str, lgb.LGBMRegressor]


def fit(
    table: pd.DataFrame,
    features: list[str],
    params: dict | None = None,
    quantiles: dict[str, float] = QUANTILES,
) -> Models:
    """Train one model per quantile.

    The target is log(tomorrow / last 24 hours). Trees cannot predict values larger than
    any they were trained on, so a model trained in summer could never predict a winter
    level. A relative change is similar in both seasons.
    """
    rows = table.dropna(subset=["actual", "mean_24h"])
    target = np.log(rows["actual"] / rows["mean_24h"])
    return {
        name: lgb.LGBMRegressor(**{**PARAMS, **(params or {})}, alpha=q).fit(rows[features], target)
        for name, q in quantiles.items()
    }


def predict(models: Models, table: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    """Forecast in µg/m³. Missing when the last 24 hours have too little data."""
    change = np.column_stack([model.predict(table[features]) for model in models.values()])
    # Three separate models can cross (p10 above p50). Sorting fixes the order.
    values = np.exp(np.sort(change, axis=1)) * table[["mean_24h"]].to_numpy()
    return pd.DataFrame(values, columns=list(models), index=table.index)


def main() -> None:
    import mlflow

    from aqi.model import backtest
    from aqi.model.calibrate import width_adjustment

    table = backtest.load_table()
    results = backtest.run_model(table)
    last_day = table.dropna(subset=["actual"])["target_date"].max()
    version = VERSIONS[CHOSEN]
    models = fit(table, version.features, version.params)
    info = {
        "version": CHOSEN,
        "features": version.features,
        "trained_to": last_day.isoformat(),
        "range_adjustment": width_adjustment(results.unadjusted, last_day),
    }

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run() as run, tempfile.TemporaryDirectory() as folder:
        mlflow.log_params(
            {**PARAMS, **version.params, **{k: v for k, v in info.items() if k != "features"}}
        )
        mlflow.log_metrics(backtest.headline_metrics(results.table))
        for name, model in models.items():
            model.booster_.save_model(Path(folder) / f"{name}.txt")
        (Path(folder) / "info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        mlflow.log_artifacts(folder, "model")
        print(f"Saved MLflow run {run.info.run_id}, trained on data up to {last_day}")


if __name__ == "__main__":
    main()
