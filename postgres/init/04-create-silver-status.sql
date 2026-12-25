-- Silver status of every Bronze date, calculated from control.load_audit.
-- Safe to run again. To apply it to an existing database, see script 03.

\connect ducklake_catalog

SET ROLE ducklake_user;

CREATE OR REPLACE VIEW control.silver_date_status AS
WITH bronze AS (
    SELECT DISTINCT ON (source_date)
        source_date, status, bronze_ingested_at
    FROM control.load_audit
    WHERE layer = 'bronze' AND table_name = 'ga_sessions'
    ORDER BY source_date, audit_id DESC
),
silver AS (
    SELECT DISTINCT ON (source_date, table_name)
        source_date, status, bronze_ingested_at
    FROM control.load_audit
    WHERE layer = 'silver'
    ORDER BY source_date, table_name, audit_id DESC
)
SELECT
    source_date,
    CASE
        -- The latest Bronze load failed or is unfinished: do not build from it.
        WHEN bronze.status <> 'success' THEN 'bronze_not_ready'
        WHEN bool_or(silver.status = 'running') THEN 'running'
        WHEN bool_or(silver.status = 'failed') THEN 'failed'
        WHEN count(*) FILTER (
            WHERE silver.bronze_ingested_at = bronze.bronze_ingested_at
        ) = 3 THEN 'complete'
        WHEN count(silver.status) = 3 THEN 'stale'
        ELSE 'pending'
    END AS status,
    bronze.bronze_ingested_at
FROM bronze
LEFT JOIN silver USING (source_date)
GROUP BY source_date, bronze.status, bronze.bronze_ingested_at;

RESET ROLE;
