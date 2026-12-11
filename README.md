# Flight delays and airport weather (DSCI 551, Fall 2026)

A MySQL database of U.S. domestic flights (BTS on-time performance) joined to
hourly weather at each airport (Open-Meteo), with a query workload, index
experiments, and a Streamlit app for the demo.

## Quick start (macOS)

Needs Python 3.10+ and Docker Desktop (running). From the project folder:

```bash
./start.sh
```

The script creates a virtual environment, installs the packages, starts MySQL
in Docker, and opens the app at **http://localhost:8501**. The app opens on
**Setup**:

1. Pick the months (default January to June 2026).
2. Click **Run all four** (download, transform, weather, load). Progress and the
   log appear under Progress; the step keeps running if you change pages.
3. Click **Run experiments** (about 20-30 min for six months at 3 runs each).
4. Use the other pages for the demo (see DEMO.md).

Stop with Ctrl+C in the terminal; run `./start.sh` again to restart. Data stays
in Docker's volume and in `data/`, so nothing is rebuilt. The sections below
are the same steps from the command line, and the setup without Docker.

## Files

```
start.sh           one-command launcher (venv, packages, MySQL, app)
pipeline.py        download -> transform -> weather -> load
experiments.py     physical-design experiments F1-F4 -> results/
app.py             Streamlit demo app
fw/                pipeline, query, physical-design, and background-job code
sql/schema.sql     schema (baseline physical design)
sql/workload.sql   Q1-Q8 in one file
docs/              ER diagram
DEMO.md            demo script, mapped to the Phase II items
```

## 1. Manual setup

Python 3.10 or newer:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

MySQL 8.x, either option:

* **Docker** (matches `.env.example` as is):
  `docker compose up -d`
* **Homebrew**: `brew install mysql@8.4 && brew services start mysql@8.4`.
  Then set `MYSQL_PASSWORD=` (empty) in `.env`, and add these lines to
  `$(brew --prefix)/etc/my.cnf` and restart (`brew services restart mysql@8.4`):
  ```
  [mysqld]
  local_infile=1
  innodb_buffer_pool_size=1G
  ```

The 1 GB buffer pool matters. With MySQL's default 128 MB, the flight table
and its indexes do not fit in memory, and timings mix disk reads with the plan
differences the experiments are meant to show.

## 2. Build the database

```bash
python pipeline.py all
```

Or step by step:

| step | what it does | time (estimate, 6 months) |
|---|---|---|
| `python pipeline.py download` | 6 BTS monthly zips + OpenFlights/OurAirports files | a few minutes, depends on BTS |
| `python pipeline.py transform` | clean flights, UTC conversion, airports, carriers -> `data/processed/*.csv` | 2 min |
| `python pipeline.py weather` | 1 Open-Meteo request per airport (~350), cached in `data/raw/weather/` | 10-20 min |
| `python pipeline.py load` | create schema, `LOAD DATA LOCAL INFILE`, integrity checks | 1-3 min |

Every download is cached, so any step can be rerun and resumes where it stopped.
`data/processed/load_report.json` records rows read and kept per month, every
dropped-row reason, the airport matching results, load times, and the integrity
checks. The app shows this report.

Weather: a request covering more than two weeks counts as several calls under
Open-Meteo's free tier (600/minute, 5,000/hour, 10,000/day). Six months for
~350 airports comes close to the hourly limit. The script waits out a 429
response and continues; nothing needs to be restarted.

## 3. Run the experiments

```bash
python experiments.py all            # ~20-30 min on 6 months; --runs 3 is faster
python experiments.py F1             # one experiment
python experiments.py restore        # put the baseline indexes back
python experiments.py final          # baseline + the three recommended indexes
```

Recommended final design: (origin_id, flight_date), (tail_number,
sched_dep_utc), (arr_delay). The app's Setup page has the same two buttons.

Results go to `results/experiments.json` and `results/experiments.md`. The
markdown file has every table and every `EXPLAIN ANALYZE` plan, ready for the
final report.

| | query | compares |
|---|---|---|
| F1 | Q2 | no index, (origin_id), (flight_date), (origin_id, flight_date), (flight_date, origin_id); hub vs small airport; 1 day vs all months |
| F1-sweep | Q2 | INDEX(flight_date) with growing date ranges: optimizer's choice vs FORCE INDEX vs table scan |
| F2 | Q8 | filesort vs (arr_delay) vs (flight_date); LIMIT 10 with joins, LIMIT 10 without joins, no LIMIT; priority-queue use from the optimizer trace |
| F2-sort | Q8 | sort_buffer_size 32 KB to 8 MB vs Sort_merge_passes |
| F3 | Q4 | eq_ref nested-loop join on the weather primary key vs hash join on an unindexed copy; join_buffer_size |
| F4 | Q6 | (tail_number), (tail_number, sched_dep_utc), covering index |

Timing method: one warm-up run, then the median of `--runs` runs (default 5),
read from the root operator of `EXPLAIN ANALYZE`. That is server time, so
network transfer and Python are excluded. `EXPLAIN ANALYZE` adds per-row timer
overhead, so compare designs with each other, not with wall-clock numbers.

F1 drops the origin foreign key before testing: InnoDB requires an index on
every foreign-key column and creates one automatically, so with the FK in place
the "no index" design would still have INDEX(origin_id). The FK is restored
when the experiment ends.

## 4. Run the app

```bash
streamlit run app.py
```

Pages: **Setup** (run any pipeline step or the experiments, with live log),
**Data and database** (pipeline report, table sizes, schema, one flight
joined across all tables), **Query workload** (Q1-Q8 with inputs, results,
EXPLAIN and EXPLAIN ANALYZE), **Index Lab** (apply a design live, rerun, compare
runs), **Recorded results** (output of `experiments.py`).

## Changes from the proposal

* The natural-key `UNIQUE` index is (carrier_code, flight_number, flight_date,
  origin_id) instead of starting with flight_date. With carrier_code first it
  also serves the carrier foreign key, and the baseline has no index that leads
  with flight_date, which would otherwise hide the F1 and F2 comparisons.
* Added `sched_dep_local_hour` to `flight` for Q5 (local hour of day), so the
  query does not depend on MySQL's time-zone tables being installed.
* Added `coord_source` to `airport`: airports missing from OpenFlights take
  coordinates from OurAirports and a time zone computed from those coordinates.
* `flight_id` is INT UNSIGNED (4 bytes) rather than BIGINT. It is stored in
  every secondary index entry, and 4 bytes covers billions of rows.
* Scheduled arrival in UTC is scheduled departure in UTC plus BTS's scheduled
  elapsed time, which avoids guessing the arrival date for overnight flights.

## Troubleshooting

* `Loading local data is disabled`: the server needs `local_infile=1` (see setup).
* `cryptography package is required`: `pip install cryptography`.
* BTS download fails or returns HTML: download the month in a browser from
  `https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2026_1.zip`
  (change year and month) and save it as `data/raw/bts/ontime_2026_1.zip`.
* Fewer months to save time: set `MONTHS=2026-01,2026-02,2026-03` in `.env` and
  rerun `transform`, `weather`, and `load`.
