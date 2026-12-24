"""Store trained models in the repo, and load the one that is live.

    models/current.txt        name of the live model
    models/<name>/p10.txt     LightGBM files, one per quantile
    models/<name>/info.json   features, training end date and range adjustment

Going back to an older model means changing one line in current.txt.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import lightgbm as lgb
import pandas as pd

from aqi.model.calibrate import adjust
from aqi.model.train import QUANTILES, Models, predict

ROOT = Path(__file__).resolve().parents[3] / "models"


@dataclass(frozen=True)
class LiveModel:
    name: str
    models: Models
    info: dict

    def forecast(self, table: pd.DataFrame) -> pd.DataFrame:
        """p10, p50 and p90 in µg/m³, with the range adjustment applied."""
        raw = predict(self.models, table, self.info["features"])
        return adjust(raw, self.info["range_adjustment"])


def save(name: str, models: Models, info: dict, root: Path = ROOT) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    for quantile, model in models.items():
        text = model.booster_.model_to_string()
        (folder / f"{quantile}.txt").write_text(text, encoding="utf-8", newline="\n")
    (folder / "info.json").write_text(
        json.dumps(info, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return folder


def current_name(root: Path = ROOT) -> str | None:
    path = root / "current.txt"
    return path.read_text(encoding="utf-8").strip() if path.exists() else None


def set_current(name: str, root: Path = ROOT) -> None:
    if not (root / name / "info.json").exists():
        raise ValueError(f"No saved model called {name}")
    (root / "current.txt").write_text(name + "\n", encoding="utf-8", newline="\n")


def load_current(root: Path = ROOT) -> LiveModel:
    name = current_name(root)
    if name is None:
        raise RuntimeError("No live model. Run: uv run python -m aqi.model.train")
    folder = root / name
    models = {
        q: lgb.Booster(model_str=(folder / f"{q}.txt").read_text(encoding="utf-8"))
        for q in QUANTILES
    }
    return LiveModel(name, models, json.loads((folder / "info.json").read_text(encoding="utf-8")))
