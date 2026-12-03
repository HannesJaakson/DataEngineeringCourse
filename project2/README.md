# Project 2 – Warehouse implementation and ETL

Airflow loads anonymized point-of-sale (POS) XML exports into PostgreSQL. The
warehouse uses `bronze` for ingested data and `dw` for the dbt-managed star
schema from [Project 1](../project1/README.md). Airflow stores its metadata in
a separate PostgreSQL database. The setup follows the course’s `04_dbt` practice.

## Current status

| Assignment section | Implemented and verified | Remaining work |
| --- | --- | --- |
| **2.1 Data ingestion** | `load_pos_sales` loads a selected day or all available XML files. A full run loaded **295,476 sales lines from 30 daily files** for 1–30 November 2026. The loader validates required fields and file dates and detects duplicate till and receipt number pairs within a file. | Load a second distinct source through Airflow, such as weather observations or a public holiday calendar. All daily POS files belong to the same source. |
| **2.2 Data storage** | PostgreSQL, the `bronze` and `dw` schemas, and the dbt connection are ready. dbt successfully built and tested a local practice summary in `dw_example`. | Build the Project 1 star schema in `dw`, preserving the fact and dimension grains. |
| **2.3 Transformation** | All five Project 1 example queries compile as dbt analyses. | Build and test the warehouse models. The assignment requires at least one fact table, three dimensions, and YAML documentation. The analyses need the populated `dw` tables to return results. |
| **2.4 Orchestration** | The Airflow smoke test verifies the dbt connection. | Add the warehouse dbt build to the Airflow workflow after ingestion. |

The second source can be loaded into bronze before the dbt models are ready.
Building the gold layer under section 2.3 also fulfills the gold-layer
requirement in section 2.2. A silver layer is optional.

## Start the stack

1. Start Docker with the Compose plugin. From the repository root, enter
   `project2` and create your local configuration.

   ```sh
   cd project2
   test -e .env || cp .env.example .env
   ```

2. Set `POS_XML_HOST_DIR` in `.env` to the directory containing the anonymized
   XML files. The default `../../anonymiseeritud` is relative to `project2`.
   Set an absolute path if your files are elsewhere. Docker mounts the directory
   read-only at `/data/pos`, and the directory must exist before startup.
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

## Check the setup and load POS data

1. Sign in to Airflow with `AIRFLOW_ADMIN_USER` and `AIRFLOW_ADMIN_PASSWORD`.
2. Trigger `project2_smoke_test`. It checks that Airflow can read
   `pood_261101_1.xml`, connect to the warehouse with `SELECT 1`, and run
   `dbt debug`. Check the task logs if a step fails.
3. Trigger `load_pos_sales`. Leave `batch_date` blank to load all matching
   `pood_YYMMDD_1.xml` files, or enter a date such as `2026-11-03` to load only
   that export. The DAG runs on manual trigger.

The bronze table has one row per product line on a receipt, keyed by
`(src_file_name, src_line_id)`. Each file is replaced in a single transaction.
Rerunning a file keeps one copy of its rows, and a failed replacement rolls back.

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

## Run dbt and find the example queries

dbt Core is installed in `airflow-scheduler`. The source files are mounted
read-only at `/dbt`, and dbt writes its generated files and logs to `/tmp`
inside the container. Run the following from `project2`.

```sh
docker compose exec airflow-scheduler dbt debug --project-dir /dbt --profiles-dir /dbt
docker compose exec airflow-scheduler dbt compile \
  --project-dir /dbt --profiles-dir /dbt --select 'path:analyses'
```

The five [dbt analyses](dbt_project/analyses/) cover daily sales and basket
value, product segments, campaigns, holidays, and weather. Compilation writes
plain SQL to `/tmp/dbt-target/compiled/retail_dbt/analyses/` inside the scheduler.
The [plain SQL versions](sql/04_demo_queries.sql) can run in pgAdmin once the
required `dw` tables are built and populated.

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