"""Show time travel, partition pruning and a schema change on Bronze.

Bronze is only read. The schema change uses a small test table, which is removed.
Run from the repository root, optionally with a time (UTC) to travel back to:

    docker exec -i -w /opt/airflow web-analytics-airflow-scheduler \
        python - "2026-12-28 10:06" < scripts/show_iceberg_features.py

Without a time, the oldest version that is still kept is used.
"""

import sys
from datetime import date, datetime, timezone

import pyarrow as pa
from pyiceberg.expressions import And, EqualTo, GreaterThanOrEqual, LessThanOrEqual
from pyiceberg.types import StringType

sys.path.insert(0, "/opt/airflow/src")

from ingestion.ga_bronze import NAMESPACE, TABLE_IDENTIFIER, _get_catalog  # noqa: E402

DEMO_TABLE = f"{NAMESPACE}.schema_change_demo"

catalog = _get_catalog()
bronze = catalog.load_table(TABLE_IDENTIFIER)


def at(snapshot):
    return f"{datetime.fromtimestamp(snapshot.timestamp_ms / 1000, timezone.utc):%Y-%m-%d %H:%M}"


def describe(snapshot_id):
    days = bronze.scan(
        snapshot_id=snapshot_id, selected_fields=("_source_date",)
    ).to_arrow()["_source_date"]
    values = days.to_pylist()
    return f"{len(values):,} sessions, {min(values)} to {max(values)}"


print("1. TIME TRAVEL")
versions = sorted(bronze.metadata.snapshots, key=lambda version: version.timestamp_ms)
old = versions[0]
if len(sys.argv) > 1:
    wanted = datetime.fromisoformat(sys.argv[1]).replace(tzinfo=timezone.utc)
    old = [v for v in versions if v.timestamp_ms <= wanted.timestamp() * 1000][-1]
print(f"   versions kept: {len(versions)}")
for label, version in (("old", old), ("now", bronze.current_snapshot())):
    print(f"   {label} ({at(version)}): {describe(version.snapshot_id)}")

print("2. PARTITION PRUNING")
print(f"   partitioned by: {bronze.spec().fields[0]}")
december = And(
    GreaterThanOrEqual("_source_date", date(2016, 12, 1)),
    LessThanOrEqual("_source_date", date(2016, 12, 31)),
)
total = len(list(bronze.scan().plan_files()))
for label, row_filter in (
    ("December", december),
    ("25 December", EqualTo("_source_date", date(2016, 12, 25))),
):
    files = [task.file for task in bronze.scan(row_filter=row_filter).plan_files()]
    size = sum(file.file_size_in_bytes for file in files) / 1e6
    print(f"   {label}: opens {len(files)} of {total} files ({size:.1f} MB)")

print("3. SCHEMA CHANGE, on a test table")
sample = bronze.scan(
    row_filter=EqualTo("_source_date", date(2016, 11, 1)),
    selected_fields=("fullVisitorId", "visitId", "_source_date"),
).to_arrow()
if catalog.table_exists(DEMO_TABLE):
    catalog.drop_table(DEMO_TABLE)
demo = catalog.create_table(DEMO_TABLE, schema=sample.schema)
try:
    demo.append(sample)
    files_before = set(demo.inspect.files()["file_path"].to_pylist())
    print(f"   before: {demo.schema().column_names}, {len(sample):,} rows")

    with demo.update_schema() as change:
        change.add_column("loaded_by", StringType())
    new_rows = sample.slice(0, 5).append_column("loaded_by", pa.array(["demo"] * 5))
    demo.append(new_rows)

    rows = demo.scan().to_arrow()
    print(f"   after:  {rows.schema.names}, {len(rows):,} rows")
    print(f"   old rows with an empty loaded_by: {rows['loaded_by'].null_count:,}")
    kept = files_before <= set(demo.inspect.files()["file_path"].to_pylist())
    print(f"   old files left as they were: {kept}")
finally:
    catalog.drop_table(DEMO_TABLE)
