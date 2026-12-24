from __future__ import annotations

import logging
from datetime import date, datetime, timezone

import google.auth
import pyarrow as pa
from google.cloud import bigquery
from google.cloud.bigquery._pandas_helpers import bq_to_arrow_schema

from pyiceberg.catalog.rest import RestCatalog
from pyiceberg.exceptions import NoSuchTableError
from pyiceberg.io.pyarrow import _pyarrow_to_schema_without_ids
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import assign_fresh_schema_ids
from pyiceberg.transforms import IdentityTransform

from pyiceberg.expressions import EqualTo

logger = logging.getLogger(__name__)

PROJECT_ID = "bigquery-public-data"
DATASET_ID = "google_analytics_sample"

# This table contains the superset of the two source schema variants.
SCHEMA_REFERENCE_TABLE = (
    f"{PROJECT_ID}.{DATASET_ID}.ga_sessions_20170702"
)

CATALOG_NAME = "ga_lakekeeper"
CATALOG_URI = "http://lakekeeper:8181/catalog"
WAREHOUSE = "ga_bronze"

NAMESPACE = "ga_raw"
TABLE_NAME = "ga_sessions"
TABLE_IDENTIFIER = f"{NAMESPACE}.{TABLE_NAME}"

METADATA_FIELDS = [
    pa.field("_source_table", pa.string(), nullable=False),
    pa.field("_source_date", pa.date32(), nullable=False),
    pa.field(
        "_ingested_at",
        pa.timestamp("us", tz="UTC"),
        nullable=False,
    ),
    pa.field("_batch_id", pa.string(), nullable=False),
]

FIRST_SOURCE_DATE = date(2016, 8, 1)
LAST_SOURCE_DATE = date(2017, 8, 1)


def _get_bigquery_client() -> bigquery.Client:
    """Use the existing ADC credentials without a quota project."""
    credentials, project = google.auth.default()
    credentials = credentials.with_quota_project(None)

    return bigquery.Client(
        project=project,
        credentials=credentials,
    )


def _get_catalog():
    return RestCatalog(
        name=CATALOG_NAME,
        uri=CATALOG_URI,
        warehouse=WAREHOUSE,
        **{
            "s3.endpoint": "http://silo:9000",
            "s3.path-style-access": "true",
        },
    )


def _get_target_arrow_schema(
    client: bigquery.Client,
) -> pa.Schema:
    """Build the stable superset schema plus Bronze metadata fields."""
    reference_table = client.get_table(SCHEMA_REFERENCE_TABLE)
    source_schema = bq_to_arrow_schema(reference_table.schema)

    return pa.schema(
        list(source_schema)
        + METADATA_FIELDS
    )


def _get_or_create_table(
    catalog,
    target_arrow_schema: pa.Schema,
):
    if catalog.table_exists(TABLE_IDENTIFIER):
        logger.info("Loading existing Iceberg table %s", TABLE_IDENTIFIER)
        return catalog.load_table(TABLE_IDENTIFIER)

    logger.info("Creating Iceberg table %s", TABLE_IDENTIFIER)

    iceberg_schema = assign_fresh_schema_ids(
        _pyarrow_to_schema_without_ids(target_arrow_schema)
    )

    source_date_field = iceberg_schema.find_field("_source_date")

    partition_spec = PartitionSpec(
        PartitionField(
            source_id=source_date_field.field_id,
            field_id=1000,
            transform=IdentityTransform(),
            name="_source_date",
        )
    )

    return catalog.create_table(
        identifier=TABLE_IDENTIFIER,
        schema=iceberg_schema,
        partition_spec=partition_spec,
        properties={
            "format-version": "2",
            "write.format.default": "parquet",
        },
    )


def _source_table_name(source_date: date) -> str:
    return f"ga_sessions_{source_date:%Y%m%d}"


def check_source(source_date: date) -> dict:
    """Confirm that the source day exists and has rows; return its row count."""

    if not FIRST_SOURCE_DATE <= source_date <= LAST_SOURCE_DATE:
        raise ValueError(
            f"Date {source_date} is outside the available source range "
            f"({FIRST_SOURCE_DATE} to {LAST_SOURCE_DATE})."
        )

    source_table_name = _source_table_name(source_date)

    # Reads table metadata only, so no data is scanned.
    source = _get_bigquery_client().get_table(
        f"{PROJECT_ID}.{DATASET_ID}.{source_table_name}"
    )

    if not source.num_rows:
        raise ValueError(f"Source table {source_table_name} is empty.")

    logger.info("%s has %s source rows.", source_table_name, source.num_rows)

    return {
        "source_table": source_table_name,
        "expected_rows": source.num_rows,
    }


def load_day(source_date: date, expected_rows: int) -> dict:
    """Copy one BigQuery source day into its Bronze partition."""

    source_table_name = _source_table_name(source_date)
    source_table_id = f"{PROJECT_ID}.{DATASET_ID}.{source_table_name}"

    logger.info("Starting Bronze ingestion for %s", source_table_id)

    # 1. Connect to BigQuery using the existing ADC credentials.
    client = _get_bigquery_client()
    source = client.get_table(source_table_id)

    # 2. Extract the full nested source table using the REST API.
    rows = client.list_rows(source, page_size=500)
    source_arrow = rows.to_arrow(
        create_bqstorage_client=False,
    )

    if source_arrow.num_rows != expected_rows:
        raise RuntimeError(
            f"Extraction count mismatch: BigQuery reports {expected_rows}, "
            f"but Arrow received {source_arrow.num_rows}."
        )

    # 3. Conform older source schemas to the stable superset schema.
    target_arrow_schema = _get_target_arrow_schema(client)
    records = source_arrow.to_pylist()

    ingested_at = datetime.now(timezone.utc)
    batch_id = source_table_name

    for record in records:
        record["_source_table"] = source_table_name
        record["_source_date"] = source_date
        record["_ingested_at"] = ingested_at
        record["_batch_id"] = batch_id

    arrow_table = pa.Table.from_pylist(
        records,
        schema=target_arrow_schema,
    )

    if arrow_table.num_rows != expected_rows:
        raise RuntimeError(
            "Row count changed during schema conformance."
        )

    logger.info(
        "Conformed %s rows and %s columns to the Bronze schema.",
        arrow_table.num_rows,
        arrow_table.num_columns,
    )

    # 4. Load or create the production Iceberg table.
    catalog = _get_catalog()

    if not catalog.namespace_exists(NAMESPACE):
        raise RuntimeError(
            f"Lakekeeper namespace {NAMESPACE!r} does not exist."
        )

    table = _get_or_create_table(
        catalog,
        target_arrow_schema,
    )

    # 5. Replace only this source date's partition.
    # Re-running the same date therefore does not append duplicate rows.
    logger.info(
        "Writing date partition %s using dynamic partition overwrite.",
        source_date,
    )

    table.dynamic_partition_overwrite(arrow_table)

    return {
        "batch_id": batch_id,
        "rows_written": arrow_table.num_rows,
        "columns_written": arrow_table.num_columns,
    }


def read_bronze_state(source_date: date) -> dict:
    """Read back what Iceberg holds for one source date."""

    rows = _get_catalog().load_table(TABLE_IDENTIFIER).scan(
        row_filter=EqualTo("_source_date", source_date),
        selected_fields=("_batch_id", "_ingested_at"),
    ).to_arrow()

    # One load writes one version, so a date must never hold a mixture.
    versions = set(
        zip(
            rows["_batch_id"].to_pylist(),
            rows["_ingested_at"].to_pylist(),
        )
    )

    if len(versions) > 1:
        raise RuntimeError(
            f"Bronze holds {len(versions)} load versions for {source_date}."
        )

    batch_id, ingested_at = versions.pop() if versions else (None, None)

    return {
        "loaded_rows": rows.num_rows,
        "batch_id": batch_id,
        "ingested_at": ingested_at,
    }
