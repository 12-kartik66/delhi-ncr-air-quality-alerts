# Delhi NCR Air Quality Alerts: Build Plan

About 56 hours in total, or roughly 6 weeks at 10 hours a week. Hours are rough estimates.

**Short on time?** Do M0-M4, M6 and M8. That is about 42 hours: a live forecast with alerts.

| Week | Milestones |
|---|---|
| 1 | M0, M1 |
| 2 | M2, start M3 |
| 3 | Finish M3, start M4 |
| 4 | Finish M4, start M5 |
| 5 | Finish M5, M6 |
| 6 | M7, M8 |

**Stop for my confirmation after every milestone.**

---

## M0: Setup (3 h)

- [x] Create the repo, `pyproject.toml` with uv, and the folder structure
- [x] Docker Compose with PostgreSQL, plus Alembic
- [x] `.gitignore`, `.env.example`, ruff, pytest, CI workflow

**Done when:** PostgreSQL is healthy, migrations run and CI is green.

## M1: Data (8 h)

- [ ] I create the OpenAQ key and put it in `.env`
- [ ] Coverage report for candidate NCR stations, then the **go/no-go check**
- [ ] Backfill readings from the S3 archive since January 2024
- [ ] Backfill archived weather forecasts with `previous_day_2`
- [ ] Confirm the same weather fields are available live for tomorrow
- [ ] Cleaning rules with tests

**Done when:** running the backfill twice gives the same row count, and a test proves that
midnight IST lands on the correct day.

**Interview question:** How do you deal with missing or faulty sensor data?

## M2: Baselines and backtest (6 h)

- [ ] Rolling-origin backtest code
- [ ] Persistence and 7-day average baselines
- [ ] Results by station, season and high-pollution days

**Done when:** one command prints the baseline table and saves it to `reports/`.

**Interview question:** Why not use normal k-fold cross-validation?

## M3: Forecast model (8 h)

- [ ] Feature builder that takes a cutoff time
- [ ] LightGBM with three quantiles, tracked in MLflow
- [ ] Check the 80% range and adjust it if needed
- [ ] Ablation: without weather, then with weather

**Done when:** the model is compared with both baselines, and a test proves that changing
data after 18:00 does not change any feature.

**Interview question:** Why is training on observed weather a leak?

## M4: Daily pipeline (7 h)

- [ ] Jobs: latest readings, forecast, score yesterday
- [ ] Scheduled GitHub Actions workflow with catch-up
- [ ] Hosted PostgreSQL (check current free-tier limits first)
- [ ] `stale` handling when data is old

**Done when:** it runs unattended for 3 days, and a second manual run creates no duplicates.

**Interview question:** What does idempotent mean, and why do scheduled jobs need it?

## M5: API and dashboard (8 h)

- [ ] FastAPI endpoints from the spec
- [ ] NCR map with stations coloured by forecast category
- [ ] Station page: forecast range, and past forecasts against real values
- [ ] Model performance page, including the bad days

**Done when:** the dashboard shows live data on both phone and desktop.

## M6: Alerts (6 h)

- [ ] `Notifier` interface and Telegram bot with /start, /station, /stop
- [ ] Alert rules, unique constraint, retries and `--dry-run`
- [ ] WhatsApp adapter in test mode
- [ ] Backtest of alert precision and recall

**Done when:** I get a real alert, a second run sends nothing, and a simulated network
error is retried.

**Interview question:** Which is worse here, a false alarm or a missed bad day?

## M7: Monitoring and retraining (6 h)

- [ ] Data freshness, live MAE and coverage checks
- [ ] Alert to me when a check fails
- [ ] Monthly retraining that promotes only a better model
- [ ] Rollback to the previous model with one command

**Done when:** I feed in a deliberately bad model and the pipeline refuses to promote it.

**Interview question:** How would you know your model is getting worse?

## M8: Deploy and README (4 h)

- [ ] Deploy the API and dashboard
- [ ] README: problem, architecture, results, limits, data credits, how to run
- [ ] 2-minute demo video or GIF
- [ ] Three resume bullets using only numbers from `reports/`

**Done when:** a stranger can open the link, understand it and subscribe to an alert.

---

## Later, only if there is time

- Forecast 2 and 3 days ahead
- Compare with a published air quality forecast
- Alerts in Hindi
