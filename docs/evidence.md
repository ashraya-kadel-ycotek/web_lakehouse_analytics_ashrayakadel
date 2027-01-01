# Lakehouse evidence

Three features of the lakehouse, shown on our own data: November 2016 to February 2017.
Recorded on 29 December 2026.

## 1. Time travel

Every change saves a new version of a table. An old version can still be read until the weekly cleanup removes it, after 7 days.

**Bronze (Iceberg):** the table before December was loaded, and today.

| Version | Sessions | Dates |
|---|---|---|
| 28 December 2026, 10:05 | 113,972 | 1 to 30 November 2016 |
| Now | 319,982 | 1 November 2016 to 28 February 2017 |

**Gold (DuckLake):** a product before and after we corrected its category.

| Version | Product | Category |
|---|---|---|
| 28 December 2026, 11:20 | YouTube Twill Cap | Home/Shop by Brand/YouTube/ |
| Now | YouTube Twill Cap | Home/Apparel/Headgear/ |

## 2. Partition pruning

Bronze has one partition per month. A question about one month does not open the files of the others.

| Question | Files opened, before the first cleanup | After it |
|---|---|---|
| All four months | 120 of 120 | 12 of 12 |
| December only | 31 of 120 | 3 of 12 |
| 25 December only | 1 of 120 | 1 of 12 |

One day opens a single file, because Iceberg also knows the first and last date in every file.

## 3. Schema change

Shown on a small test table with the sessions of 1 November, so the real table stays as it is.

| | Columns | Rows |
|---|---|---|
| Before | visitId, fullVisitorId, _source_date | 3,728 |
| After adding a column and 5 new rows | the same, and loaded_by | 3,733 |

The 3,728 old rows show an empty `loaded_by`. The old files were not rewritten.

## 4. Weekly cleanup, before and after

The `maintenance` DAG runs every Sunday. It merges small files, removes versions older than 7 days, and deletes files that no version uses.

| | Before | After |
|---|---|---|
| Bronze files in use | 120 | 12 |
| Silver and Gold files in use | 69 | 29 |
| Read sessions of all four months | 225 ms | about 210 ms |
| Read the hits of one day | 191 ms | about 140 ms |
| Content of all tables | | identical (checked with a hash of every row) |

- Times are the typical result of four reads on one laptop, so small differences mean little.
- Storage grows at first, because the old small files are kept for 7 days for time travel. The cleanup after that removes them.

## How to show it again

Iceberg, optionally with a time (UTC) to travel back to:

```bash
docker exec -i -w /opt/airflow web-analytics-airflow-scheduler \
    python - "2026-12-28 10:06" < scripts/show_iceberg_features.py
```

DuckLake, with a time that is still kept:

```bash
docker exec -w /opt/airflow/dbt -e DBT_PROFILES_DIR=/opt/airflow/dbt \
    -e DBT_TARGET_PATH=/tmp/demo -e DBT_LOG_PATH=/tmp/demo \
    -e DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    web-analytics-airflow-scheduler /home/airflow/dbt-venv/bin/dbt --quiet show --inline \
    "select product_name, product_category
     from {{ ref('dim_product') }} at (timestamp => timestamptz '2026-12-28 11:20:00+00')
     where product_name = 'YouTube Twill Cap'"
```

Versions older than 7 days are removed every week, so the two times above work until 10 January 2027. To get a fresh old version, reload one day with `ingest_ga`.
