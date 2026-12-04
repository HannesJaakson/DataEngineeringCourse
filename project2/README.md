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

| Assignment section | Implemented and verified | Remaining work |
| --- | --- | --- |
| **2.1 Data ingestion** | Two sources: daily POS XML files (`load_pos_sales`) and hourly weather from the Environment Agency API (`load_weather_hourly`). Both take date parameters and are idempotent (each file or day is replaced in one transaction). POS files are validated against an XSD before loading; invalid files are quarantined. | – |
| **2.2 Data storage** | PostgreSQL with separate `bronze`, `silver` and `dw` schemas. Facts are incremental by day. | – |
| **2.3 Transformation** | dbt builds 4 silver views, 4 facts and 7 dimensions, a product snapshot (SCD2) and 4 seeds. 80 tests; every model and column is documented in YAML. A clean run from empty volumes passes all of them. | – |
| **2.4 Orchestration** | Ingestion DAGs run in Airflow; dbt runs from the command line inside the scheduler. | Run the daily dbt snapshot and build from Airflow after ingestion. |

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

3. Validate the configuration, build the local images, and start the services.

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
| pgAdmin (optional) | `pgadmin:80` | [localhost:5051](http://localhost:5051) | `PGADMIN_PORT`, `PGADMIN_EMAIL`, `PGADMIN_PASSWORD` |

If the course practice already uses a host port, change the relevant port in
`.env`. The internal Compose addresses stay the same. Use URL-safe database
credentials because Airflow uses them in connection URLs. The PostgreSQL user
and database settings apply when the named volumes are first initialized.

## Load the data with Airflow

1. Sign in to Airflow with `AIRFLOW_ADMIN_USER` and `AIRFLOW_ADMIN_PASSWORD`.
2. New DAGs start paused. Register and unpause them once:

   ```sh
   docker compose exec airflow-scheduler airflow dags reserialize
   for dag in project2_smoke_test load_pos_sales load_weather_hourly; do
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
   the anonymised formats (pseudonymised loyalty card, zeroed GLN, hashed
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

### Example queries

The five [dbt analyses](dbt_project/analyses/) answer the Project 1 business
questions on the new tables. Compile them to plain SQL:

```sh
dbtx compile --select 'path:analyses'
```

The SQL is written to `/tmp/dbt-target/compiled/retail_dbt/analyses/` inside the
scheduler.

To use the standalone dbt container from the course practice, enable the optional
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