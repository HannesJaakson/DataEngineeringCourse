"""Load hourly weather observations from the Estonian Environment Agency API into bronze.

The API returns one row per station, UTC hour and measurement. Only the four
measurements used by dim_weather are loaded. Each UTC day is replaced in one
transaction, so reruns do not duplicate rows.
"""

import logging
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pendulum
import requests
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook
from psycopg2.extras import execute_values

API_URL = "https://keskkonnaandmed.envir.ee/f_kliima_tund"
# Air temperature, relative humidity, hourly precipitation, wind speed (10 min average).
ELEMENTS = ("TA", "RH", "PR1H", "WS10M")
REQUIRED_FIELDS = (
    "jaam_kood", "jaam_nimi", "aasta", "kuu", "paev", "tund", "vaartus",
    "element_kood", "element_nimi_eng", "element_yhik_eng", "avaandmed_ts",
)


def fetch_day(session, station, day):
    response = session.get(
        API_URL,
        params={
            "jaam_kood": f"eq.{station}",
            "aasta": f"eq.{day.year}",
            "kuu": f"eq.{day.month}",
            "paev": f"eq.{day.day}",
            "element_kood": f"in.({','.join(ELEMENTS)})",
            "order": "element_kood,tund",
        },
        timeout=60,
    )
    response.raise_for_status()
    return response.json(parse_float=Decimal)


def parse_day(records, station, day):
    """Check the API response for one UTC day and return rows for bronze."""
    if not isinstance(records, list):
        raise ValueError(f"Expected a JSON list for {station} {day}, got {type(records).__name__}")

    rows = []
    seen = set()
    for number, record in enumerate(records, start=1):
        missing = [field for field in REQUIRED_FIELDS if field not in record]
        if missing:
            raise ValueError(f"Record {number} for {day} is missing {', '.join(missing)}")
        if record["jaam_kood"] != station:
            raise ValueError(f"Record {number} is for station {record['jaam_kood']}, expected {station}")
        record_day = date(record["aasta"], record["kuu"], record["paev"])
        if record_day != day:
            raise ValueError(f"Record {number} is for {record_day}, expected {day}")
        element = record["element_kood"]
        if element not in ELEMENTS:
            raise ValueError(f"Record {number} has unexpected element {element}")
        hour = record["tund"]
        if not isinstance(hour, int) or not 0 <= hour <= 23:
            raise ValueError(f"Record {number} has invalid hour {hour!r}")
        value = record["vaartus"]
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
                raise ValueError(f"Record {number} has a non-numeric value")
            value = Decimal(value)
        if (element, hour) in seen:
            raise ValueError(f"Duplicate {element} at hour {hour} on {day}")
        seen.add((element, hour))

        rows.append(
            (
                station,
                record["jaam_nimi"],
                # The API hours are UTC: clock-change days have 24 hours with no gap.
                datetime.combine(day, time(hour), tzinfo=timezone.utc),
                element,
                record["element_nimi_eng"],
                record["element_yhik_eng"],
                value,
                datetime.fromisoformat(record["avaandmed_ts"]),
            )
        )

    expected = len(ELEMENTS) * 24
    nulls = sum(row[6] is None for row in rows)
    if rows and (len(rows) < expected or nulls):
        # Gaps are loaded as they are; a dbt test reports incomplete weather.
        logging.warning("%s %s: %s of %s hourly values, %s of them null", station, day, len(rows), expected, nulls)
    return rows


def load_day(conn, station, day, rows):
    start = datetime.combine(day, time(0), tzinfo=timezone.utc)
    with conn, conn.cursor() as cursor:
        # Delete and insert together so a failed load keeps the previous rows.
        cursor.execute(
            """
            DELETE FROM bronze.weather_hourly
            WHERE station_code = %s AND observed_at >= %s AND observed_at < %s
            """,
            (station, start, start + timedelta(days=1)),
        )
        execute_values(
            cursor,
            """
            INSERT INTO bronze.weather_hourly (
                station_code, station_name, observed_at, element_code,
                element_name, unit, value, published_at
            ) VALUES %s
            """,
            rows,
        )


def load_weather(params):
    station = params["station"]
    first_day = date.fromisoformat(params["start_date"])
    last_day = date.fromisoformat(params["end_date"])
    if last_day < first_day:
        raise ValueError(f"end_date {last_day} is before start_date {first_day}")

    warehouse = PostgresHook(postgres_conn_id="warehouse_db")
    with closing(warehouse.get_conn()) as conn, requests.Session() as session:
        with conn, conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS bronze.weather_hourly (
                    station_code text NOT NULL,
                    station_name text NOT NULL,
                    observed_at timestamptz NOT NULL,
                    element_code text NOT NULL,
                    element_name text NOT NULL,
                    unit text NOT NULL,
                    value numeric,
                    published_at timestamptz NOT NULL,
                    loaded_at timestamptz NOT NULL DEFAULT now(),
                    PRIMARY KEY (station_code, observed_at, element_code)
                )
                """
            )

        day = first_day
        loaded_days = 0
        while day <= last_day:
            rows = parse_day(fetch_day(session, station, day), station, day)
            if rows:
                load_day(conn, station, day, rows)
                loaded_days += 1
                logging.info("Loaded %s weather values for %s %s", len(rows), station, day)
            else:
                # Not published yet, or no data: keep whatever bronze already has for that day.
                logging.warning("No weather data for %s %s; existing rows were kept", station, day)
            day += timedelta(days=1)

    logging.info("Loaded weather for %s of %s days", loaded_days, (last_day - first_day).days + 1)


with DAG(
    dag_id="load_weather_hourly",
    description="Load hourly weather observations for one station into bronze.weather_hourly.",
    schedule=None,
    start_date=pendulum.datetime(2026, 11, 1, tz="Europe/Tallinn"),
    catchup=False,
    is_paused_upon_creation=False,
    max_active_runs=1,
    default_args={"retries": 3, "retry_delay": timedelta(minutes=5)},
    params={
        "station": Param("AJTART01", type="string", description="Station code, e.g. AJTART01 for Tartu-Tõravere."),
        # UTC days. 31 October is included because 1 November 00:00 in Tallinn is 31 October 22:00 UTC.
        "start_date": Param("2026-10-31", type="string", format="date", description="First UTC day to load."),
        "end_date": Param("2026-11-30", type="string", format="date", description="Last UTC day to load."),
    },
    tags=["project2", "weather"],
) as dag:
    PythonOperator(task_id="load_weather", python_callable=load_weather)
