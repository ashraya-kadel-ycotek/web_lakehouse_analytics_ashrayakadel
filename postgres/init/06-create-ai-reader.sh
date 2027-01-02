#!/bin/bash
# Create the user of the AI analyst. It can only read the catalog of DuckLake.
#
# Runs automatically when PostgreSQL starts with an empty volume. It is safe to run
# again, so it can also be applied to an existing database. The password is read from
# the environment of the container, after "docker compose up -d postgres":
#   docker exec web-analytics-postgres bash /docker-entrypoint-initdb.d/06-create-ai-reader.sh
set -euo pipefail

psql --username "$POSTGRES_USER" --dbname ducklake_catalog \
  -v ON_ERROR_STOP=1 -v password="$AI_READER_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE ai_reader LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ai_reader') \gexec
ALTER ROLE ai_reader PASSWORD :'password';

-- On a new computer DuckLake has not created its schema yet.
CREATE SCHEMA IF NOT EXISTS ducklake AUTHORIZATION ducklake_user;
GRANT USAGE ON SCHEMA ducklake TO ai_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA ducklake TO ai_reader;
-- DuckLake adds a catalog table whenever dbt builds a table again.
ALTER DEFAULT PRIVILEGES FOR ROLE ducklake_user IN SCHEMA ducklake
  GRANT SELECT ON TABLES TO ai_reader;
SQL
