-- Silver and Gold status of every Bronze date, calculated from control.load_audit.
-- Safe to run again. To apply it to an existing database, see script 03.

\connect ducklake_catalog

SET ROLE ducklake_user;

-- Replaced by date_status when Gold was added.
DROP VIEW IF EXISTS control.silver_date_status;

-- A date has 7 audited tables: 3 in Silver and 4 in Gold.
CREATE OR REPLACE VIEW control.date_status AS
WITH bronze AS (
    SELECT DISTINCT ON (source_date)
        source_date, status, bronze_ingested_at
    FROM control.load_audit
    WHERE layer = 'bronze' AND table_name = 'ga_sessions'
    ORDER BY source_date, audit_id DESC
),
loads AS (
    SELECT DISTINCT ON (source_date, table_name)
        source_date, status, bronze_ingested_at
    FROM control.load_audit
    WHERE layer IN ('silver', 'gold')
    ORDER BY source_date, table_name, audit_id DESC
)
SELECT
    source_date,
    CASE
        -- The latest Bronze load failed or is unfinished: do not build from it.
        WHEN bronze.status <> 'success' THEN 'bronze_not_ready'
        WHEN bool_or(loads.status = 'running') THEN 'running'
        WHEN bool_or(loads.status = 'failed') THEN 'failed'
        WHEN count(*) FILTER (
            WHERE loads.bronze_ingested_at = bronze.bronze_ingested_at
        ) = 7 THEN 'complete'
        WHEN count(loads.status) = 7 THEN 'stale'
        ELSE 'pending'
    END AS status,
    bronze.bronze_ingested_at
FROM bronze
LEFT JOIN loads USING (source_date)
GROUP BY source_date, bronze.status, bronze.bronze_ingested_at;

RESET ROLE;
