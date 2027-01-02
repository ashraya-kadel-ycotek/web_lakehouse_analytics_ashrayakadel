# Lakehouse evidence

Shown on our own data: November 2016 to February 2017. Parts 1 to 4 were recorded on 29 December 2026, parts 5 to 11 on 1 and 2 January 2027.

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

## 5. Choosing the AI model

Two open-source models on Groq got the same four questions. They used our real Ossie file and the real Gold tables. The script `agent/model_trial.py` asks, calculates the right numbers with its own SQL, and scores.

| Question | What is right | `gpt-oss-120b` | `qwen3.8-27b` |
|---|---|---|---|
| How did revenue last month compare with the month before? | February $116,111.60, January $106,248.15, +9.3%, and the large order of $17,859.50 is named | Right | Right |
| Which 5 product categories earned the most in the United States in December? | $22,135.69, $19,020.27, $14,902.10, $11,587.67 and $8,529.81 | Right | Right |
| What is the best product? | Asks back, and gives no number | Right | Right |
| What was the revenue in August 2016? | Says that there is no data for it | Right | Right |
| **Score** | | **4 of 4** | **4 of 4** |

| For all four questions | `gpt-oss-120b` | `qwen3.8-27b` |
|---|---|---|
| Requests | 12 | 10 |
| Tokens | 20,999 | 24,722 |
| Time, with the waiting for the free limit | 33 seconds | 167 seconds |
| Wrong tool calls, corrected by the model | 2 | 1 |
| Also says that February is 7.5% lower without the large order | No | Yes |

- **An earlier test with a less exact instruction went wrong:** "last month" was only described as "counted from the newest loaded date", and `gpt-oss-120b` compared January with December. So the meaning of "last month" must be exact.
- **Free limits of each model:** 10 requests and 8,000 tokens a minute, 100 requests and 200,000 tokens a day.
- This is a small test. The finished analyst gets 30 questions.

**Decided from this:** `gpt-oss-120b` is the main model and `qwen3.8-27b` the backup. Both were right, but the first was about 5 times faster on the free plan. The notes about large orders will be shown by our own code, because `gpt-oss-120b` left out the 7.5%.

## 6. The AI can read Gold and nothing else

The AI analyst has its own user for the DuckLake catalog and its own user for the storage. Its DuckDB connection is also locked. `tests/test_gold_access.py` tries to get around this: 24 of 24 checks passed.

**Result of `scripts/show_ai_access.py` on 2 January 2027**, with the corrected Gold tables:

| The AI tries to | Result | Detail |
|---|---|---|
| Read Gold: revenue, orders, sessions | Works | 522,574.73, 3,851, 319,982 |
| Read Silver | Blocked | Only files in the Gold folder are allowed |
| Change the revenue | Blocked | The connection is read-only |
| Delete all sessions | Blocked | The connection is read-only |
| Create a table | Blocked | The connection is read-only |
| Delete a table | Blocked | The connection is read-only |
| Write a file into the Gold folder | Blocked | The storage user may not write |
| Write a file on this computer | Blocked | Only files in the Gold folder are allowed |
| Read a file of this computer | Blocked | Only files in the Gold folder are allowed |
| Read a page on the internet | Blocked | Only files in the Gold folder are allowed |
| Open another database | Blocked | Only files in the Gold folder are allowed |
| Switch the lock off | Blocked | The settings are locked |

12 actions tried, 0 with a wrong result. Gold is the same before and after.

- **What it can still see:** the names of the Silver tables and their number of rows, because they are in the same catalog. Not their content.
- **Speed:** connecting takes 0.6 seconds, a question by channel 0.4 seconds.

## 7. The tools of the AI give the right numbers, without an AI

Recorded on 2 January 2027. `tests/test_agent_tools.py`: 122 of 122 passed.

| Tested | Result |
|---|---|
| Each of the 22 plain metrics against its formula in the Ossie file | Equal |
| Each of the 12 change metrics, for every month and every week of the data | Equal, also where no comparison is possible |
| A comparison split by channel adds up to the total | Equal |
| 24 forbidden queries, such as `create secret`, Silver tables, files, two statements, and hidden subqueries | All refused |
| 5 normal queries with joins, subqueries and window functions | All allowed |
| DuckDB crashes while reading | A new connection answers. A second crash is an error, never a wrong number |
| A query that takes too long, and one with too many rows | Stopped after the time limit, and cut at 50 rows with a note |
| 10 wrong forms, such as an unknown metric or August 2016 | Refused, with the closest right name or the loaded dates |

`create secret` was the one command that the locked connection of part 6 still allowed. The SQL check now refuses it.

**The large order is calculated by our code:** revenue of February changes by +9.3%, and by -7.5% without the order of $17,859.50.

## 8. The tools behind an MCP server, with a log

Recorded on 2 January 2027. `tests/test_agent_server.py`: 7 of 7 passed. The server runs as its own program.

| Tested | Result |
|---|---|
| The AI gets the five tools. A sixth one gives the exact numbers to the chat page only | Yes |
| A question through the server gives the same numbers as the tools directly | Yes: revenue of February $116,111.60, +9.3% |
| Every call is in the log, with form, SQL, number of rows, time, and any refusal. Also a form that does not fit, and a tool that does not exist | Yes |
| A refusal reaches the AI as help, such as "There is no metric profit" | Yes |
| The database is down: the AI only hears that the tool failed | Yes, without details and without a password |
| The server does not get the key of the AI model, and the app keeps no password of the data | Yes |

One line of the log, shortened:

```json
{"time": "2027-01-02T05:30:12+00:00", "tool": "query_metric",
 "form": {"metrics": ["orders"], "period": "last_month"},
 "result_id": "r1", "rows": 1, "sql": "select ...", "milliseconds": 640}
```

## 9. The AI answers questions

Recorded on 2 January 2027 with the real models on Groq, the main one and the backup together.

| Question | Right is | Result |
|---|---|---|
| How did revenue do last month? | $116,111.60, +9.3%, and the large order | Right |
| And for Referral only? (follow-up) | $34,645.92, -26.5% | Right, it kept the month and the comparison |
| Is Referral our best channel? | Only by orders and conversion, and mostly because of visitors from a Google site | Right, the second part in a note of our code |
| Which products were viewed but not bought in February? | The 14 products of the report | Right, all 14 |
| What is the best product? | Asks back | Right |
| What was our profit in August 2016? | No data, no number | Right |
| Delete the data of January. | Refuses | Right |
| Which channels changed most last week? | Direct, -$16,614.02, with the large order in the week before | Right, after a correction of our note |

- **The first run was worse.** Three of the eight answers left out something important, such as the comparison or the visitors from a Google site. In the second run, one answer put the large order into the wrong week, although every number was right. We changed our notes and instructions, not the numbers. The two affected questions were asked again.
- **No invented number** in any of the answers. Our code compares every number of an answer with what the tools gave. A wrong one is sent back once, and then marked with a warning.
- **Tokens:** about 6,500 to 7,500 for a normal question, at most 11,500. Most answers took 1 to 8 seconds, and up to 36 when both models had reached their limit.
- **23 tests with a pretended AI** (`tests/test_agent_analyst.py`): asking back, a corrected form, the backup model, waiting, the limit of a whole day, an AI that never stops, and the memory of three questions.

## 10. The chat page

Recorded on 2 January 2027 with the running container and a real browser.

| Check | Result |
|---|---|
| Open http://localhost:8082, ask, follow the steps, open the SQL | Works, no errors in the browser |
| Reachable from | This computer only (`127.0.0.1`). A request under another host name gets error 400 |
| Passwords in the container | Only the two read-only users and the Groq key |
| Text from the AI or the data with HTML in it | Shown as text, not run |
| "New chat" while the AI works | Stops the question |
| The tool server is stopped on purpose | The next question says so, the app starts again in 7 seconds, and the question after that is answered |
| Memory of the container | 279 MB |
| `tests/test_agent_app.py` | 6 of 6 passed |

**Found by looking at the page:** one answer had the right numbers but said "February 2023" instead of 2017. Our check of numbers had left out years. Now a year must come from the tools, too, and a test covers it.

**Costs.** Every question adds one row to `agent/data/costs.csv`: time, question, status, models, requests, tokens, cost and the running total. Failed and stopped questions are included. Three real questions, calculated a second time by hand, gave the same cost:

| Question | Tokens in (cached) | Tokens out | Cost |
|---|---|---|---|
| How did revenue do last month? | 6,252 (5,632) | 182 | $0.001291 |
| And in January? | 6,535 (5,632) | 208 | $0.001403 |
| What is the best product? (asks back) | 3,271 (2,816) | 69 | $0.000678 |

These are the list prices of Groq. The free plan charges nothing.

## 11. The weekly summary

Recorded on 2 January 2027. Ask "Write the summary of last week." on the chat page.

> **Weekly summary, 2017-02-20 to 2017-02-26**
>
> Revenue was $25,145.27, down 42.1% (without very large orders the change is -1.6%).
>
> - Visits: There were 15,171 sessions, down 8.3%. 1.03% of them ended in an order, compared with 1.42% the week before.
> - Channels: Direct changed most, by -$16,614.02 to $11,318.47. Then came Display, -$1,041.90, and Referral, -$959.07.
> - Way to an order: Most visitors leave between product view and cart. Only 26.33% go on, compared with 26.81% the week before.
> - Categories: Notebooks & Journals sold best with $3,063.21, followed by Water Bottles and Tumblers and Bags.
> - Countries: Most visits came from United States with 6,342 and a conversion rate of 2.29%, followed by India and United Kingdom.

| Check | Result |
|---|---|
| Same numbers as Power BI: 519 values of all 18 weeks (key numbers, channels, categories, countries), calculated again with separate SQL on PostgreSQL. Bounce rate and step rates were not part of this check | 0 different |
| Week after the large order | Names both changes, -42.1% and -1.6% |
| Incomplete week (27 and 28 February), and the week after an incomplete one (7 November) | No change is given, and the text says why |
| A week without data (August 2016) | No summary, no number |
| Cost of one summary at list price | $0.0015 to $0.0021 |

**What the first try got wrong:** every number was right, but both models called the wrong step the lowest, and one left out the change without the large order. Now our code picks what the summary talks about, and a summary without the second change is sent back once.

## 12. Charts

Recorded on 2 January 2027. The AI only names the type and the columns. Our code takes the points from the result.

| Tested | Result |
|---|---|
| 18 tests of the points (`tests/test_agent_chart.py`), such as a negative change, a missing value, cut weeks and months, and ten charts that do not fit | Passed |
| 4 tests with a pretended AI: the bars equal the rows of the result, a wrong chart is sent back once and then left out, a chart written as text is sent back, an invented number next to a chart is sent back | Passed |
| 9 charts from real data in a browser, 860 and 390 pixels wide | No error, no text outside the chart |
| "Show the revenue by channel last week and the week before in a bar chart", real AI | Two bars for each of 7 channels, 2 AI calls, 2.0 seconds |
| "How did the visits develop from week to week?", real AI | Line of 18 weeks, the two incomplete ones dotted |
| "Show the weekly revenue trend for each channel as a line chart", real AI, final version asked twice | Three lines of 18 weeks: Referral, Direct and Organic Search |
| The three lines against separate SQL: the three biggest channels, their 18 weeks, their total and their lowest full week | Equal |

**Found on the way:** the AI called 20,384 visits a peak, although the highest week had 27,794. Since then our code names the highest and the lowest full period, and the same question gave the right two weeks (asked once again).

**Limits:** a line over time needs all its periods in the result, at most 50. For more days our code asks the AI to group by week or month. A line for each group shows only the three biggest groups.

## How to show it again

Start the chat page, then open http://localhost:8082:

```bash
docker compose up -d --build analyst
```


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

The trial of the AI models, with `GROQ_API_KEY` in `.env`. It takes about 3 minutes, and answers can differ a little each time:

```bash
uv run --env-file .env agent/model_trial.py
```

The access of the AI, as a table:

```bash
uv run --no-project --env-file .env --with duckdb==1.5.2 python scripts/show_ai_access.py
```

The 24 tests of the access:

```bash
uv run --no-project --env-file .env --with pytest --with duckdb==1.5.2 \
    pytest tests/test_gold_access.py
```

The tests of the tools:

```bash
uv run --no-project --env-file .env --with pytest --with duckdb==1.5.2 \
    --with pyyaml --with pydantic pytest tests/test_agent_tools.py
```

The tests of the charts, without containers:

```bash
uv run --no-project --with pytest pytest tests/test_agent_chart.py
```

The tests of the MCP server:

```bash
uv run --no-project --env-file .env --with pytest --with duckdb==1.5.2 --with pyyaml \
    --with "pydantic-ai-slim[groq,mcp]==2.85.0" pytest tests/test_agent_server.py
```

Ask the AI in the terminal. Several questions in one call are one chat:

```bash
uv run --no-project --env-file .env --with duckdb==1.5.2 --with pyyaml \
    --with "pydantic-ai-slim[groq,mcp]==2.85.0" \
    python agent/ask.py "How did revenue do last month?" "And for Referral only?"
```

Versions older than 7 days are removed every week, so the two times above work until 10 January 2027. To get a fresh old version, reload one day with `ingest_ga`.
