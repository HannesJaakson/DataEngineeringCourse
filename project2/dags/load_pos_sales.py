"""Validate daily POS exports against the XSD and load the valid ones into bronze.

Invalid files are copied to the quarantine folder and logged in bronze.load_error;
the remaining files still load.
"""

import gzip
import json
import logging
import os
import re
import shutil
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
from lxml import etree
from psycopg2.extras import execute_values

FILE_PATTERN = re.compile(r"pood_(\d{6})_1\.xml(\.gz)?")


def open_pos_file(path):
    """Open a .xml or .xml.gz export as a binary stream."""
    return gzip.open(path, "rb") if path.suffix == ".gz" else open(path, "rb")


def source_file_name(path):
    """Name stored in bronze; the same for .xml and .xml.gz, so reloads stay idempotent."""
    return path.name.removesuffix(".gz")


def schema_version(xsd_path):
    match = re.search(r"_v(\d+)\.xsd$", xsd_path.name)
    if not match:
        raise ValueError(f"Cannot read the schema version from {xsd_path.name}")
    return int(match.group(1))


def required_text(element, tag):
    value = element.findtext(tag, "").strip()
    if not value:
        raise ValueError(f"Missing <{tag}> in <{element.tag}>")
    return value


def parse_pos_sales(path, batch_date, xsd_version):
    with open_pos_file(path) as pos_xml:
        root = ET.parse(pos_xml).getroot()
    if root.tag != "data_to_vsp":
        raise ValueError(f"Unexpected XML root <{root.tag}> in {path.name}")

    export_date = datetime.fromisoformat(required_text(root, "faili_periood_algus")).date()
    if export_date != batch_date:
        raise ValueError(f"{path.name} contains the {export_date} export, expected {batch_date}")

    store_id = required_text(root, "poe_kood")
    rows = []
    payments = []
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
                    source_file_name(path),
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
                    xsd_version,
                )
            )

        for payment_line_no, payment in enumerate(receipt.findall("raha_kaive"), start=1):
            payments.append(
                (
                    source_file_name(path),
                    len(payments) + 1,
                    batch_date,
                    store_id,
                    till_no,
                    receipt_no,
                    payment_line_no,
                    # Payments have no time of their own; the receipt was paid at <aeg>.
                    sale_ts,
                    int(required_text(payment, "makseviisi_kood")),
                    Decimal(required_text(payment, "maksumus")),
                    xsd_version,
                )
            )

    if not rows:
        raise ValueError(f"No receipt sales lines found in {path.name}")
    return rows, payments


def create_tables(conn):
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
        # NULL marks rows loaded before XSD validation was added.
        cursor.execute("ALTER TABLE bronze.pos_sales_line ADD COLUMN IF NOT EXISTS xsd_version smallint")
        cursor.execute(
            "ALTER TABLE bronze.pos_sales_line ADD COLUMN IF NOT EXISTS loaded_at timestamptz NOT NULL DEFAULT now()"
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS bronze.pos_payment_line (
                src_file_name text NOT NULL,
                src_payment_id bigint NOT NULL,
                batch_date date NOT NULL,
                store_id text NOT NULL,
                till_no integer NOT NULL,
                receipt_no integer NOT NULL,
                payment_line_no integer NOT NULL,
                payment_ts timestamp NOT NULL,
                payment_method_code smallint NOT NULL,
                amount numeric NOT NULL,
                xsd_version smallint NOT NULL,
                loaded_at timestamptz NOT NULL DEFAULT now(),
                PRIMARY KEY (src_file_name, src_payment_id)
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS bronze.load_error (
                load_error_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                src_file_name text NOT NULL,
                dag_run_id text NOT NULL,
                detected_at timestamptz NOT NULL DEFAULT now(),
                xsd_version smallint NOT NULL,
                error_stage text NOT NULL CHECK (error_stage IN ('read', 'xsd', 'content')),
                error_count integer NOT NULL,
                first_error text NOT NULL,
                quarantine_path text NOT NULL
            )
            """
        )


def load_pos_file(conn, path, batch_date, xsd_version):
    rows, payments = parse_pos_sales(path, batch_date, xsd_version)

    with conn, conn.cursor() as cursor:
        # Sales and payments of a file are replaced together; a failed load keeps the previous rows.
        for table in ("pos_sales_line", "pos_payment_line"):
            cursor.execute(f"DELETE FROM bronze.{table} WHERE src_file_name = %s", (source_file_name(path),))
        execute_values(
            cursor,
            """
            INSERT INTO bronze.pos_sales_line (
                src_file_name, src_line_id, batch_date, store_id, till_no, receipt_no,
                receipt_line_no, sale_ts, line_registered_at, has_loyalty_card,
                product_code, sku_id, product_name, segment_code, segment_name,
                quantity, sales_amount, regular_price, discount_amount,
                discount_details, vat_rate, technology_type, xsd_version
            ) VALUES %s
            """,
            rows,
            page_size=1000,
        )
        execute_values(
            cursor,
            """
            INSERT INTO bronze.pos_payment_line (
                src_file_name, src_payment_id, batch_date, store_id, till_no, receipt_no,
                payment_line_no, payment_ts, payment_method_code, amount, xsd_version
            ) VALUES %s
            """,
            payments,
            page_size=1000,
        )

    logging.info("Loaded %s sales lines and %s payment lines from %s", len(rows), len(payments), path.name)


def find_pos_files(source_dir, requested_date):
    """Return (path, batch_date) pairs for .xml and .xml.gz exports."""
    by_date = {}
    for path in sorted(source_dir.iterdir()):
        match = FILE_PATTERN.fullmatch(path.name)
        if match and path.is_file():
            batch_date = datetime.strptime(match.group(1), "%y%m%d").date()
            by_date.setdefault(batch_date, []).append(path)

    if requested_date:
        batch_date = date.fromisoformat(requested_date)
        by_date = {batch_date: by_date.get(batch_date, [])}
        if not by_date[batch_date]:
            raise FileNotFoundError(f"No POS export for {batch_date} in {source_dir}")
    elif not by_date:
        raise FileNotFoundError(f"No daily POS XML exports found in {source_dir}")

    duplicates = [paths for paths in by_date.values() if len(paths) > 1]
    if duplicates:
        names = "; ".join(", ".join(path.name for path in paths) for paths in duplicates)
        raise ValueError(f"Keep either .xml or .xml.gz for each day, not both: {names}")
    return [(paths[0], batch_date) for batch_date, paths in sorted(by_date.items())]


def mask_values(message):
    """Drop values from libxml messages; a quarantined file may not be anonymised."""
    message = re.sub(r"The value '.*?' (is|has)", r"The value <v> \1", message, flags=re.S)
    message = re.sub(r": '.*?' is not a valid value", ": <v> is not a valid value", message, flags=re.S)
    message = re.sub(r"key-sequence \[.*?\]", "key-sequence <v>", message, flags=re.S)
    return re.sub(r"\{'.*?'\}", "{...}", message, flags=re.S).strip()


def error_text(entry):
    return f"line {entry.line}: {mask_values(entry.message)}"


def check_pos_file(path, batch_date, schema):
    """Return None for a valid file, otherwise (stage, list of error messages)."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        with open_pos_file(path) as pos_xml:
            document = etree.parse(pos_xml, parser)
    except etree.XMLSyntaxError:
        # parser.error_log holds only this file's errors; the exception's log can include earlier files.
        return "read", [error_text(entry) for entry in parser.error_log]
    except (OSError, EOFError) as error:
        return "read", [f"{type(error).__name__}: cannot read the file"]

    if not schema.validate(document):
        return "xsd", [error_text(entry) for entry in schema.error_log if entry.level_name != "WARNING"]

    # Checks the XSD cannot express.
    root = document.getroot()
    errors = []
    export_date = datetime.fromisoformat(root.findtext("faili_periood_algus")).date()
    if export_date != batch_date:
        errors.append(f"File period starts on {export_date}, file name says {batch_date}")
    if root.find("kassatoiming/kauba_kaive") is None:
        errors.append("File contains no sales lines")
    return ("content", errors) if errors else None


def quarantine_pos_file(conn, path, run_id, xsd_version, stage, errors):
    target_dir = Path(os.environ["POS_QUARANTINE_DIR"]) / re.sub(r"[^A-Za-z0-9_.-]", "_", run_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / path.name
    shutil.copy2(path, target)

    with conn, conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO bronze.load_error (
                src_file_name, dag_run_id, xsd_version, error_stage, error_count, first_error, quarantine_path
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                source_file_name(path), run_id, xsd_version, stage, len(errors),
                errors[0] if errors else "Unknown error", str(target),
            ),
        )
    logging.warning("Quarantined %s (%s, %s errors) to %s", path.name, stage, len(errors), target)


def validate_pos_files(params, run_id):
    """Validate every export; quarantine invalid files and return the valid ones for loading."""
    xsd_path = Path(os.environ["POS_XSD_PATH"])
    xsd_version = schema_version(xsd_path)
    schema = etree.XMLSchema(etree.parse(str(xsd_path)))
    batches = find_pos_files(Path(os.environ["POS_XML_DIR"]), params.get("batch_date"))

    valid, quarantined = [], []
    warehouse = PostgresHook(postgres_conn_id="warehouse_db")
    with closing(warehouse.get_conn()) as conn:
        create_tables(conn)
        for path, batch_date in batches:
            problem = check_pos_file(path, batch_date, schema)
            if problem:
                quarantine_pos_file(conn, path, run_id, xsd_version, *problem)
                quarantined.append(path.name)
            else:
                valid.append([str(path), batch_date.isoformat(), xsd_version])

    logging.info("%s of %s POS files passed %s", len(valid), len(batches), xsd_path.name)
    if quarantined:
        logging.warning("%s file(s) quarantined, see bronze.load_error: %s", len(quarantined), ", ".join(quarantined))
    return valid


def load_pos_sales(ti):
    valid = ti.xcom_pull(task_ids="validate_files") or []
    if not valid:
        logging.warning("No valid POS files to load")
        return

    warehouse = PostgresHook(postgres_conn_id="warehouse_db")
    with closing(warehouse.get_conn()) as conn:
        for path, batch_date, xsd_version in valid:
            load_pos_file(conn, Path(path), date.fromisoformat(batch_date), xsd_version)

    logging.info("Loaded %s POS XML files", len(valid))


with DAG(
    dag_id="load_pos_sales",
    description="Validate POS exports against the XSD, quarantine invalid files and load the rest.",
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
    validate_files = PythonOperator(task_id="validate_files", python_callable=validate_pos_files)
    load_sales_lines = PythonOperator(task_id="load_sales_lines", python_callable=load_pos_sales)

    validate_files >> load_sales_lines
