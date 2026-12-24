# Baseline backtest

Created by `uv run python -m aqi.model.backtest`. Do not edit by hand.

- Target days: 2025-10-01 to 2026-12-20
- Numbers are mean absolute error (MAE) in µg/m³. Lower is better.
- `persistence`: average of the last 24 hours. `seven_day`: average of the last 7 days.
- Forecasts use only hours finished by 18:00 IST the day before.
- This assumes readings arrive on time. Late live data would make real results worse.
- 491 of 3842 station-days are left out because a baseline had too little recent data.

## Overall

| Group | Station-days | persistence | seven_day |
|---|---|---|---|
| All | 3351 | 27.0 | 28.4 |

## High-pollution days

| Real value | Station-days | persistence | seven_day |
|---|---|---|---|
| 120 µg/m³ or below | 2354 | 19.1 | 19.3 |
| Above 120 µg/m³ | 997 | 45.7 | 50.0 |

## By season

| Season | Station-days | persistence | seven_day |
|---|---|---|---|
| Post-monsoon (Oct-Nov) | 910 | 33.0 | 38.0 |
| Winter (Dec-Feb) | 755 | 41.1 | 41.8 |
| Pre-monsoon (Mar-May) | 779 | 22.2 | 21.1 |
| Monsoon (Jun-Sep) | 907 | 13.5 | 14.0 |

## By station

| Station | Station-days | persistence | seven_day |
|---|---|---|---|
| DTU, Delhi | 365 | 26.9 | 29.1 |
| Vasundhara, Ghaziabad | 281 | 30.1 | 29.8 |
| Dwarka Sector 8, Delhi | 362 | 25.9 | 27.3 |
| Sector 1, Noida | 295 | 28.8 | 28.5 |
| Knowledge Park V, Greater Noida | 357 | 31.4 | 30.2 |
| US Embassy, Delhi | 383 | 23.6 | 27.1 |
| Nehru Nagar, Delhi | 365 | 28.0 | 30.4 |
| Sector 11, Faridabad | 296 | 29.6 | 30.7 |
| Sanjay Nagar, Ghaziabad | 352 | 23.0 | 28.0 |
| Gwal Pahari, Gurugram | 295 | 24.3 | 23.0 |

## By test month

| Month | Station-days | persistence | seven_day |
|---|---|---|---|
| 2025-10 | 251 | 27.1 | 30.4 |
| 2025-11 | 237 | 41.1 | 49.5 |
| 2025-12 | 278 | 54.5 | 53.4 |
| 2026-01 | 164 | 45.8 | 49.8 |
| 2026-02 | 170 | 24.6 | 22.1 |
| 2026-03 | 272 | 24.7 | 24.6 |
| 2026-04 | 262 | 26.5 | 21.2 |
| 2026-05 | 245 | 15.0 | 17.0 |
| 2026-06 | 175 | 16.7 | 13.6 |
| 2026-07 | 255 | 14.3 | 14.2 |
| 2026-08 | 233 | 9.8 | 9.2 |
| 2026-09 | 244 | 14.0 | 18.6 |
| 2026-10 | 177 | 22.3 | 22.1 |
| 2026-11 | 245 | 38.9 | 46.0 |
| 2026-12 | 143 | 29.5 | 33.5 |
