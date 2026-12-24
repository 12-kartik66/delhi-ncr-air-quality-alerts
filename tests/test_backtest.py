from datetime import date

import pandas as pd

from aqi.model import backtest
from aqi.model.backtest import SEASON_OF_MONTH, comparable, make_folds, score


def test_folds_never_train_on_a_day_that_was_not_finished():
    folds = list(make_folds(date(2025, 10, 1), date(2025, 12, 20)))
    assert [(f.train_end, f.test_start, f.test_end) for f in folds] == [
        (date(2025, 9, 29), date(2025, 10, 1), date(2025, 10, 31)),
        (date(2025, 10, 30), date(2025, 11, 1), date(2025, 11, 30)),
        (date(2025, 11, 29), date(2025, 12, 1), date(2025, 12, 20)),
    ]


def test_every_month_has_a_season():
    assert set(SEASON_OF_MONTH) == set(range(1, 13))


def test_methods_are_compared_on_the_same_days():
    table = pd.DataFrame(
        {
            "station_id": [1, 1, 2],
            "actual": [100.0, 100.0, 50.0],
            "a": [90.0, 0.0, 60.0],
            "b": [120.0, None, 50.0],  # b has no forecast for day 2, so a is not judged on it
        }
    )
    result = score(comparable(table, ["a", "b"]), ["a", "b"], "station_id")
    assert result.loc[1].to_dict() == {"a": 10, "b": 20, "days": 1}
    assert result.loc[2].to_dict() == {"a": 10, "b": 0, "days": 1}


def test_comparing_versions_never_sees_the_final_check_months(monkeypatch):
    seen = []

    def fake_fit(train, features, params, quantiles):
        seen.extend(train["target_date"])

    def fake_predict(models, test, features):
        seen.extend(test["target_date"])
        return pd.DataFrame({"p50": 1.0}, index=test.index)

    monkeypatch.setattr(backtest, "fit", fake_fit)
    monkeypatch.setattr(backtest, "predict", fake_predict)
    days = pd.date_range("2025-03-01", "2026-12-20", freq="D").date
    result = backtest.compare_versions(pd.DataFrame({"target_date": days}))
    assert max(seen) == max(result["target_date"]) == date(2026, 8, 31)


def test_today_is_not_treated_as_a_finished_day():
    days = [date(2026, 12, 24), date(2026, 12, 25)]
    table = pd.DataFrame({"target_date": days, "actual": [100.0, 90.0]})
    result = backtest.hide_unfinished(table, today=date(2026, 12, 25))
    assert result["actual"].notna().tolist() == [True, False]
