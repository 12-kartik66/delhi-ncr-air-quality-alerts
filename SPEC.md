# Delhi NCR Air Quality Alerts: Technical Spec

## 1. Goal

**At 18:00 IST each day, predict tomorrow's average PM2.5 (00:00-23:59 IST) per station.**

| Requirement | Target (to be measured, not assumed) |
|---|---|
| Accuracy | Lower MAE than persistence in a time-based backtest |
| Uncertainty | The 80% range contains the real value about 80% of the time |
| Alerts | Report precision and recall on days above 120 µg/m³ |
| Reliability | A failed or repeated job never sends duplicate alerts |
| Honesty | The dashboard shows past forecasts next to what really happened |

**Out of scope for v1:** predictions between stations, hourly forecasts, other pollutants,
deep learning, a mobile app.

## 2. Data sources

| Source | Use | Notes checked in Dec 2026 |
|---|---|---|
| OpenAQ API v3 | Latest station readings | Free API key, 60 requests/min and 2,000/hour |
| OpenAQ archive on AWS S3 | Past readings | Daily CSV files, no AWS account needed |
| Open-Meteo Previous Runs API | Archived weather forecasts | From January 2024, no key, non-commercial use |

- Start with 8-10 stations covering Delhi, Gurugram, Faridabad, Noida and Ghaziabad.
- Choose stations by data coverage, not by how famous they are.
- Credit OpenAQ, the original station owners and Open-Meteo (CC BY 4.0) in the app.

**Go/no-go check in M1:** if fewer than 5 stations have at least 70% of hours available
since 1 March 2025, stop and discuss other sources with me.

The first version of this check used January 2024 and **failed**: OpenAQ has no CPCB data
for our stations from January 2024 to 18 February 2025. We agreed to start on 1 March 2025.
Faridabad (Sector 11) is an agreed exception to the 70% rule, so the city is covered.

### Cleaning rules

- Reject an hour, keep its raw value and record the reason, if any of these is true:
  - `not_positive`: a reading is 0 or below. Clean air in NCR is never exactly 0.
  - `too_high`: a reading is 900 µg/m³ or more. In our data most of these came while other
    stations were low, and codes such as 1191 and 1588 repeat across stations. This also
    drops some possibly real readings on Diwali night, so those days may be understated.
  - `spike`: one hour is over 3 times both neighbours and at least 150 µg/m³ above them.
  - `stuck`: the same value for 6 hours or more.
- The spike and stuck rules use later hours. When building features, clean only the hours
  known at the cutoff.
- A daily average needs at least **16 valid hours**. Otherwise it is missing.
- OpenAQ archive timestamps mark the **end** of the period. We store the **start** of each
  hour, in UTC. Hours follow the Indian clock, so they start at half past in UTC.
- CPCB data arrives every 15 minutes. Average it into hours first. An hour counts if it has
  at least one valid reading.

## 3. The leakage trap (read this twice)

Tomorrow's weather strongly affects pollution. But at 18:00 today we only have a
*forecast* of it. Training on the weather that really happened gives great backtest
scores that disappear in production.

So train on archived forecasts. The time offset matters too:

- `previous_day_1` is the forecast made about 24 hours before each hour.
- For tomorrow at 23:00, that means it was made **today at 23:00**, after our 18:00 run.
- That is a leak. **Use `previous_day_2`**, which was always available by 18:00.

Use the same `previous_day_2` fields live in v1, so training and production match.
In M1, check that the API returns them for tomorrow. If not, tell me before continuing.

## 4. Features

All features use data up to 18:00 IST on the forecast day.

| Group | Features |
|---|---|
| Recent pollution | Mean of last 6h, 24h and 72h, last 24h maximum, change against the day before |
| Weather forecast for tomorrow | Wind speed, wind direction as sine and cosine, temperature, humidity, rain |
| Neighbours | Average of the other NCR stations over the last 24h |
| Calendar | Day of year as sine and cosine, weekday, days to Diwali |
| Station | Station ID as a category |

The model gets the recent-pollution and neighbour features **divided by the last 24 hours'
average**, and predicts tomorrow relative to that average. Raw levels failed in M3: a model
trained in summer expected high winter pollution to drop.

Low wind and a shallow boundary layer trap pollution near the ground. The Previous Runs API
returned no boundary layer height when checked in Dec 2026, so v1 leaves it out. Do not
replace it with observed values: that would be a leak.

## 5. Model

1. **Baseline A, persistence:** tomorrow equals the last 24 hours' average.
2. **Baseline B:** average of the last 7 days.
3. **Main model:** one LightGBM model for all stations, with quantiles 0.1, 0.5 and 0.9.

Sort the three quantiles so they never cross. If the 80% range is badly calibrated,
adjust its width using a separate later period, not the test period.

### Backtest

Use **rolling-origin** evaluation: train on the past, test on the next month, move forward.

```
Train: Mar 2025 ... Sep 2025              -> Test: Oct 2025
Train: Mar 2025 ... Oct 2025              -> Test: Nov 2025
Train: Mar 2025 ... Nov 2025              -> Test: Dec 2025   and so on
```

Report MAE per station, per season and on days above 120 µg/m³. Winter results matter
most. State clearly that the data holds only one full winter (2025-26) plus part of the
next, so only tests from October 2026 have a full past winter to learn from.

## 6. Categories and alerts

```python
CATEGORIES = [
    (30, "Good"),
    (60, "Satisfactory"),
    (90, "Moderate"),
    (120, "Poor"),
    (250, "Very Poor"),
]


def category(pm25_24h: float) -> str:
    """Indian PM2.5 category for a 24-hour average in µg/m³."""
    for limit, name in CATEGORIES:
        if pm25_24h <= limit:
            return name
    return "Severe"


def alert_level(p50: float, p90: float, threshold: float = 120) -> str | None:
    if p50 > threshold:
        return "likely"
    if p90 > threshold:
        return "possible"
    return None
```

The official AQI combines several pollutants, so ours is a **PM2.5 category** only.

Example message:

> Gurugram, Gwal Pahari: air is **likely to be Very Poor** tomorrow (24 Dec).
> Expected PM2.5: 165 µg/m³, range 120-230. Reply /stop to unsubscribe.

- Build one `Notifier` interface. Start with **Telegram**, then add WhatsApp as a
  second adapter.
- Users choose a station and either "likely only" or "likely and possible".
- One alert per user, station and date, enforced by a **unique constraint**.
- Record the alert as `pending` before sending. Retry failures up to 3 times.
- A crash between sending and saving can still cause one duplicate. Document this limit.

## 7. Architecture

```
OpenAQ ------\
              > ingest -> PostgreSQL -> daily forecast (18:00 IST) -> alerts
Open-Meteo --/                |                   |
                              |                   +-> forecasts table
                              +-> next day: compare forecast with reality
                                                  |
                    React dashboard <- FastAPI <--+
```

Scheduled GitHub Actions run the jobs, because it is free and visible to recruiters.
Scheduled runs can start late, so each job checks what is missing and catches up. A late run
uses the same 18:00 data. Readings and real values catch up for 10 days, but a forecast is
never written for a day that is already over: a missed forecast stays missing.
If the latest readings are more than 6 hours old, mark the forecast `stale` and do not
send alerts based on it.

## 8. API

| Method and path | Purpose |
|---|---|
| `GET /v1/stations` | Stations with latest reading |
| `GET /v1/stations/{id}/forecast` | Tomorrow's forecast, range and category |
| `GET /v1/stations/{id}/history?days=30` | Past forecasts against real values |
| `GET /v1/model/performance` | Live MAE against persistence |
| `POST /webhooks/telegram` | Subscribe, change, stop (verify the secret token) |
| `GET /health` | Status and age of the latest data |

## 9. Database tables

- **stations:** id, name, city, lat, lon, active
- **readings:** station_id, ts_utc, pm25, raw_value, quality_flag. Unique (station_id, ts_utc)
- **weather_forecasts:** station_id, valid_ts_utc, lead_days, values. Unique on the first three
- **forecasts:** station_id, target_date, p10, p50, p90, model_version, stale, actual,
  issued_at, data_cutoff (prove the forecast was made before the result).
  Unique (station_id, target_date, model_version)
- **subscribers:** id, channel, address, station_id, level, active
- **alerts:** subscriber_id, station_id, target_date, status, attempts, sent_at.
  Unique (subscriber_id, station_id, target_date)

Store the least personal data possible, and delete the address when someone unsubscribes.

## 10. Monitoring and retraining

- **Data:** reading age, missing hours, stuck sensors.
- **Model:** 14-day MAE against persistence, range coverage, feature drift.
- **Retraining:** monthly. Compare the new model with the current one on the most recent
  30 days, which neither has trained on. Promote only if it is better, and keep the old
  one for rollback.

## 11. Folder structure

```
air-quality-alerts/
  CLAUDE.md  SPEC.md  PLAN.md  README.md
  pyproject.toml  docker-compose.yml  .env.example
  .github/workflows/   ci, daily, retrain
  src/aqi/
    ingest/    openaq, weather, clean, backfill
    features/  build
    model/     baselines, backtest, train, registry
    jobs/      daily_forecast, send_alerts, score_yesterday
    notify/    base, telegram, whatsapp
    api/       main, routes, schemas
  dashboard/   React + Vite
  tests/
  reports/
```
