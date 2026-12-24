# Model backtest

Created by `uv run python -m aqi.model.backtest`. Do not edit by hand.

- Target days: 2025-10-01 to 2026-12-20. The model is retrained for each month on earlier days only.
- Numbers are mean absolute error (MAE) in µg/m³. Lower is better.
- `model` uses weather forecasts. `model_no_weather` is the same without them.
- All methods are scored on the same station-days.
- Tables after the first two cover all months, including those used to choose.
- The data holds one full winter (2025-26) and part of the next.
- This assumes readings arrive on time. Late live data would make real results worse.

## Final check

| Group | Station-days | persistence | seven_day | model_no_weather | model |
|---|---|---|---|---|---|
| All days | 809 | 26.1 | 30.3 | 25.4 | 24.8 |
| Days above 120 µg/m³ | 233 | 41.8 | 50.0 | 42.6 | 40.3 |

Target days from 2026-09-01, not used to choose the version. MAE is lower than persistence by 1.3 (95% range -0.3 to 3.0, resampling whole weeks).

These months are not perfectly unseen: the first model's scores for them were known before the new versions were designed. Live forecasts are the only fully unseen test.

## Choosing the version

MAE on 2025-10-01 to 2026-08-31 only (2542 station-days). The rule, set in advance: lowest overall MAE wins.

| Version | Description | Overall | Above 120 µg/m³ |
|---|---|---|---|
| persistence | Baseline | 27.35 | 46.95 |
| seven_day | Baseline | 27.81 | 49.96 |
| levels | First model: raw pollution levels | 27.42 | 54.24 |
| relative | Relative pollution features | 25.36 | 45.36 |
| **relative_simple** (chosen) | Relative, with simpler trees | 24.90 | 44.03 |
| relative_no_season | Relative, without day of year | 25.45 | 45.73 |
| relative_no_season_simple | Relative, without day of year, simpler trees | 24.94 | 44.04 |

## Overall

| Group | Station-days | persistence | seven_day | model_no_weather | model |
|---|---|---|---|---|---|
| All | 3351 | 27.0 | 28.4 | 25.4 | 24.9 |

## High-pollution days

| Real value | Station-days | persistence | seven_day | model_no_weather | model |
|---|---|---|---|---|---|
| 120 µg/m³ or below | 2354 | 19.1 | 19.3 | 17.2 | 17.1 |
| Above 120 µg/m³ | 997 | 45.7 | 50.0 | 44.5 | 43.2 |

## By season

| Season | Station-days | persistence | seven_day | model_no_weather | model |
|---|---|---|---|---|---|
| Post-monsoon (Oct-Nov) | 910 | 33.0 | 38.0 | 31.7 | 32.6 |
| Winter (Dec-Feb) | 755 | 41.1 | 41.8 | 39.6 | 37.2 |
| Pre-monsoon (Mar-May) | 779 | 22.2 | 21.1 | 19.2 | 18.2 |
| Monsoon (Jun-Sep) | 907 | 13.5 | 14.0 | 12.4 | 12.6 |

## By station

| Station | Station-days | persistence | seven_day | model_no_weather | model |
|---|---|---|---|---|---|
| DTU, Delhi | 365 | 26.9 | 29.1 | 25.1 | 23.9 |
| Vasundhara, Ghaziabad | 281 | 30.1 | 29.8 | 27.2 | 26.5 |
| Dwarka Sector 8, Delhi | 362 | 25.9 | 27.3 | 24.5 | 24.3 |
| Sector 1, Noida | 295 | 28.8 | 28.5 | 27.1 | 26.3 |
| Knowledge Park V, Greater Noida | 357 | 31.4 | 30.2 | 27.7 | 26.5 |
| US Embassy, Delhi | 383 | 23.6 | 27.1 | 23.6 | 23.3 |
| Nehru Nagar, Delhi | 365 | 28.0 | 30.4 | 27.0 | 26.5 |
| Sector 11, Faridabad | 296 | 29.6 | 30.7 | 27.6 | 27.5 |
| Sanjay Nagar, Ghaziabad | 352 | 23.0 | 28.0 | 21.9 | 22.2 |
| Gwal Pahari, Gurugram | 295 | 24.3 | 23.0 | 22.5 | 22.6 |

## By test month

| Month | Station-days | persistence | seven_day | model_no_weather | model |
|---|---|---|---|---|---|
| 2025-10 | 251 | 27.1 | 30.4 | 24.8 | 25.4 |
| 2025-11 | 237 | 41.1 | 49.5 | 41.5 | 44.6 |
| 2025-12 | 278 | 54.5 | 53.4 | 52.9 | 48.8 |
| 2026-01 | 164 | 45.8 | 49.8 | 43.9 | 43.5 |
| 2026-02 | 170 | 24.6 | 22.1 | 20.5 | 20.6 |
| 2026-03 | 272 | 24.7 | 24.6 | 21.6 | 18.6 |
| 2026-04 | 262 | 26.5 | 21.2 | 21.2 | 22.1 |
| 2026-05 | 245 | 15.0 | 17.0 | 14.5 | 13.7 |
| 2026-06 | 175 | 16.7 | 13.6 | 14.4 | 13.7 |
| 2026-07 | 255 | 14.3 | 14.2 | 12.9 | 13.0 |
| 2026-08 | 233 | 9.8 | 9.2 | 9.1 | 9.5 |
| 2026-09 | 244 | 14.0 | 18.6 | 13.7 | 14.3 |
| 2026-10 | 177 | 22.3 | 22.1 | 20.3 | 17.9 |
| 2026-11 | 245 | 38.9 | 46.0 | 37.3 | 39.1 |
| 2026-12 | 143 | 29.5 | 33.5 | 31.3 | 26.9 |

## Before and after October 2026

| Test period | Station-days | persistence | seven_day | model_no_weather | model |
|---|---|---|---|---|---|
| Before: no full winter to learn from | 2786 | 26.2 | 27.0 | 24.3 | 24.0 |
| After: one full winter to learn from | 565 | 31.3 | 35.4 | 30.5 | 29.4 |

## Bias on high-pollution days

On days above 120 µg/m³, the average forecast minus the real value was -11.5 µg/m³ for the model and -12.0 for persistence. Negative means too low.

## 80% range

Share of real values inside the range. The goal is about 80%.

| Group | Station-days | Before adjusting | After adjusting | Average width (µg/m³) |
|---|---|---|---|---|
| All | 3351 | 73% | 80% | 89 |
| 120 µg/m³ or below | 2354 | 71% | 78% | 58 |
| Above 120 µg/m³ | 997 | 76% | 85% | 164 |
| Post-monsoon (Oct-Nov) | 910 | 75% | 85% | 134 |
| Winter (Dec-Feb) | 755 | 77% | 84% | 132 |
| Pre-monsoon (Mar-May) | 779 | 72% | 75% | 54 |
| Monsoon (Jun-Sep) | 907 | 68% | 77% | 39 |
