#!/bin/bash
set -e

# The .template suffix stops PostgreSQL from also running that file directly,
# which would fail because the password variables are only set here.

psql \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1 \
  -v airflow_password="$AIRFLOW_DB_PASSWORD" \
  -v lakekeeper_password="$LAKEKEEPER_DB_PASSWORD" \
  -v ducklake_password="$DUCKLAKE_DB_PASSWORD" \
  -v serving_writer_password="$SERVING_WRITER_PASSWORD" \
  -v powerbi_reader_password="$POWERBI_READER_PASSWORD" \
  -f /docker-entrypoint-initdb.d/02-create-databases.sql.template
