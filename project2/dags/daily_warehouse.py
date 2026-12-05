import pendulum

from airflow import DAG
from airflow.models.param import Param
from airflow.exceptions import AirflowException
from airflow.operators.python import PythonOperator
from datetime import date, timedelta
from load_weather_hourly import load_weather
from load_pos_sales import load_pos_sales, validate_pos_files
from airflow.operators.bash import BashOperator

# Validation function
def validate_daily_pos(params, run_id):
    valid_files = validate_pos_files(params, run_id)

    if not valid_files:
        raise AirflowException(
            f"No valid POS file available for {params['batch_date']}. "
        )

    return valid_files

# Daily weather function
def load_daily_weather(params):
    batch_date = date.fromisoformat(params["batch_date"])

    weather_params = {
        "station": "AJTART01",
        "start_date": (batch_date - timedelta(days=1)).isoformat(),
        "end_date": batch_date.isoformat(),
    }

    load_weather(weather_params)

with DAG(
    dag_id="daily_warehouse",
    description="Load one day of POS and weather data, then build the warehouse",
    schedule=None,
    start_date=pendulum.datetime(2026, 11, 1, tz="Europe/Tallinn"),
    catchup=False,
    max_active_runs=1,
    params={
        "batch_date": Param(
            type="string",
            format="date",
            description="Sales date to process (YYYY-MM-DD)",
        ),
    },
    tags=["project2", "warehouse"],
) as dag:
    # validating files
    validate_files = PythonOperator(
        task_id="validate_files",
        python_callable=validate_daily_pos,
    )
    # loading pos
    load_pos_data = PythonOperator(
        task_id="load_pos_data",
        python_callable=load_pos_sales,
    )
    # weather info
    load_weather_data = PythonOperator(
        task_id="load_weather_data",
        python_callable=load_daily_weather,
        retries=3,
        retry_delay=timedelta(minutes=5),
    )
    # building dbt
    build_warehouse = BashOperator(
        task_id="build_warehouse",
        bash_command="""
            dbt build \
                --vars "{batch_date: '$DBT_BATCH_DATE'}" \
                --project-dir /dbt \
                --profiles-dir /dbt
        """,
        env={
            "DBT_BATCH_DATE": "{{ params.batch_date }}",
        },
        append_env=True,
    )

    validate_files >> load_pos_data >> load_weather_data >> build_warehouse