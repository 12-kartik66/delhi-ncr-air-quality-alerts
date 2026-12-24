"""Rolling-origin backtest: train on the past, test on the next month, move forward.

Run with: uv run python -m aqi.model.backtest
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from aqi.db import get_engine
from aqi.ingest.openaq import STATIONS
from aqi.model import baselines
from aqi.model.data import cutoff_for, daily_targets, known_at, load_hours

FIRST_TEST_MONTH = date(2025, 10, 1)
HIGH_POLLUTION = 120  # µg/m³
REPORT = Path("reports/baselines.md")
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


def baseline_table(hours_by_station: dict[int, pd.DataFrame], first: date) -> pd.DataFrame:
    """One row per station and target day: both baseline forecasts and the real value."""
    rows = []
    for station_id, hours in hours_by_station.items():
        targets = daily_targets(hours).dropna()
        for day, actual in targets[targets.index >= first].items():
            cutoff = cutoff_for(day)
            known = known_at(hours, cutoff, baselines.LOOKBACK_HOURS)
            forecast = baselines.predict(known, cutoff)
            rows.append(
                {"station_id": station_id, "target_date": day, "actual": actual, **forecast}
            )
    return pd.DataFrame(rows)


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


def make_report(table: pd.DataFrame, methods: list[str]) -> str:
    fair = comparable(table, methods).sort_values("target_date")
    names = {s.id: f"{s.name}, {s.city}" for s in STATIONS}
    dates = pd.to_datetime(fair["target_date"])
    level = (fair["actual"] > HIGH_POLLUTION).map(
        {True: f"Above {HIGH_POLLUTION} µg/m³", False: f"{HIGH_POLLUTION} µg/m³ or below"}
    )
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
        *section("Overall", score(fair, methods, pd.Series("All", index=fair.index)), "Group"),
        *section("High-pollution days", score(fair, methods, level).sort_index(), "Real value"),
        *section("By season", score(fair, methods, dates.dt.month.map(SEASON_OF_MONTH)), "Season"),
        *section("By station", score(fair, methods, fair["station_id"].map(names)), "Station"),
        *section("By test month", score(fair, methods, dates.dt.strftime("%Y-%m")), "Month"),
    ]
    return "\n".join(lines)


def main() -> None:
    with get_engine().connect() as conn:
        hours = load_hours(conn)
    # Baselines learn nothing, so every fold gives the same forecasts as one pass over all
    # test days. The model in M3 is retrained for each fold from make_folds().
    table = baseline_table(hours, FIRST_TEST_MONTH)
    report = make_report(table, list(baselines.BASELINES))
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(report, encoding="utf-8", newline="\n")
    print(report)
    print(f"Saved {REPORT}")


if __name__ == "__main__":
    main()
