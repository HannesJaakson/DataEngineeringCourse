"""Check that Airflow can read the POS input and reach the warehouse."""

import os
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook


def check_pos_xml():
    path = Path(os.environ["POS_XML_DIR"]) / "pood_261101_1.xml"
    with path.open("rb") as pos_xml:
        if not pos_xml.read(1):
            raise ValueError(f"POS XML is empty: {path}")
    print(f"Read POS input {path}")


def check_warehouse():
    warehouse = PostgresHook(postgres_conn_id="warehouse_db")
    result = warehouse.get_first("SELECT 1")
    if result != (1,):
        raise RuntimeError(f"Unexpected warehouse check result: {result!r}")
    print("Airflow warehouse connection passed SELECT 1")


with DAG(
    dag_id="project2_smoke_test",
    description="Check the POS mount, Airflow connection and dbt profile.",
    schedule=None,
    start_date=pendulum.datetime(2026, 11, 1, tz="Europe/Tallinn"),
    catchup=False,
    is_paused_upon_creation=False,
    tags=["project2", "dbt"],
) as dag:
    read_pos_xml = PythonOperator(
        task_id="check_pos_xml",
        python_callable=check_pos_xml,
    )

    query_warehouse = PythonOperator(
        task_id="check_warehouse",
        python_callable=check_warehouse,
    )

    dbt_debug = BashOperator(
        task_id="dbt_debug",
        bash_command='dbt debug --project-dir "$DBT_PROJECT_DIR" --profiles-dir "$DBT_PROFILES_DIR"',
    )

    read_pos_xml >> query_warehouse >> dbt_debug
