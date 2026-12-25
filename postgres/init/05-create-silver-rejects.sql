-- Faulty rows kept out of Silver. Nothing writes here yet: today a faulty row
-- fails its whole date, so this table is empty.
-- Safe to run again. To apply it to an existing database, see script 03.

\connect ducklake_catalog

SET ROLE ducklake_user;

CREATE TABLE IF NOT EXISTS control.silver_rejects (
    reject_id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- The Silver table the row was meant for.
    table_name          TEXT        NOT NULL
        CHECK (table_name IN ('slv_sessions', 'slv_hits', 'slv_hit_products')),
    source_date         DATE        NOT NULL,
    run_id              TEXT        NOT NULL,
    batch_id            TEXT        NOT NULL,
    bronze_ingested_at  TIMESTAMPTZ NOT NULL,
    reason              TEXT        NOT NULL,
    -- The whole faulty row, including its keys, which may be the faulty part.
    record              JSONB       NOT NULL,
    rejected_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

RESET ROLE;
