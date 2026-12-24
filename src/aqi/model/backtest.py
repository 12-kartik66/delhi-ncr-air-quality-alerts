"""Rolling-origin backtest: train on the past, test on the next month, move forward.

Run with: uv run python -m aqi.model.backtest
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from aqi.db import get_engine
from aqi.features.build import WEATHER, build_table
from aqi.ingest.openaq import IST, STATIONS
from aqi.model import baselines
from aqi.model.calibrate import adjust, coverage, width_adjustment
from aqi.model.data import load_hours, load_weather
from aqi.model.train import CHOSEN, VERSIONS, fit, predict

FIRST_TEST_MONTH = date(2025, 10, 1)
HIGH_POLLUTION = 120  # µg/m³
FIRST_RANGE_MONTH = date(2025, 7, 1)
FULL_WINTER_FROM = date(2026, 10, 1)
# Versions are compared on months before this date. The rest is the final check.
FINAL_CHECK_FROM = date(2026, 9, 1)
METHODS = [*baselines.BASELINES, "model_no_weather", "model"]
BASELINE_REPORT = Path("reports/baselines.md")
MODEL_REPORT = Path("reports/model.md")
SEASONS = {
    "Winter (Dec-Feb)": (12, 1, 2),
    "Pre-monsoon (Mar-May)": (3, 4, 5),
    "Monsoon (Jun-Sep)": (6, 7, 8, 9),
    "Post-monsoon (Oct-Nov)": (10, 11),
}
SEASON_OF_MONTH = {month: name for name, months in SEASONS.items() for month in months}


@dataclass(frozen=True)
class Fold:
    train_end: date  # last target day the model may learn from
    test_start: date
    test_end: date


def make_folds(first_test: date, last_day: date) -> Iterator[Fold]:
    """One fold per calendar month.

    The first test day is forecast at 18:00 the evening before, when that day's average is
    not known yet. So training stops TWO days before the test starts, not one.
    """
    start = first_test
    while start <= last_day:
        next_month = (start.replace(day=1) + timedelta(days=32)).replace(day=1)
        end = min(last_day, next_month - timedelta(days=1))
        yield Fold(start - timedelta(days=2), start, end)
        start = next_month


@dataclass(frozen=True)
class ModelResults:
    table: pd.DataFrame  # test days, with every method's forecast and the adjusted range
    unadjusted: pd.DataFrame  # the same forecasts before the range was adjusted


def hide_unfinished(table: pd.DataFrame, today: date) -> pd.DataFrame:
    """Remove real values for today. From 16:00 it has 16 hours, but it is not over yet."""
    return table.assign(actual=table["actual"].where(table["target_date"] < today))


def load_table() -> pd.DataFrame:
    """Features, baselines and real values for every station and day in the database."""
    with get_engine().connect() as conn:
        hours, weather = load_hours(conn), load_weather(conn)
    first = min(h.index[0] for h in hours.values()).date() + timedelta(days=1)
    last = max(h.index[-1] for h in hours.values()).date()
    days = list(pd.date_range(first, last, freq="D").date)
    return hide_unfinished(build_table(hours, weather, days), pd.Timestamp.now(tz=IST).date())


def compare_versions(table: pd.DataFrame) -> pd.DataFrame:
    """Middle forecast of every version, without ever looking at the final-check months."""
    table = table[table["target_date"] < FINAL_CHECK_FROM]
    parts = []
    for fold in make_folds(FIRST_TEST_MONTH, FINAL_CHECK_FROM - timedelta(days=1)):
        train = table[table["target_date"] <= fold.train_end]
        test = table[table["target_date"].between(fold.test_start, fold.test_end)]
        forecasts = {
            name: predict(
                fit(train, v.features, v.params, quantiles={"p50": 0.5}), test, v.features
            )["p50"]
            for name, v in VERSIONS.items()
        }
        parts.append(test.assign(**forecasts))
    return pd.concat(parts)


def run_model(table: pd.DataFrame) -> ModelResults:
    """Retrain for every month and forecast it, with and without weather.

    Testing starts three months early. Those extra forecasts are not scored: they only
    supply the first range adjustment.
    """
    last_day = table.dropna(subset=["actual"])["target_date"].max()
    folds = list(make_folds(FIRST_RANGE_MONTH, last_day))
    chosen = VERSIONS[CHOSEN]
    no_weather = [f for f in chosen.features if f not in WEATHER]
    parts = []
    for fold in folds:
        train = table[table["target_date"] <= fold.train_end]
        test = table[table["target_date"].between(fold.test_start, fold.test_end)]
        forecast = predict(fit(train, chosen.features, chosen.params), test, chosen.features)
        plain = predict(
            fit(train, no_weather, chosen.params, quantiles={"p50": 0.5}), test, no_weather
        )
        parts.append(test.join(forecast).assign(model_no_weather=plain["p50"]))
    unadjusted = pd.concat(parts)

    adjusted = []
    for fold in folds:
        if fold.test_start < FIRST_TEST_MONTH:
            continue
        rows = unadjusted[unadjusted["target_date"].between(fold.test_start, fold.test_end)]
        adjusted.append(adjust(rows, width_adjustment(unadjusted, fold.train_end)))
    final = pd.concat(adjusted)
    final["model"] = final["p50"]
    return ModelResults(final, unadjusted)


def comparable(table: pd.DataFrame, methods: list[str]) -> pd.DataFrame:
    """Keep only days that every method could forecast, so the comparison is fair."""
    return table.dropna(subset=["actual", *methods])


def score(table: pd.DataFrame, methods: list[str], by: str | pd.Series) -> pd.DataFrame:
    """Mean absolute error of each method, per group."""
    errors = table[methods].sub(table["actual"], axis=0).abs()
    grouped = errors.groupby(by if isinstance(by, pd.Series) else table[by], sort=False)
    return grouped.mean().assign(days=grouped.size())


def section(title: str, scores: pd.DataFrame, label: str) -> list[str]:
    methods = [c for c in scores.columns if c != "days"]
    lines = [f"## {title}", "", f"| {label} | Station-days | {' | '.join(methods)} |"]
    lines.append("|---" * (len(methods) + 2) + "|")
    for name, row in scores.iterrows():
        values = " | ".join(f"{row[m]:.1f}" for m in methods)
        lines.append(f"| {name} | {int(row['days'])} | {values} |")
    return [*lines, ""]


def groupings(fair: pd.DataFrame) -> dict[str, pd.Series]:
    """The ways results are split in both reports. The first item names the group column."""
    names = {s.id: f"{s.name}, {s.city}" for s in STATIONS}
    dates = pd.to_datetime(fair["target_date"])
    level = (fair["actual"] > HIGH_POLLUTION).map(
        {True: f"Above {HIGH_POLLUTION} µg/m³", False: f"{HIGH_POLLUTION} µg/m³ or below"}
    )
    return {
        "Overall": pd.Series("All", index=fair.index),
        "High-pollution days": level,
        "By season": dates.dt.month.map(SEASON_OF_MONTH),
        "By station": fair["station_id"].map(names),
        "By test month": dates.dt.strftime("%Y-%m"),
    }


LABELS = {
    "Overall": "Group",
    "High-pollution days": "Real value",
    "By season": "Season",
    "By station": "Station",
    "By test month": "Month",
}


def error_sections(fair: pd.DataFrame, methods: list[str]) -> list[str]:
    lines = []
    for title, by in groupings(fair).items():
        scores = score(fair, methods, by)
        if title == "High-pollution days":
            scores = scores.sort_index()
        lines += section(title, scores, LABELS[title])
    return lines


def baseline_report(table: pd.DataFrame, methods: list[str]) -> str:
    fair = comparable(table, methods).sort_values(["station_id", "target_date"])
    lines = [
        "# Baseline backtest",
        "",
        "Created by `uv run python -m aqi.model.backtest`. Do not edit by hand.",
        "",
        f"- Target days: {fair['target_date'].min()} to {fair['target_date'].max()}",
        "- Numbers are mean absolute error (MAE) in µg/m³. Lower is better.",
        "- `persistence`: average of the last 24 hours. `seven_day`: average of the last 7 days.",
        "- Forecasts use only hours finished by 18:00 IST the day before.",
        "- This assumes readings arrive on time. Late live data would make real results worse.",
        f"- {len(table) - len(fair)} of {len(table)} station-days are left out because a"
        " baseline had too little recent data.",
        "",
        *error_sections(fair, methods),
    ]
    return "\n".join(lines)


def range_section(fair: pd.DataFrame, before: pd.DataFrame) -> list[str]:
    lines = [
        "## 80% range",
        "",
        "Share of real values inside the range. The goal is about 80%.",
        "",
        "| Group | Station-days | Before adjusting | After adjusting | Average width (µg/m³) |",
        "|---|---|---|---|---|",
    ]
    for title in ("Overall", "High-pollution days", "By season"):
        for name, rows in fair.groupby(groupings(fair)[title], sort=False):
            width = (rows["p90"] - rows["p10"]).mean()
            lines.append(
                f"| {name} | {len(rows)} | {coverage(before.loc[rows.index]):.0f}%"
                f" | {coverage(rows):.0f}% | {width:.0f} |"
            )
    return [*lines, ""]


def versions_section(compared: pd.DataFrame) -> list[str]:
    methods = [*baselines.BASELINES, *VERSIONS]
    fair = comparable(compared, methods)
    errors = fair[methods].sub(fair["actual"], axis=0).abs()
    high = errors[fair["actual"] > HIGH_POLLUTION]
    lines = [
        "## Choosing the version",
        "",
        f"MAE on {fair['target_date'].min()} to {fair['target_date'].max()} only"
        f" ({len(fair)} station-days). The rule, set in advance: lowest overall MAE wins.",
        "",
        "| Version | Description | Overall | Above 120 µg/m³ |",
        "|---|---|---|---|",
    ]
    for m in methods:
        text = VERSIONS[m].description if m in VERSIONS else "Baseline"
        name = f"**{m}** (chosen)" if m == CHOSEN else m
        lines.append(f"| {name} | {text} | {errors[m].mean():.2f} | {high[m].mean():.2f} |")
    return [*lines, ""]


def improvement_range(fair: pd.DataFrame) -> tuple[float, float]:
    """95% range for how much lower the model's MAE is than persistence.

    Stations move together and so do neighbouring days, so whole weeks are resampled
    instead of single rows. Otherwise the range would look far too certain.
    """
    actual = fair["actual"]
    gain = (fair["persistence"] - actual).abs() - (fair["model"] - actual).abs()
    week = pd.to_datetime(fair["target_date"]).dt.to_period("W")
    weekly = gain.groupby(week).agg(["sum", "size"]).to_numpy()
    picks = np.random.default_rng(0).integers(len(weekly), size=(5000, len(weekly)))
    totals = weekly[picks].sum(axis=1)
    low, high = np.percentile(totals[:, 0] / totals[:, 1], [2.5, 97.5])
    return float(low), float(high)


def final_check_section(fair: pd.DataFrame) -> list[str]:
    final = fair[fair["target_date"] >= FINAL_CHECK_FROM]
    high = final["actual"] > HIGH_POLLUTION
    everything = pd.Series("All days", index=final.index)
    bad_days = pd.Series(f"Days above {HIGH_POLLUTION} µg/m³", index=final.index[high])
    table = pd.concat([score(final, METHODS, everything), score(final[high], METHODS, bad_days)])
    low, up = improvement_range(final)
    return [
        *section("Final check", table, "Group"),
        f"Target days from {final['target_date'].min()}, not used to choose the version. MAE is"
        f" lower than persistence by {(table['persistence'] - table['model']).iloc[0]:.1f}"
        f" (95% range {low:.1f} to {up:.1f}, resampling whole weeks).",
        "",
        "These months are not perfectly unseen: the first model's scores for them were known"
        " before the new versions were designed. Live forecasts are the only fully unseen test.",
        "",
    ]


def headline_metrics(table: pd.DataFrame) -> dict[str, float]:
    fair = comparable(table, METHODS)
    high = fair[fair["actual"] > HIGH_POLLUTION]
    metrics = {f"mae_{m}": (fair[m] - fair["actual"]).abs().mean() for m in METHODS}
    metrics |= {f"mae_high_{m}": (high[m] - high["actual"]).abs().mean() for m in METHODS}
    return {**metrics, "range_coverage": coverage(fair)}


def model_report(results: ModelResults, compared: pd.DataFrame) -> str:
    fair = comparable(results.table, METHODS).sort_values(["station_id", "target_date"])
    high = fair[fair["actual"] > HIGH_POLLUTION]
    winter = pd.Series("Before: no full winter to learn from", index=fair.index).mask(
        fair["target_date"] >= FULL_WINTER_FROM, "After: one full winter to learn from"
    )
    lines = [
        "# Model backtest",
        "",
        "Created by `uv run python -m aqi.model.backtest`. Do not edit by hand.",
        "",
        f"- Target days: {fair['target_date'].min()} to {fair['target_date'].max()}. The model"
        " is retrained for each month on earlier days only.",
        "- Numbers are mean absolute error (MAE) in µg/m³. Lower is better.",
        "- `model` uses weather forecasts. `model_no_weather` is the same without them.",
        "- All methods are scored on the same station-days.",
        "- Tables after the first two cover all months, including those used to choose.",
        "- The data holds one full winter (2025-26) and part of the next.",
        "- This assumes readings arrive on time. Late live data would make real results worse.",
        "",
        *final_check_section(fair),
        *versions_section(compared),
        *error_sections(fair, METHODS),
        *section("Before and after October 2026", score(fair, METHODS, winter), "Test period"),
        "## Bias on high-pollution days",
        "",
        f"On days above {HIGH_POLLUTION} µg/m³, the average forecast minus the real value was"
        f" {(high['model'] - high['actual']).mean():+.1f} µg/m³ for the model and"
        f" {(high['persistence'] - high['actual']).mean():+.1f} for persistence."
        " Negative means too low.",
        "",
        *range_section(fair, results.unadjusted),
    ]
    return "\n".join(lines)


def save(report: str, path: Path) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(report, encoding="utf-8", newline="\n")
    print(f"{report}\nSaved {path}\n")


def main() -> None:
    table = load_table()
    tested = table[table["target_date"] >= FIRST_TEST_MONTH].dropna(subset=["actual"])
    save(baseline_report(tested, list(baselines.BASELINES)), BASELINE_REPORT)
    save(model_report(run_model(table), compare_versions(table)), MODEL_REPORT)


if __name__ == "__main__":
    main()
