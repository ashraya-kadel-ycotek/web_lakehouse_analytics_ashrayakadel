-- Load-audit table shared by the Bronze, Silver and Gold pipelines.
--
-- Runs automatically when PostgreSQL starts with an empty volume. It is safe to
-- run again, so it can also be applied to an existing database:
--   docker exec web-analytics-postgres sh -c \
--     'psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 \
--      -f /docker-entrypoint-initdb.d/03-create-control-schema.sql'

\connect ducklake_catalog

SET ROLE ducklake_user;

CREATE SCHEMA IF NOT EXISTS control;

CREATE TABLE IF NOT EXISTS control.load_audit (
    audit_id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    layer               TEXT        NOT NULL CHECK (layer IN ('bronze', 'silver', 'gold')),
    table_name          TEXT        NOT NULL,
    source_date         DATE        NOT NULL,
    run_id              TEXT        NOT NULL,
    batch_id            TEXT,
    bronze_ingested_at  TIMESTAMPTZ,
    expected_rows       BIGINT,
    loaded_rows         BIGINT,
    status              TEXT        NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    error_message       TEXT,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at         TIMESTAMPTZ,

    -- A load can only be recorded as successful when its counts match.
    CONSTRAINT success_requires_matching_counts CHECK (
        status <> 'success'
        OR (
            expected_rows IS NOT NULL
            AND loaded_rows IS NOT NULL
            AND expected_rows = loaded_rows
        )
    ),
    CONSTRAINT finished_unless_running CHECK (
        (status = 'running') = (finished_at IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS load_audit_latest
    ON control.load_audit (layer, table_name, source_date, audit_id DESC);

RESET ROLE;
