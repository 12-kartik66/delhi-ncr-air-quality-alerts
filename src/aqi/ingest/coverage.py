"""Coverage report and go/no-go check (SPEC section 2).

Run with: uv run python -m aqi.ingest.coverage
"""

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from aqi.ingest import openaq

START = date(2025, 3, 1)
MIN_HOURS_PCT = 70
MIN_STATIONS = 5
MIN_HOURS_PER_DAY = 16
REPORT = Path("reports/coverage.md")


def summarise(hourly: pd.Series, start: date, end: date) -> dict[str, float | int]:
    """Coverage between two Indian calendar days, both included."""
    first = pd.Timestamp(start, tz=openaq.IST)
    stop = pd.Timestamp(end + timedelta(days=1), tz=openaq.IST)
    index = hourly.index[(hourly.index >= first) & (hourly.index < stop)]
    days = pd.date_range(start, end, freq="D").date
    per_day = pd.Series(1, index=index.date).groupby(level=0).sum().reindex(days, fill_value=0)
    usable = per_day >= MIN_HOURS_PER_DAY
    # Longest run of days in a row that have no usable daily average.
    longest_gap = int((~usable).groupby(usable.cumsum()).sum().max())
    return {
        "hours_pct": 100 * len(index) / (24 * len(days)),
        "usable_days": int(usable.sum()),
        "usable_days_pct": 100 * usable.mean(),
        "longest_gap_days": longest_gap,
    }


def to_markdown(table: pd.DataFrame, start: date, end: date) -> str:
    passed = int((table["hours_pct"] >= MIN_HOURS_PCT).sum())
    verdict = "GO" if passed >= MIN_STATIONS else "NO-GO"
    lines = [
        "# PM2.5 data coverage",
        "",
        "Created by `uv run python -m aqi.ingest.coverage`. Do not edit by hand.",
        "",
        f"- Period: {start} to {end} (Indian days, {(end - start).days + 1} days)",
        f"- An hour counts if it has at least one reading of 0 or more. A day is usable with"
        f" {MIN_HOURS_PER_DAY} or more hours.",
        "- Spike and stuck-sensor checks are not applied yet, so final coverage may be lower.",
        f"- **{verdict}: {passed} of {len(table)} stations have at least {MIN_HOURS_PCT}%"
        f" of hours (need {MIN_STATIONS}).**",
        "",
        "| Station | City | OpenAQ ID | Hours | Usable days | Longest gap (days) | Pass |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in table.sort_values("hours_pct", ascending=False).itertuples():
        lines.append(
            f"| {r.name} | {r.city} | {r.id} | {r.hours_pct:.1f}% | {r.usable_days}"
            f" ({r.usable_days_pct:.1f}%) | {r.longest_gap_days} |"
            f" {'yes' if r.hours_pct >= MIN_HOURS_PCT else 'no'} |"
        )
    return "\n".join([*lines, "", "Data: OpenAQ and the original station owners (CC BY 4.0).", ""])


def main() -> None:
    with openaq.make_client() as client:
        files = openaq.list_files(client, [c.id for c in openaq.CANDIDATES], START)
        print(f"{sum(map(len, files.values()))} daily files listed", flush=True)
        print(f"{openaq.download(client, [k for v in files.values() for k in v])} downloaded")
    # A day's last hour can sit in the next day's file, so stop one day before the newest.
    end = max(openaq.key_date(k) for v in files.values() for k in v) - timedelta(days=1)
    rows = []
    for c in openaq.CANDIDATES:
        hourly = openaq.to_hourly(openaq.read_station(files[c.id]))
        rows.append({"id": c.id, "name": c.name, "city": c.city, **summarise(hourly, START, end)})
    report = to_markdown(pd.DataFrame(rows), START, end)
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(report, encoding="utf-8", newline="\n")
    print(f"Saved {REPORT}")


if __name__ == "__main__":
    main()
