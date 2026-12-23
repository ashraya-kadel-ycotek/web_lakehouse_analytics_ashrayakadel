
FROM apache/airflow:3.3.2

USER airflow

RUN pip install --no-cache-dir \
    "google-cloud-bigquery" \
    "pyarrow==27.0.0" \
    "pyiceberg[sql-sqlite,s3fs,pyarrow]==0.12.0"
