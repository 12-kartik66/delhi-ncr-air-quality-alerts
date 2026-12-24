import pytest

from aqi.model import registry
from aqi.model.train import fit
from tests.test_model import FEATURES, make_table


def test_saved_model_gives_the_same_forecast(tmp_path):
    table = make_table()
    models = fit(table, FEATURES)
    info = {"features": FEATURES, "range_adjustment": 0.1}
    before = registry.LiveModel("a", models, info).forecast(table)
    registry.save("a", models, info, tmp_path)
    registry.set_current("a", tmp_path)
    after = registry.load_current(tmp_path).forecast(table)
    assert (before == after).all(axis=None)


def test_a_model_that_does_not_exist_cannot_go_live(tmp_path):
    with pytest.raises(ValueError):
        registry.set_current("missing", tmp_path)


def test_the_live_model_in_the_repo_loads():
    model = registry.load_current()
    assert set(model.models) == {"p10", "p50", "p90"}
