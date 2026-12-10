# Project 2 – Warehouse implementation and ETL

Airflow loads anonymised point-of-sale (POS) XML exports and hourly weather
observations into PostgreSQL. dbt turns them into the star schema from
[Project 1](../project1/README.md), using a medallion layout:

| Layer | Schema | Built by | Contents |
| --- | --- | --- | --- |
| Bronze | `bronze` | Airflow (Python) | POS sales lines, POS payments, hourly weather, load errors |
| Silver | `silver` | dbt (views) | Typed and renamed sales lines, discounts, payments, weather in local time; seeds |
| Gold | `dw` | dbt (tables) | Facts and dimensions of the star schema |

Airflow stores its metadata in a separate PostgreSQL database. The setup follows
the course's `04_dbt` practice.

## Current status

| Assignment section | Implemented and verified |
| --- | --- |
| **2.1 Data ingestion** | Two sources: daily POS XML files (`load_pos_sales`) and hourly weather from the Environment Agency API (`load_weather_hourly`). Both take date parameters and are idempotent (each file or day is replaced in one transaction). POS files are validated against an XSD before loading; invalid files are quarantined. |
| **2.2 Data storage** | PostgreSQL with separate `bronze`, `silver` and `dw` schemas. Facts are incremental by day. |
| **2.3 Transformation** | dbt builds 4 silver views, 4 facts and 7 dimensions, a product snapshot (SCD2) and 4 seeds. 80 tests; every model and column is documented in YAML. A clean run from empty volumes passes all of them. |
| **2.4 Orchestration** | `daily_warehouse` runs POS validation, POS loading, weather loading and `dbt build` sequentially for a required `batch_date`. A complete run passed all 80 dbt data tests with no warnings or errors. |

## Start the stack

1. Start Docker with the Compose plugin. From the repository root, enter
   `project2` and create your local configuration.

   ```sh
   cd project2
   test -e .env || cp .env.example .env
   ```

2. Unpack the anonymised POS export next to the repository, so that the files
   are in `../../anonymiseeritud_v2/pood_YYMMDD_1.xml.gz` relative to `project2`.
   `POS_XML_HOST_DIR` in `.env` points there; set an absolute path if your files
   are elsewhere. Docker mounts the folder read-only at `/data/pos`, and it must
   exist before startup. The files are not in the repository.

   `POS_QUARANTINE_HOST_DIR` (default `../../quarantine`) is a writable folder for
   files that fail validation. Compose creates it if it does not exist.

   Since the data is somewhat delicate, we cannot make the data fully publicly available. Ask for access to the data by writing here: priit.puuste@ut.ee

4. Validate the configuration, build the local images, and start the services.

   ```sh
   docker compose config -q
   docker compose up -d --build
   docker compose ps -a
   ```

Both PostgreSQL services should be healthy, the scheduler and webserver should
be running, and `airflow-init` should show `Exited (0)` after preparing Airflow.
The following addresses use the defaults from [.env.example](.env.example).

| Service | Address inside Compose | Address from your computer | Configuration |
| --- | --- | --- | --- |
| Airflow web UI | `airflow-webserver:8080` | [localhost:8080](http://localhost:8080) | `AIRFLOW_WEB_PORT`, `AIRFLOW_ADMIN_*` |
| Warehouse PostgreSQL | `warehouse-db:5432` | `localhost:5434` | `WAREHOUSE_HOST_PORT`, `WAREHOUSE_DB_*` |
| Airflow metadata PostgreSQL | `airflow-db:5432` | `localhost:5435` | `AIRFLOW_DB_PORT`, `AIRFLOW_DB_*` |
| pgAdmin (optional, not in docker run config) | `pgadmin:80` | [localhost:5051](http://localhost:5051) | `PGADMIN_PORT`, `PGADMIN_EMAIL`, `PGADMIN_PASSWORD` |

Starting pgAdmin is listed below.

If a host port listed above is already in use, change the corresponding port variable in
`.env`. The internal Compose addresses stay the same. Use URL-safe database
credentials because Airflow uses them in connection URLs. The PostgreSQL user
and database settings apply when the named volumes are first initialized.

## Load the data with Airflow

1. Sign in to Airflow with `AIRFLOW_ADMIN_USER` and `AIRFLOW_ADMIN_PASSWORD`.
2. New DAGs start paused. Register and unpause them once:

   ```sh
   docker compose exec airflow-scheduler airflow dags reserialize
   for dag in project2_smoke_test load_pos_sales load_weather_hourly daily_warehouse; do
     docker compose exec airflow-scheduler airflow dags unpause $dag
   done
   ```

3. Trigger `project2_smoke_test`. It checks that Airflow can read the first POS
   export (`.xml` or `.xml.gz`), connect to the warehouse with `SELECT 1`, and run
   `dbt debug`.
4. Trigger `load_pos_sales` and `load_weather_hourly`. All DAGs run on manual
   trigger.

   ```sh
   docker compose exec airflow-scheduler airflow dags trigger load_pos_sales
   docker compose exec airflow-scheduler airflow dags trigger load_weather_hourly
   ```

### POS sales and payments (`load_pos_sales`)

Leave `batch_date` blank to load every `pood_YYMMDD_1.xml(.gz)` file, or enter a
date such as `2026-11-03` to load one day. The DAG has two tasks:

1. **`validate_files`** checks each file against the data contract
   [`schemas/vsp_sales_v2.xsd`](schemas/vsp_sales_v2.xsd): structure, data types,
   code lists (VAT rates, payment methods, till types, discount categories) and
   the anonymised formats (pseudonymised loyalty card, zeroed GLN (Global Location Number), hashed
   campaign codes). It also checks that the date inside the file matches the file
   name and that the file has sales lines. An invalid file is copied to the
   quarantine folder and logged in `bronze.load_error` (with values masked out of
   the error message); the other files still load. Only one store's file being
   bad should not stop the whole daily load.
2. **`load_sales_lines`** loads the valid files into `bronze.pos_sales_line` (one
   row per product line) and `bronze.pos_payment_line` (one row per payment).
   Both tables record the XSD version used. Each file's sales and payments are
   replaced together in a single transaction, so rerunning a day never creates
   duplicates and a failed load keeps the previous rows.

See which files are in quarantine:

```sql
SELECT src_file_name, error_stage, error_count, first_error, quarantine_path
FROM bronze.load_error ORDER BY detected_at DESC;
```

### Weather (`load_weather_hourly`)

Loads hourly observations for one station from the Estonian Environment Agency
open data API (`https://keskkonnaandmed.envir.ee/f_kliima_tund`): air temperature,
precipitation, wind speed and relative humidity. Parameters are the station
(default `AJTART01`, Tartu-Tõravere) and a UTC date range (default 31 October to
30 November; the extra day covers the shift from UTC to Tallinn time). Each UTC
day is requested, checked and replaced in `bronze.weather_hourly` in one
transaction. Missing hours are loaded with a warning and reported later by a dbt
test. The API publishes a day's data the next morning.

### Daily warehouse workflow

The `daily_warehouse` DAG refreshes the warehouse for one sales date. Trigger it manually in Airflow and supply `batch_date` in `YYYY-MM-DD` format. The tasks run sequentially.

1. `validate_files` validates the selected POS export against the XSD. Invalid input is quarantined and logged. The daily workflow fails if no valid file remains.
2. `load_pos_data` loads sales and payments into Bronze. Existing records for the file are replaced within one transaction.
3. `load_weather_data` loads Tartu-Tõravere observations for the preceding UTC date and the selected date, covering the full Tallinn sales day. Failed requests can retry up to three times at five-minute intervals.
4. `build_warehouse` runs `dbt build` with the selected batch date. This processes the seeds, Silver views, product snapshot, Gold models and data tests.

The workflow was successfully executed for `2026-11-30`. The dbt task completed with `PASS=100 WARN=0 ERROR=0 SKIP=0`. These 100 successful operations comprise 80 data tests, four seeds, four Silver views, four incremental fact models, seven dimension models and one snapshot.

The workflow was rerun for `2026-11-30` to check repeatability. Before and after the rerun, daily aggregates from `dw.fact_sales` were exported for November 1–30. All 30 rows matched exactly across sales-line counts, distinct receipt counts, total quantities, sales amounts and discounts. The selected day retained 8,800 sales lines, 1,632 receipts and €21,658.35 in sales. This verifies that the rerun preserved these sales aggregates across the loaded month.

Wait for all ingestion DAGs to finish successfully before running another.

![Successful daily warehouse workflow](docs/images/daily-warehouse-success.png)

![Successful dbt build and test summary](docs/images/dbt-build-success.png)

## Inspect PostgreSQL in pgAdmin

Start the optional pgAdmin service from `project2`.

```sh
docker compose --profile pgadmin up -d pgadmin
```

Open pgAdmin and sign in with `PGADMIN_EMAIL` and `PGADMIN_PASSWORD`. Register a
server with host `warehouse-db`, port `5432`, and the database name, username,
and password from `WAREHOUSE_DB_*`. Open Query Tool on the warehouse database
(`retail_db` by default) and run the following check.

```sql
SELECT COUNT(*) AS sales_lines,
       COUNT(DISTINCT batch_date) AS days_loaded,
       MIN(batch_date) AS first_day,
       MAX(batch_date) AS last_day
FROM bronze.pos_sales_line;
```

With all 30 November exports loaded, expect **295,476** lines, **30** days,
`2026-11-01` as the first date, and `2026-11-30` as the last date.
`bronze.pos_payment_line` should have **53,429** rows and `bronze.weather_hourly`
**2,976** rows.

```sql
SELECT
    (SELECT COUNT(*) FROM bronze.pos_payment_line) AS payment_rows,
    (SELECT COUNT(*) FROM bronze.weather_hourly) AS weather_rows;
```

## Build the warehouse with dbt

dbt Core is installed in `airflow-scheduler`. The project is mounted read-only at
`/dbt`, and dbt writes its generated files and logs to `/tmp` inside the
container. Run the commands from `project2`. A shell function keeps them short
(works in bash and zsh):

```sh
dbtx() { docker compose exec -T airflow-scheduler dbt "$@" --project-dir /dbt --profiles-dir /dbt; }
dbtx debug
```

### First build

Run these once after both DAGs have loaded November:

```sh
dbtx seed
dbtx run --select silver
for d in $(seq -w 1 30); do dbtx snapshot --vars "{batch_date: 2026-11-$d}" --quiet || break; done
dbtx build --full-refresh --vars '{batch_date: 2026-11-30}'
```

The last command should end with `PASS=100 WARN=0 ERROR=0`.

The product snapshot must run **one day at a time, in date order**. It records a
new product version when a product's name or segment changes, dated with that
day's `batch_date`. Running all days at once would only see the last day.

### Daily run

In production one new day arrives every night. After loading that day, one
command is enough, because `dbt build` also runs the seeds and the snapshot:

```sh
dbtx build --vars '{batch_date: 2026-12-01}'
```

The facts are incremental: each run deletes and reinserts only that day, so a
rerun gives the same result. `--full-refresh` rebuilds everything from bronze.
If an old day is reloaded after newer days (for example a file fixed in
quarantine), its sales are rebuilt but the snapshot skips it, so a product change
seen only in that late file is not recorded.

### What dbt builds

| Model | Grain / contents |
| --- | --- |
| `fact_sales` | One product line on a receipt. Total discount and a flag for campaign discounts. |
| `fact_sales_discount` | One discount entry on a sales line (a line can have several), with campaign and discount type. |
| `fact_payment` | One payment line of a receipt. Linked to sales through `receipt_id`. |
| `fact_weather_hourly` | One station and local hour, with the four measurements. Joined to sales by date, hour and the store's station. |
| `dim_date` | Calendar 2009–2050 with holidays, workdays and day before a holiday (seed `d_date_fixed.csv`). |
| `dim_product` | Product versions (SCD2) from the snapshot: `valid_from`, `valid_to`, `is_current`. |
| `dim_store`, `dim_campaign`, `dim_discount_type`, `dim_payment_type`, `dim_weather_station` | Descriptive attributes; code lists come from seeds. |

Model and column descriptions are in the YAML files under
[`dbt_project/models`](dbt_project/models/), [`seeds`](dbt_project/seeds/) and
[`snapshots`](dbt_project/snapshots/). Besides key, not-null and relationship
tests, singular tests in [`dbt_project/tests`](dbt_project/tests/) check that the
facts match bronze, that discounts add up to the line total and that product
versions do not overlap. Three checks only warn: a store with no sales on a day,
a sales hour without weather, and a receipt whose payments differ from its sales
by more than 2 cents (cash rounding).

### dbt model lineage

The graph shows dependencies between Bronze sources, reference seeds,
Silver views, the product snapshot and Gold models, together with
downstream tests and analytical queries.

![dbt project lineage](docs/images/dbt-lineage.png)

### Example queries

The five [dbt analyses](dbt_project/analyses/) answer the Project 1 business
questions on the new tables. Compile them to plain SQL:

```sh
dbtx compile --select 'path:analyses'
```

The SQL is written to `/tmp/dbt-target/compiled/retail_dbt/analyses/` inside the
scheduler.

#### Analytical results

The queries cover November 1–30, 2026, using the implemented Gold tables.

| Business question | Result |
| --- | --- |
| Daily sales and basket value | Total sales were €755,152.82 across 51,309 receipts, giving an overall average basket value of €14.72. November 7 had the highest daily sales at €42,254.27. |
| Sales by product segment | The leading segments were Köögivili (€15,831.53), Kommikarbid (€15,821.54), and Kodum.hele lahja (€13,499.24). |
| Campaign sales and discounts | Lines with a campaign discount contributed €208,120.87, or 27.56% of sales. These lines received €80,092.58 in total discounts, including €78,096.60 attributed to campaigns. |
| Sales around public holidays | All 30 loaded dates were classified as “Other day”, averaging €25,171.76 in daily sales. The loaded period provides no holiday or pre-holiday observations for comparison. |
| Sales by weather | Average sales were €1,893.42 across 352 dry hours and €2,062.06 across 43 rainy hours. Only hours with sales and recorded precipitation are included. These descriptive results do not establish a causal weather effect. |

Output files:

- [Daily sales and basket value](docs/results/daily_sales_and_basket.csv)
- [Sales by product segment](docs/results/sales_by_product_segment.csv)
- [Campaign sales and discounts](docs/results/campaign_sales_and_discounts.csv)
- [Sales around public holidays](docs/results/sales_around_public_holidays.csv)
- [Sales by weather](docs/results/sales_by_weather.csv)

These results were obtained from the updated SQL analyses in `dbt_project/analyses`.
There are demo SQL queries for viewing these at: `project2/sql/04_demo_queries.sql`

To use the standalone dbt container, enable the optional
`dbt-cli` profile and run dbt there with the same warehouse profile.

```sh
docker compose --profile dbt-cli up -d --build dbt
docker compose exec dbt dbt debug --project-dir /dbt --profiles-dir /dbt
```

## Troubleshoot or stop the stack

```sh
docker compose ps -a
docker compose logs --tail=100 airflow-init airflow-scheduler airflow-webserver warehouse-db
docker compose --profile pgadmin --profile dbt-cli down
```

Run the last command when you want to stop the stack. The named database volumes
retain the loaded data for the next startup.



# AI usage links

Hannes - https://chatgpt.com/share/6b11cc9a-4310-83ed-b037-c879232a11cb

Robert - https://chatgpt.com/share/6b141bfd-bd58-83eb-b804-aabcab5c740e

Priit - https://claude.ai/share/a0e87665-3436-45ba-9f96-e43b4fae22b9
