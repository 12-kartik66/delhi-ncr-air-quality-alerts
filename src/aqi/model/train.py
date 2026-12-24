"""The forecast model: LightGBM with three quantiles (SPEC section 5).

Train on all data, and record the run in MLflow: uv run python -m aqi.model.train
See the runs with: uv run mlflow ui --backend-store-uri sqlite:///mlflow.db
"""

import json
import tempfile
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from aqi.features.build import CALENDAR, POLLUTION, STATION, WEATHER

QUANTILES = {"p10": 0.1, "p50": 0.5, "p90": 0.9}
FEATURES_NO_WEATHER = [*POLLUTION, *CALENDAR, *STATION]
FEATURES = [*FEATURES_NO_WEATHER, *WEATHER]

# Careful settings for a small dataset, chosen before the backtest and not tuned on it.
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

TRACKING_URI = "sqlite:///mlflow.db"
EXPERIMENT = "delhi-ncr-pm25"

Models = dict[str, lgb.LGBMRegressor]


def fit(table: pd.DataFrame, features: list[str]) -> Models:
    """Train one model per quantile.

    The target is log(tomorrow / last 24 hours). Trees cannot predict values larger than
    any they were trained on, so a model trained in summer could never predict a winter
    level. A relative change is similar in both seasons.
    """
    rows = table.dropna(subset=["actual", "mean_24h"])
    target = np.log(rows["actual"] / rows["mean_24h"])
    return {
        name: lgb.LGBMRegressor(**PARAMS, alpha=q).fit(rows[features], target)
        for name, q in QUANTILES.items()
    }


def predict(models: Models, table: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    """Forecast in µg/m³. Missing when the last 24 hours have too little data."""
    change = np.column_stack([models[name].predict(table[features]) for name in QUANTILES])
    # Three separate models can cross (p10 above p50). Sorting fixes the order.
    values = np.exp(np.sort(change, axis=1)) * table[["mean_24h"]].to_numpy()
    return pd.DataFrame(values, columns=list(QUANTILES), index=table.index)


def main() -> None:
    import mlflow

    from aqi.model import backtest
    from aqi.model.calibrate import width_adjustment

    table = backtest.load_table()
    results = backtest.run_model(table)
    last_day = table.dropna(subset=["actual"])["target_date"].max()
    models = fit(table, FEATURES)
    info = {
        "features": FEATURES,
        "trained_to": last_day.isoformat(),
        "range_adjustment": width_adjustment(results.unadjusted, last_day),
    }

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run() as run, tempfile.TemporaryDirectory() as folder:
        mlflow.log_params({**PARAMS, **{k: v for k, v in info.items() if k != "features"}})
        mlflow.log_metrics(backtest.headline_metrics(results.table))
        for name, model in models.items():
            model.booster_.save_model(Path(folder) / f"{name}.txt")
        (Path(folder) / "info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        mlflow.log_artifacts(folder, "model")
        print(f"Saved MLflow run {run.info.run_id}, trained on data up to {last_day}")


if __name__ == "__main__":
    main()
