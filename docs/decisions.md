# Technical decisions

A short record of what was decided and why. Last updated: 31 December 2026.

The rules were designed on 1 to 7 August 2016, tested again on 1 to 7 November 2016, and then used for all four months.
Figures below come from the August week unless stated.


## Technology

| We use | Instead of | Why, in simple words |
|---|---|---|
| **Silo** to store files | MinIO | MinIO no longer publishes official images. Silo is well maintained and works the same way as MinIO |
| Only the standard S3 interface of Silo | Silo-only features | If we ever change storage, the code stays the same |
| **Apache Iceberg** for Bronze | DuckLake everywhere | Raw data should outlive our tools. Many tools can read Iceberg |
| **Lakekeeper** to keep track of Iceberg tables | Apache Polaris | It keeps its records in the PostgreSQL we already run, so there is no extra server to run |
| **DuckLake** for Silver and Gold | One DuckDB file | A DuckDB file lets only one program write at a time. DuckLake lets several work together and keeps older versions |
| **DuckDB and dbt** to transform data | A larger engine, such as Spark | Our data fits on one computer. dbt keeps each table and its checks together |
| Fixed versions of every tool | Always the latest | The project behaves the same on every computer |
| **PostgreSQL** with four separate databases | One shared database | Each part sees only its own data, with its own user |
| **Airflow 3.3.2** | 3.4, as in the guide | Everything is built and tested on 3.3.2. Upgrading now means testing it all again |
| **Docker Compose** on one computer | Cloud | Free, and anyone can start it with one command |

## Bronze

| Decision | Why |
|---|---|
| Keep the data exactly as Google sends it | If we make a mistake later, we can always start again from the original |
| Reloading a date replaces that date | Loading a day twice gives the same result, not double the rows |
| Store data in one partition per month | The guide asks for it, and small files of the same month can later be merged. Reloading one day replaces only that day |
| Count the rows of every load | If BigQuery has 1,711 rows, Bronze must have 1,711 too. Otherwise the load fails |
| `ingest_ga` is started by hand for now | We load only four past months. A daily schedule would ask for today's date, which the sample does not have, so every new run would fail |
| Bronze keeps loading when a day fails or is missing | Each day is an independent copy, so one bad day should not block the others |

## Silver

| Decision | Why |
|---|---|
| Three tables: sessions, hits, and products in a hit | A $50 session with 30 hits must count as $50, not $1,500 |
| Session key = visitor + visit + date | A visit that crosses midnight appears on two dates |
| Hits use Google's hit number; products use their position in the hit | List positions can differ from hit numbers, and a SKU can repeat within one hit |
| Money is converted to dollars once, here | Nobody can divide it twice by accident |
| Missing values stay empty | "We do not know the amount" is not the same as "$0" |
| Nothing is deleted or corrected; odd values are flagged | Totals always match the source |
| A wrong row fails its date. An empty reject table is ready for later | Bad data never passes silently |

## Gold

A star schema with 8 dimensions, 4 facts and 3 daily aggregates, as in the guide.

| Topic | Decision | Why | Alternative |
|---|---|---|---|
| Product | One row per SKU with its latest name. Reports group by name | The SKU changes between viewing and buying. Names link 97% of sales to a product page, SKUs only 50% | Match by the number inside the SKU: joins different products |
| Category | The one a product was most often opened from, shared by name | Before October, sales have no category of their own, and the latest one keeps changing | Latest category, as in the guide |
| Brand pages | A page such as "Shop by Brand/YouTube" is used as a category only when nothing else is known | A brand is not a type of product. This was 6.6% of product revenue ($34,483), now 0.1% ($580) | Keep the brand page |
| Category backup | If nobody opened the product under that name, use the category on the sale. "Apparel" becomes our existing "Home/Apparel/" | Unknown was the largest category in the November week: 86 of 649 sale rows, $3,687 (13.5%). Now it is 0 | Leave it Unknown, or use the sale's label as it is: two names for one category |
| Product rows | Keep all, but count only real views, carts and sales | 95% of rows are products shown in a list | Delete list rows |
| Order | A hit that carries revenue | Each order is recorded on two hits, and two orders can share an ID | One per order ID |
| Products that do not add up to their order | Keep Google's numbers and give a warning | The order amount is right, and only some of the product prices could be proven. Found: 11 of 3,851 orders | Repair the prices, or stop the load |
| Funnel | Count every session that reached a step | Requiring every step loses 12 of 135 buying sessions | Require every step |
| Midnight visits | Two sessions | This is how Google counts them | Merge them |
| Channel | Google's channel gets the credit. Its "direct" flag is kept separately | Matches Google. 32% of revenue is flagged direct but credited to another channel | Move flagged visits to Direct |
| Missing text | Shown as "Unknown". `(direct)` and `(none)` stay | Those two mean direct traffic, which is known | Keep every placeholder |
| Website template text | Any text that contains `${` is shown as "Unknown". Silver keeps the original | The website sometimes sent `${escCatTitle}` instead of a category: 21,702 product rows. A rule also catches new ones | List each text by hand, or clean it in Silver |
| Changing details | Keep only the latest value | No business question needs the old ones | Keep full history |
| Keys | A 64-bit whole number made from an MD5 hash. | The same values always give the same key. `fct_sessions` in PostgreSQL shrinks from 84 to 43 MB | Text hash: twice the size. Counting 1, 2, 3: numbers can move when the dimensions are rebuilt |
| `session_key` stays text | It is made in Silver and links no tables in Power BI, so a number would save little there. The same key in Silver and Gold also makes a session easy to trace | Whole number: Silver and Gold would both have to be rebuilt |
| Landing page | The page Google marked as the entrance | In 71 sessions it is not the first hit | First hit |
| Calendar | Every day of 2016 and 2017 | Power BI needs full years | Loaded dates only |
| Revenue | Google's session total, unchanged | It must match BigQuery | Correct it ourselves |

## Pipeline

| Decision | Why |
|---|---|
| One `transform` run builds all waiting dates | Required by the guide, and faster than one run per date. 120 days take about 4 minutes. After a large load with `transform` paused, start it once by hand |
| Silver first, then dimensions, facts and aggregates | Each step needs the one before it |
| The tasks of `transform` are shown in groups: `silver`, and `gold` with `load_star_schema` inside | Easier to read. The order of the tasks did not change |
| Every layer is built, tested and audited | A date is complete only when 3 Silver and 4 Gold tables pass |
| Later dates stop when a date fails | See the next section |
| When a task has failed for good, its log gets one `ALERT` line: DAG, task, day and reason | Easy to find, and no account or password is needed. E-mail or Slack would need both |
| Facts are replaced by date, dimensions are rebuilt | Reloading an old date cannot bring back an old name |
| Load November 2016 to February 2017 | Revenue means the same thing in all four months. See below |

## Semantic layer

| Decision | Why | Alternative |
|---|---|---|
| One Apache Ossie file holds every metric | One definition, so Power BI, SQL and the AI assistant give the same number | Formulas in each tool |
| Ossie `0.3.0.dev0`, frozen to one exact copy | It is the only version that allows Power BI formulas (DAX) and passes column types on. There is no official release yet | 0.1.1: rejects DAX |
| Write each metric in SQL and in DAX | The converter cannot translate every formula. Two of seven metrics came out empty in our test | SQL only |
| Write DAX in the Ossie file, never in Power BI | A formula made in Power BI is lost when the model is generated again, and the AI assistant would not know it | Measures in Power BI |
| Divide totals, never average percentages | The average of daily rates is not the monthly rate | Average the daily rates |
| "Nobody bought" is 0%, "no data" is empty | They mean different things. SQL and DAX must agree on both | Leave it to each tool |
| Conditions in DAX use `KEEPFILTERS` | A metric must respect what the user selected | Plain `CALCULATE` |
| Power BI gets all 15 Gold tables | New business questions can be answered later, such as products by channel. Cost: 1 GB in PostgreSQL instead of 76 MB, and a slower refresh | Only 12 tables, without `fct_hits` and `fct_product_events` |
| Check the Ossie file before it is used | A wrong column name passes the official check. Our own checks stop it, and also compare the file with Gold and with the Power BI model | Trust the official check |
| Bounce rate and cart abandonment say "lower is better" in their notes | Otherwise the AI assistant could call a rise good news | Leave it to the AI |
| Compare months only month by month | November has nothing before it, so its change is empty | Show 0% |
| A change is empty when a month or week is missing in between, or when the result is also grouped by something else, such as channel | The AI assistant could otherwise show a wrong number. Grouped by channel, Direct in February would be +2,205% instead of +79.5%. To see one channel, filter to it | Only an instruction for the AI, which it can ignore |
| The build stops when the % change in Power BI differs from the metric in Ossie | The rule is written in both places, and they must stay the same | Compare by hand |

**Tested from end to end:** one formula in the Ossie file gives $522,574.73 in Gold, in PostgreSQL and in Power BI Desktop. SQL and DAX give the same result for all 25 metrics, in all four months, for all visits, only Referral and only mobile: 300 values compared, 0 different. For the weekly numbers, 1,080 values were compared, also 0 different.

## Power BI report

Four pages: Executive Overview, Acquisition & Audience, Conversion & Product Performance, Weekly Summary. All four are tested and final. Pictures are in `docs/screenshots`.

| Decision | Why | Alternative |
|---|---|---|
| Saved as a Power BI project (`.pbip`) | Text files, so Git shows every change. The guide asks for it | One `.pbix` file |
| The model stays in one file, `model.bim` | Our script generates and checks this file, and Power BI cannot undo an upgrade. The numbers are the same | TMDL, the newer format: better if we edited the model by hand |
| Only one month can be selected | A change against last month means nothing for several months. All four would show +28.6% | A free date range |
| Cards show the value of the month. A matrix shows the month, the month before, the change and the % change | The complete comparison is in one row. One generated table (a calculation group) compares every metric, so no formula is written twice | Ten more metrics in the Ossie file |
| The month and week comparisons are two calculation groups in the Power BI model, generated by `semantic/build_powerbi.py` | One rule, such as "the same metric, one month earlier", works for every metric. It holds no formula of a metric, so all metrics stay in Ossie. Ossie itself cannot hold calculation groups. Its converter leaves them out | 24 more metrics in Ossie: previous value and change, for six metrics, by month and by week |
| Trend lines always show all four months | One selected month would be a single dot | Follow the month filter |
| Month, channel and device filters are on pages 1 to 3 and synced. Page 4 has week instead of month | A choice on one page still applies on the next, so the pages can be compared | Separate filters per page |
| No campaign filter | 96% of the February visits have no campaign name. Campaigns can still be opened under each channel | A campaign filter |
| No product or category filter on the funnel page | The funnel counts visits, not products, so it would not change. A click on a category filters the product table | A filter that changes only half of the page |
| The 10 biggest categories, with short names. They open to show their products | February has 38 categories with sales, and the question is which products sell | All categories, or a second chart |
| The funnel by channel and device shows rates, not buyers | Buyers by channel are already on the page before | Repeat the counts |
| Product metrics read the detailed product table | The daily product table has no channel or device, so those filters would not work | Add both to the daily table |
| "Viewed but not bought" follows the month, channel and device filters, and shows the units sold in all four months | A reader expects every visual to follow the filters. The extra column tells a quiet month from a product that never sold: of 14 products in February, 10 were sold in another month | Always four months: the filters seem broken. Or only the filters: both kinds look equally bad |
| That table needs 50 views or more, and lists the products most often added to the cart first | With 2 or 3 views, "nobody bought it" means nothing. The first rows are products that people wanted | Every product: 80 rows in February, mostly noise |
| 10 renamed products are left out of that table, with a note | They were sold under another name, so "not bought" would be wrong | Mark them |
| Page 2 has a filter for the visitor group, and a column for the bounce rate in the shop | The two corrections are visible where channels are compared | Only in the notes |
| One reset button per page, made with a bookmark | It returns to February and also clears clicked bars | The built-in "Clear all slicers" button: reported as unreliable for single-choice filters |
| Arrow buttons between the pages | A clear order in a presentation | Page tabs |
| Green means better, red means worse. For the bounce rate, a rise is red | A higher bounce rate is bad: more visits leave at once | Green for every rise |
| Tables on page 2 are shaded with fixed limits, red for the bounce rate and green for conversion. For example, a bounce rate from 60% is always the darkest red | The same number always has the same colour, whatever is filtered | A smooth scale, which changes with the filter |
| Each funnel step has its own colour: blue, teal, purple, light blue | The steps are easy to tell apart, also for colour-blind readers. Red and green are kept for bad and good | Four shades of teal: shows the order better, but the steps look less different |
| Teal colours with amber lines, in one theme file | Calm and readable, and a colour is changed in one place | Two other palettes |
| Countries are shown with bounce rate and conversion | The question is how country affects them, not only how many visits come | A chart of visits |

**The comparison tables agree with Ossie:** 1,482 changes by month and week, for all visits and for each channel and device, were compared in Power BI. 0 differ from the Ossie metrics, and 0 differ in the comparison tables.

### Weekly Summary page (stretch goal)

The AI analyst will write a weekly performance summary. This page shows the same numbers, so the text can be checked.

| Decision | Why | Alternative |
|---|---|---|
| A separate page with a week filter | Weeks cross months: 30 January to 5 February is in two. The other pages compare months | A week filter on every page |
| Incomplete weeks are marked and never compared | 2 days against 7 days would look like a crash. 18 weeks are shown, 16 are complete, 15 can be compared | Hide them |
| A small text box appears only when the selected week or the week before is incomplete. It says which one, and how many days have data | Nobody has to guess why the comparison is empty. The sentence is stored in Gold, so the AI analyst says the same | A text formula in Power BI, which the AI cannot read |
| Weeks are named by their dates, from Monday to Sunday | By year and week number, 1 January 2017 would be split from its week | Year and week number |
| Weekly changes are defined metrics | The AI must not calculate a change itself | Let the AI subtract two results |

| Weekly question | Visual |
|---|---|
| Better or worse than the week before? | Matrix of six metrics with the change |
| Is this week normal? | Line chart of revenue, complete weeks only |
| Which channels caused the change? | Clustered bars, both weeks |
| Where do visitors leave? | Clustered columns of the three step rates, both weeks |
| Which categories sold best? | Bar chart, top 5 |
| How did countries do? | Table of the 10 countries with the most sessions, with conversion and bounce rate |

Reading example: in the week of 20 February 2017 revenue fell 42.1%. One order of $17,859.50 in the week before causes most of it. Without that order the fall is 1.6%.

## Publish to PostgreSQL

`check_no_load_is_open > check_ossie_model > load_new_tables > compare_with_gold > swap_tables`

It starts by itself when the Gold audit passes.

| Decision | Why | Alternative |
|---|---|---|
| Load the new tables next to the old ones, then swap all 15 at once | Power BI never sees a mix. If a step fails, the old data stays | Replace them one by one |
| Copy everything every time | Always an exact copy of Gold. All 15 tables take about 90 seconds | Only new dates: old rows could be left behind |
| The official Ossie check runs inside `publish` | A broken file can never be published | Only before a commit: easy to forget |
| Compare the row counts of all tables and the results of all 34 metrics | A wrong amount does not change a row count | Only row counts |
| No indexes | Power BI loads whole tables | Add them: slower copy, no gain |
| Each publish is recorded in Airflow | It copies everything at once, and our audit table works per date | A separate table |
| Skipped while a load is open or failed | Gold may then hold untested data | Publish anyway |

Maintenance does not need the Ossie file: it changes files, not tables, columns or values. It already fails if any value changes.

## AI analyst

Planned on 1 January 2027, now being built. It answers questions in a chat, with the same numbers as Power BI.

| Decision | Why | Second option, and why not |
|---|---|---|
| An open-source model on Groq, with the Pydantic AI library | Fast, no graphics card needed, and the model is only a name in the settings | Claude: strong with tools, but not open source and it costs more |
| Main model `gpt-oss-120b`, backup `qwen3.8-27b` | Both answered 4 of 4 trial questions, and the first was about 5 times faster ([evidence](evidence.md)). Each has its own limit, so the backup helps when one is used up | Qwen first: it explained large orders better, but one answer took 91 seconds, and it is only a preview |
| The free plan of Groq | About 20 questions a day are enough while building | Paid plan: looked at again before the 30 test questions |
| "Last month" is the newest complete month with data, and our code decides it | In a trial, a model took the wrong month | Let the AI decide |
| Our code shows the notes about large orders under the answer | The chosen model did not always tell the whole note | Only an instruction to the AI |
| It reads Gold in DuckLake | The PostgreSQL copy exists only for Power BI | PostgreSQL: simpler, but a second copy of the data |
| Four locks: read-only users, a locked DuckDB, a check of every SQL, and `query_metric` first | If one lock fails, the next one still holds | Only a rule in the prompt: a model can ignore it |
| The storage user of the AI may only open files in the Gold folder. It cannot list, write, or open Silver | Gold and Silver have separate folders, so the storage itself can refuse ([evidence](evidence.md)) | Use the user of the pipeline: it may also write and delete |
| `query_metric` is the normal way: the AI chooses metric, filters and dates, and our code writes the SQL from the Ossie file | The AI can never invent a formula | The AI writes all SQL |
| The form has: metrics, period, split, filters, comparison, conditions on metrics, share of the total, order and number of rows | 62 of our 64 test questions can be answered with it alone | Fewer fields: more questions need free SQL |
| A comparison also works with a split, such as revenue by channel against the week before | Our code calculates every change, never the AI | Two answers, and the AI compares them |
| Numbers reach the AI already written as in Power BI, such as 1.14% | It cannot round or format them wrongly | Raw numbers: 0.011622 |
| The check of free SQL uses DuckDB's own parser, and allows only listed functions | The check and the database cannot understand a query in different ways | A list of forbidden words: easy to get around |
| Free SQL only as a fallback, labelled "not a governed metric" | Some questions fit no metric, and the reader must see the difference | No free SQL: fewer questions can be answered |
| The tools run in their own MCP server | Only this part knows the data passwords, and it can be tested without an AI | Everything in one program |
| The MCP server uses the official `mcp` library and talks through standard input and output | It comes with Pydantic AI, and no port is open | A web address: one more door to protect |
| The app hands the data passwords to the server and then forgets them | The part that talks to the AI cannot give them away | Both programs know everything |
| The app and the MCP server run in one container | For one local user it is enough: the AI cannot read the passwords, and they only allow reading Gold | Two containers: stronger, but the tools become a network service that needs its own protection. Right for several users or private data |
| The server writes every tool call into the log | Nothing can read data without a line in the log | The app writes it: another program could call the tools unseen |
| Tools that read data are on the MCP server. Tools that change the page (choice buttons, charts) are in the chat app | The chart needs the last result, and the app already has it | All tools on the server: it would have to remember every chat |
| The AI remembers the last three questions of a chat, each with the form and the answer, but without rows | Enough for "And in January?". It costs about 320 tokens each time the AI reads it, next to about 3,000 for the instructions and tools | The whole chat: one large result alone is 2,200 tokens, and Groq allows 8,000 a minute |
| The instructions tell the AI that it has this memory | Without the rule it used the memory for "And in January?", but answered "I cannot see earlier questions" when somebody asked about it | Trusting the AI to notice it |
| Our code names each week that is cut off by the asked dates, such as "only 4 of 7 days", when rows are split by week | "Each week of December" starts on a Thursday. Its first row looked like the full week 28 November to 4 December, but held 4 days | Always loading full weeks: gives days nobody asked for |
| Charts: the AI chooses line or bar and the columns, in the same call as its answer. Our code takes the points from the result, and the page draws them without a library | The AI cannot draw an invented number, and a chart costs no extra AI call | The AI draws: numbers could be wrong. A chart tool of its own: one more call for each chart |
| Lines only for time, bars biggest first, and every chart starts at zero | Same style as the report, and a small change does not look big | A scale that starts higher |
| Our code names the highest and the lowest full period | The AI called 20,384 visits a peak, although another week had 27,794 | The AI compares the rows |
| A line for each group, such as each channel, for the three biggest groups. For a rate, the biggest are those with the most visits | Seven lines cross each other and cannot be read. The highest rate often belongs to a tiny group | All groups, or one group at a time |
| Week and month numbers are replaced by names with the year | By number, January 2017 came before November 2016 | Trusting the AI to choose the right column |
| One incomplete week is never compared, also when the AI forgets to ask for a comparison | The AI compared 2 days with 7 days and called it a fall | Trusting the AI to notice it |
| Our code names only the peak days inside the asked dates | The AI called a day in January a day of December | Giving the AI the full list |
| "Unknown" is never named as the best | It means that Google gave no name. The AI called it the best campaign | Hiding these rows: the total would be wrong |
| Product categories always have the short names of the report | Same names in the AI and in Power BI, and fewer attempts | The full path, such as "Home/Office/Notebooks & Journals" |
| The AI answers with temperature 0 | The same question should give the same answer | 0.2: a bit more varied text |
| Our code names the first place for each metric, and a follow-up keeps the group and the dates of the last answer | The AI said that Direct had more orders than Referral, and forgot the channel in a follow-up | Trusting the AI to compare and remember |
| The AI is tested with 30 questions, each compared with BigQuery and Power BI | Power BI and the AI read the same lakehouse, so only BigQuery can show that the lakehouse itself is right | Comparing the AI only with our own SQL |
| Every number of an answer is compared with what the tools gave. An unknown one is sent back once, then marked | The AI must not invent a number | Only an instruction: not certain |
| The notes of our code are shown under the answer, next to the text of the AI | In a test, all numbers were right, but the AI put a large order into the wrong week | Trust the AI to repeat them |
| The main model answers. At its limit the backup answers at once. When both are at their limit, we wait and say how long | Two free limits instead of one | Wait for the main model only |
| "Not bought" always means 50 views or more, as in the report | The same answer in Power BI and in the chat | The AI chooses a limit |
| One HTML page in the colours of the Power BI report, served by FastAPI | Nothing to build, and both belong together | React: more parts for one page |
| The chat page has its own container on port 8082, reachable from this computer only | It gets no password that can write. There is no login, so nobody else may reach it | Inside an Airflow container: that one has all passwords |
| The page shows the table, the dates, the version of the metrics and the SQL from our code. The AI only writes the sentences | What the AI writes cannot change them | The AI writes the table |
| When the tool server stops, the app stops too, and Docker starts both again | It repairs itself in seconds | Reconnect inside the app: more code for a rare case |
| The cost of every question is shown and kept in a CSV file, one row each | A flat table, opens in Excel and Power BI. A new row needs no rewriting of the file | JSON: better for nested details, and those are in the log already |
| Costs use the list prices of Groq, written in `agent/costs.py` with their date | The free plan costs $0, which would say nothing about the real use. A model without a price shows "unknown" | Only count tokens |
| Weekly summary: our code collects the numbers of the report page, a second AI call writes the text. It has no tools and sees only these numbers | Always the same numbers as Power BI, and nothing is forgotten | The AI collects the numbers itself: it can forget one |
| Our code also picks the three channels, the weakest step, and the top categories and countries | In the first test, the AI compared numbers wrongly | The AI chooses: more freedom, wrong sentences |
| A summary must say the change without very large orders, when there is one | Otherwise a normal week looks like a crash | Only an instruction: it was forgotten once |
| Always the current version of the data, no time travel | Old versions are removed after 7 days and miss newer columns | Old versions too: more to test for a rare question |
| One plain HTML page | One page is enough, without a build step | React, as in the guide: more work |
| Chats in JSON files, and a log as JSON lines | One user on one computer, easy to read | Tables in PostgreSQL |
| Our code collects the numbers of the weekly summary, and the AI writes the text | Always the same numbers as the report page | The AI collects them: it can forget one |
| Charts are checked by our code and drawn without a library | Only columns of the real result can be drawn | A chart library |
| 30 test questions, scored by a script. Target: 26 right | The same check can be repeated after every change | A second AI as the judge: it can be wrong too |

### Files that are never committed

The AI analyst writes four files into `agent/data/`. **They stay on the computer where the app runs and are never committed.** The line `data/` in `.gitignore` leaves out the whole folder.

| File | What is in it | Why we keep it | How long |
|---|---|---|---|
| `chats.json` | The last three questions of each chat, with the filled-in forms and the answers. No rows, no SQL | The AI understands "And in January?" | 3 questions per chat, 100 chats. Older ones are removed |
| `questions.jsonl` | One line per question: forms, answer, models, tokens, cost, seconds, warnings, errors | Review answers and find mistakes | Grows, nothing is removed |
| `tool_calls.jsonl` | One line per call of a tool: form, SQL, number of rows, time, and any refusal | Prove what the AI ran on the data | Grows, nothing is removed |
| `costs.csv` | One row per question: tokens, cost and the running total | Watch the costs in Excel or Power BI | Grows, nothing is removed |

- **Why never:** they hold what people typed and what the AI answered. They change with every question, and they are results of running the app, not part of its code.
- **No passwords or keys are written to them by the app.** A user could still type something private into a question, which is one more reason to keep them local.
- **A new copy of the project starts without them.** The app creates each file when it first needs it.
- **Deleting them is safe for the data.** The AI forgets its chats, and the logs and the cost total start again.
- **JSON, JSON lines and CSV:** `chats.json` is rewritten as a whole, so it is one JSON document. The logs only grow, so each entry is one line. The costs are a flat table, so they are a CSV file.

## Weekly maintenance

| Decision | Why | Alternative |
|---|---|---|
| Clean up every Sunday, only when all dates are complete | Never clean while data is loading | A fixed cleanup, even during a load |
| Keep old versions for 7 days | Enough time to notice a mistake and look back | Keep all: storage keeps growing |
| Merge about 10 days of Bronze into one file | 120 small files became 12, and one merge fits in the memory of a laptop | One file per month |
| Store small blocks inside each file | Reading one day can skip the other days | Default blocks: one day was read more slowly |
| Compare the data before and after | A cleanup must never change data. If it does, the run fails | Trust the tools |
| The test week from August was deleted for good | The project covers November to February only | Keep it in old versions |

The results are in [evidence.md](evidence.md).

## Why we have daily aggregate tables

An aggregate is a small table with the totals already added up, one row per day and group.

| Aggregate | Rows, 1 to 7 November | Built from |
|---|---|---|
| `agg_daily_channel` | 1,222 | 25,404 sessions |
| `agg_funnel_daily` | 1,222 | 25,404 sessions |
| `agg_product_daily` | 1,829 | 269,831 product rows |

- **Technical reason:** a daily question reads far fewer rows. For all four months, `agg_product_daily` has 31,113 rows, and its fact table has 5 million.
- **Data reason:** everyone starts from the same totals. The hard rules, such as leaving out products only shown in a list, are applied once, so nobody can count them by mistake.
- **Kept honest:** a check on every load compares each aggregate with its fact table.
- **Limit:** they hold only counts and sums. Rates and users must be calculated later, because they cannot be added up across days.
- **Not used by the dashboard:** its users filter products by channel and device, which `agg_product_daily` does not have. The metrics therefore read the fact tables. The aggregates serve quick daily questions in SQL.

## Why later dates stop when a date fails

**Decision:** Silver and Gold are built in date order. If a date fails, no later date is marked complete until it is fixed.

**Example:** 5 August fails a check. 6 and 7 August wait. After 5 August is fixed, the next run builds all the waiting dates.

**Why**
1. **No hidden gaps.** If we skipped 5 August, the August total would be too low, and nobody might notice.
2. **Later dates build on earlier ones.** A visitor's first visit and first channel are wrong if an earlier day is missing.
3. **The same fault often repeats.** It is better to fix it once than to load many bad days.
4. **It is easy to continue.** The first unfinished date is always where to look.

**How it works**
- A failed Bronze load, a failed check, a wrong row count or a day that was never loaded all stop the dates after it.
- Example: Bronze has 4, 5, 6, 8 and 9 November. Silver builds 4, 5 and 6, then waits. When 7 is loaded, it builds 7, 8 and 9.
- Every result is recorded in `control.load_audit`.
- Failed dates are found again automatically by the next run.

**Alternative:** skip the bad date and carry on. New data would arrive sooner, but reports could be wrong without anyone knowing. We prefer late data to wrong data.

**The price:** dates in the same run are checked together, so good dates before the bad one can wait too.

**Limit:** this covers Silver and Gold. Bronze can still load later dates, but they wait there.

## Where we differ from the guide

| Guide | We do | Reason |
|---|---|---|
| Latest category per SKU | Most common category, shared by name | Sales with a category: 97% instead of 50%. Past sales that changed category when a day was added: 0.8% instead of 10% |
| Dimensions loaded by date | Rebuilt from all loaded dates | Old names cannot return |
| A product view is action type 2 | Action type 2, and the real product page | Google sends no view event for the real product page |
| Airflow 3.4 | 3.3.2 | Already built and tested |
| Columns of `slv_sessions`, `dim_visitor` and `dim_page` | One more each: `came_from_google_site`, `visitor_group` and `product_sku` | Needed for the groups of visitors and the views of product pages |
| Columns of `dim_product` | One more: `lifetime_units_sold` | Tells a product that never sold from one that did not sell in the chosen month |
| Columns of `dim_date` and `dim_product` | One more each: `month_label` and `category_short` | Readable names in the report: `2017-02 (February)`, and `Drinkware` instead of its full path |
| React chat page | One plain HTML page | No build step, and one page is enough |
| Only the ISO week number in `dim_date` | `week_start`, `week_label`, `is_complete_week` and `week_note` added | A week over New Year stays whole, and incomplete weeks are marked and not compared |

`fct_sessions` also has five extra columns: four funnel flags, needed for cart abandonment, and Google's direct flag.

## Why November to February

We first planned August to November 2016, then compared both ranges in full and switched.

| | August to November | November to February |
|---|---|---|
| Sessions | 357,269 | 319,982 |
| Orders | 4,019 | 3,851 |
| Sessions with an order but no amount | 37 | 0 |
| Days without orders | 1 | 0 |
| Tax and shipping inside revenue | August 22%, September 9%, then none | None |

**Main reason:** revenue must mean the same thing in every month. From August to October, Google's revenue falls 34%, but only 16% when we compare goods with goods. The rest is Google changing what it counts.

**Also:** it is the guide's own example, and it includes Black Friday and Christmas.

**The price:** 168 fewer orders (4%).

**Loaded on 28 December 2026:** all 120 days, in all three layers. Sessions, orders and revenue equal BigQuery on every day.

**Loaded again on 29 December 2026:** the whole pipeline ran again for all 120 days. All 19 tables came out identical.

| Month | Sessions | Orders | Revenue |
|---|---|---|---|
| November 2016 | 113,972 | 955 | $132,891 |
| December 2016 | 79,124 | 1,450 | $167,324 |
| January 2017 | 64,694 | 713 | $106,248 |
| February 2017 | 62,192 | 733 | $116,112 |
| **Total** | **319,982** | **3,851** | **$522,575** |

## Three fixes for misleading numbers

Decided on 2 January 2027. In all three cases Google counts correctly, but one number mixes two different groups. We delete nothing: the totals of sessions, orders, revenue and bounces still equal Google's. We make the groups visible.

| Topic | Decision | Why | Alternative |
|---|---|---|---|
| Product views | A page address ending in `.axd`, the real product page, counts as a view too | Google sends its view event only for the quick view pop-up. 14,962 visits opened only a real product page, so view to cart looked like 40.1% instead of 29.0% | Keep the number and add a warning |
| Both kinds of views | Quick views and product page views are also two separate metrics | The address is our own rule, so the reader can see both parts | Only the total |
| Repeated view events | 1,147 events are left out | Almost all repeat a quick view of the same product | Count them twice |
| Product pages without a known product | 490 of 59,216 openings (0.8%) count for the visit, not for a product. The product is found by what visitors added to the cart on that page, then by its title | An "Unknown" product would appear as "viewed but never bought" | A product called Unknown |
| Visitors from `mall.googleplex.com` | Each visitor gets a group: "Google site" or "Other" | They make 28.5% of the revenue in 5.3% of the visits. Referral converts at 4.92% with them, and 0.74% without | Delete them, or give them their own channel: no longer equal to Google |
| The group belongs to the visitor | All visits of such a browser are in the group | If only the visit is marked, Referral still shows 2.44%, because many come back another way | Mark only the visit |
| Name of the group | "Google site" | The domain belongs to Google's headquarters, but the data does not prove that they are staff | "Employees" |
| Bounce rate in the shop | A second metric, for visits that start in the shop (`shop.`) | 42% of the visits start on a separate front page (`www.`), which makes 52% of all bounces. In the shop the rate is 40.3%, not 48.6% | Change the bounce rate itself: no longer equal to Google |
| Where the group is kept | A visit is marked in Silver. The group is in `dim_visitor`, which is rebuilt from all dates | A visitor who comes from that site later also changes the group of the earlier visits | In `fct_sessions`: old dates would keep the old group |
| Rows of product pages | One row at position 0 in `fct_product_events`, with the product from `dim_page` | All product metrics stay in one table, and Google's own positions start at 1 | An own table |
| Limit for unknown product pages | The load fails when more than 2% have no known product. Today it is 0.8% | More would mean that the website changed its addresses | No limit |
| Rules for the AI in the Ossie file | When channels are compared, it also gives the result without the Google site group. It never divides sales by views, and never says "employees" | Otherwise it would repeat the misleading conclusions | Leave it to the reader |
| Checks | They stay strict, and expect the new rows exactly | A check that is switched off finds nothing | Allow a small difference |

**Checked after the change:** sessions, orders, revenue, bounces, users and page views equal BigQuery on all 120 days. So do the quick views, the opened product pages and the visits with a view. 28 of 31 metrics are the same as before, and the 3 view metrics changed as planned.

## Known limits of the data

- **Google does not name the product of a real product page.** We find it by the page address. 56 visits opened `/shop.axd`, which is not a product, and count as a visit with a view (0.1%).
- **Some products are still sold more often than they are viewed.** Some carts were filled in an earlier visit, and some events are missing in Google's data.
- **The group "Google site" can be too small.** A visitor on another device, or without cookies, is not recognised.
- **One order is 15% of February's revenue:** $17,859.50 on 14 February 2017. February revenue is 9.3% higher than January with it, and 7.5% lower without it.
- **A note on page 1 of the report says this**, so the growth of February is not misread.
- **A second large order:** $7,003.50 on 12 December 2016. Revenue of that week is 3.5% higher than the week before with it, and 8.9% lower without it.
- **Three days have 1.5 times the usual visits of their week, or more:** 5 December (4,265, mostly Social), 19 December (3,222, several channels) and 24 January (3,618, mostly Direct). The data shows where the visits came from, not why.
- **We keep all these peaks**, because they are real. The Ossie file tells the AI analyst to name them. Removing them would make our totals differ from Google's.
- **Revenue is goods only**, without tax and shipping, in the months we load.
- **A few categories are less detailed.** A sale only says "Apparel", not "Men's" or "Women's".
- **Gift cards count as products:** 24 orders, $3,033 (0.6% of product revenue). Paying with a gift card is not visible in the data.
- **Discounts are already inside the price.** 50 orders name a coupon, but Google gives no discount amount.
- **100 visits have several orders under one order ID.** We count each one, as Google does. Their orders add up to $595 more than Google's visit totals, which we use for revenue.
- **The load gives 11 warnings for 23 February 2017, and that is expected.** On that day Google copied one item's price and quantity to every item in 11 orders. Example: two hoodies at $44.79 were recorded at $1.59, the price of a sticker in the same order. The order amounts are right, so revenue is right. Only the product revenue of these orders is wrong.
- **A visitor is a browser**, not a person.
- **City is often unknown**, so reports should use country.
- **182 large orders (100 or more units) make 34% of product revenue.** The typical order is $52, the average $136.
- **Half of the November visits came from Social**, mostly YouTube, and bought almost nothing. This makes November's conversion look low.
- **Some products are viewed under one name and sold under another.** 10 of the 37 products that look "viewed but never bought" were sold, for example Yoga Mat as Yoga Mat Purple. The report leaves them out of that list, with a note, and we keep the product table as Google sends it.

## Still open

- The README, the architecture diagram and the automatic checks on GitHub
