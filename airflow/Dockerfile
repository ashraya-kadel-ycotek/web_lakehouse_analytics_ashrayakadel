
FROM apache/airflow:3.3.2

USER airflow

RUN pip install --no-cache-dir \
    "google-cloud-bigquery" \
    "pyarrow==27.0.0" \
    "pyiceberg[sql-sqlite,s3fs,pyarrow,pyiceberg-core]==0.12.0"

# dbt and DuckDB get their own virtual environment, so their dependencies cannot
# conflict with Airflow's.
COPY dbt/requirements.txt /tmp/dbt-requirements.txt
RUN python -m venv /home/airflow/dbt-venv \
    && /home/airflow/dbt-venv/bin/pip install --no-cache-dir \
        -r /tmp/dbt-requirements.txt

# Install the DuckDB extensions at build time, so runs need no download and always
# use the versions that match the pinned DuckDB.
RUN /home/airflow/dbt-venv/bin/python -c "\
import duckdb; \
connection = duckdb.connect(config={'extension_directory': '/home/airflow/duckdb-extensions'}); \
[connection.install_extension(name) for name in ('httpfs', 'avro', 'iceberg', 'postgres', 'ducklake')]"
