"""Load daily POS exports into the bronze sales-line table."""

import json
import logging
import os
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook
from psycopg2.extras import execute_values


def required_text(element, tag):
    value = element.findtext(tag, "").strip()
    if not value:
        raise ValueError(f"Missing <{tag}> in <{element.tag}>")
    return value


def parse_pos_sales(path, batch_date):
    root = ET.parse(path).getroot()
    if root.tag != "data_to_vsp":
        raise ValueError(f"Unexpected XML root <{root.tag}> in {path.name}")

    export_date = datetime.fromisoformat(required_text(root, "faili_periood_algus")).date()
    if export_date != batch_date:
        raise ValueError(f"{path.name} contains the {export_date} export, expected {batch_date}")

    store_id = required_text(root, "poe_kood")
    rows = []
    seen_receipts = set()
    for receipt in root.findall("kassatoiming"):
        till_no = int(required_text(receipt, "kassa_kood"))
        receipt_no = int(required_text(receipt, "tseki_nr"))
        receipt_key = (till_no, receipt_no)
        if receipt_key in seen_receipts:
            raise ValueError(f"Duplicate till and receipt number in {path.name}: {receipt_key}")
        seen_receipts.add(receipt_key)

        sale_ts = datetime.fromisoformat(required_text(receipt, "aeg"))
        has_loyalty_card = bool(receipt.findtext("klient", "").strip())
        for line_no, line in enumerate(receipt.findall("kauba_kaive"), start=1):
            quantity = Decimal(required_text(line, "kogus"))
            sales_amount = Decimal(required_text(line, "maksumus"))
            if not (quantity.is_finite() and sales_amount.is_finite()):
                raise ValueError(f"Invalid quantity or amount on sales line {len(rows) + 1}")

            discount_amount = line.findtext("soodustus")
            discount_details = [
                {field.tag: field.text for field in discount}
                for discount in line.findall("Soodustused")
            ]
            rows.append(
                (
                    path.name,
                    len(rows) + 1,
                    batch_date,
                    store_id,
                    till_no,
                    receipt_no,
                    line_no,
                    sale_ts,
                    datetime.fromisoformat(required_text(line, "reg_aeg")),
                    has_loyalty_card,
                    required_text(line, "kaup_kood"),
                    line.findtext("skuid"),
                    line.findtext("nimetus"),
                    line.findtext("segmendikood"),
                    line.findtext("segmendinimi"),
                    quantity,
                    sales_amount,
                    Decimal(required_text(line, "tavahind")),
                    Decimal(discount_amount) if discount_amount else None,
                    json.dumps(discount_details, ensure_ascii=False),
                    Decimal(required_text(line, "km_prots")),
                    line.findtext("tehnoloogia_tyyp"),
                )
            )

    if not rows:
        raise ValueError(f"No receipt sales lines found in {path.name}")
    return rows


def load_pos_file(conn, path, batch_date):
    rows = parse_pos_sales(path, batch_date)

    with conn, conn.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS bronze.pos_sales_line (
                src_file_name text NOT NULL,
                src_line_id bigint NOT NULL,
                batch_date date NOT NULL,
                store_id text NOT NULL,
                till_no integer NOT NULL,
                receipt_no integer NOT NULL,
                receipt_line_no integer NOT NULL,
                sale_ts timestamp NOT NULL,
                line_registered_at timestamp NOT NULL,
                has_loyalty_card boolean NOT NULL,
                product_code text NOT NULL,
                sku_id text,
                product_name text,
                segment_code text,
                segment_name text,
                quantity numeric NOT NULL,
                sales_amount numeric NOT NULL,
                regular_price numeric NOT NULL,
                discount_amount numeric,
                discount_details jsonb NOT NULL,
                vat_rate numeric NOT NULL,
                technology_type text,
                PRIMARY KEY (src_file_name, src_line_id)
            )
            """
        )
        # Delete and insert together so a failed load keeps the previous rows.
        cursor.execute("DELETE FROM bronze.pos_sales_line WHERE src_file_name = %s", (path.name,))
        execute_values(
            cursor,
            """
            INSERT INTO bronze.pos_sales_line (
                src_file_name, src_line_id, batch_date, store_id, till_no, receipt_no,
                receipt_line_no, sale_ts, line_registered_at, has_loyalty_card,
                product_code, sku_id, product_name, segment_code, segment_name,
                quantity, sales_amount, regular_price, discount_amount,
                discount_details, vat_rate, technology_type
            ) VALUES %s
            """,
            rows,
            page_size=1000,
        )

    logging.info("Loaded %s sales lines from %s into bronze.pos_sales_line", len(rows), path.name)


def load_pos_sales(params):
    source_dir = Path(os.environ["POS_XML_DIR"])
    requested_date = params.get("batch_date")
    if requested_date:
        batch_date = date.fromisoformat(requested_date)
        batches = [(source_dir / f"pood_{batch_date:%y%m%d}_1.xml", batch_date)]
    else:
        pattern = "pood_" + "[0-9]" * 6 + "_1.xml"
        paths = sorted(path for path in source_dir.glob(pattern) if path.is_file())
        if not paths:
            raise FileNotFoundError(f"No daily POS XML exports found in {source_dir}")
        batches = [(path, datetime.strptime(path.name, "pood_%y%m%d_1.xml").date()) for path in paths]

    warehouse = PostgresHook(postgres_conn_id="warehouse_db")
    with closing(warehouse.get_conn()) as conn:
        for path, batch_date in batches:
            load_pos_file(conn, path, batch_date)

    logging.info("Loaded %s POS XML files", len(batches))


with DAG(
    dag_id="load_pos_sales",
    description="Load all available anonymized POS exports or one selected day into PostgreSQL.",
    schedule=None,
    start_date=pendulum.datetime(2026, 11, 1, tz="Europe/Tallinn"),
    catchup=False,
    is_paused_upon_creation=False,
    max_active_runs=1,
    params={
        "batch_date": Param(
            None,
            type=["null", "string"],
            format="date",
            description="Leave blank to load all available exports, or select one date to reload.",
        ),
    },
    tags=["project2", "pos"],
) as dag:
    PythonOperator(task_id="load_sales_lines", python_callable=load_pos_sales)
