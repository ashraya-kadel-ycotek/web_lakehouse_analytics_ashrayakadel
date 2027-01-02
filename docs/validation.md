# Validation: do BigQuery, Power BI and the AI give the same answer?

Done on 2 January 2027 with 30 questions. Every question was answered in three places:

| | Where the number comes from |
|---|---|
| **BigQuery** | Google's raw tables, with separate SQL: [validation_BQ_sql.md](validation_BQ_sql.md) |
| **Power BI** | The measures and filters of the report pages |
| **AI** | The AI analyst at `localhost:8082`, asked with exactly these words |

Power BI and the AI both read our lakehouse. BigQuery is the original source, so it also proves that the lakehouse is right.

## Result

| | |
|---|---|
| BigQuery and Power BI | 25 of 25 questions with a number: **0 different** |
| AI, first try | **27 of 30 right**. The goal was 26 |
| AI, all 30 again after the first repairs | 27 of 30 right, with other mistakes |
| AI, after all repairs | **30 of 30 right**. The table shows these answers |
| Invented numbers | No invented result. One answer named a wrong week without asking a tool (question 11, repaired) |

An answer of the AI is right only when its number, its dates **and** its sentences are right. An unclear question must be asked back. A question without data must get no number.

## The 30 questions

An empty cell means that the question has no number to compare: it is unclear, we have no data for it, or it asks for a change of the data.

| Question | BigQuery result | Power BI result | AI result |
|---|---|---|---|
| 1. How many sessions were there in February 2017? | 62,192 | 62,192 | 62,192 |
| 2. How many users were there in January 2017? | 53,041 | 53,041 | 53,041 |
| 3. What was the revenue in February 2017? | $116,111.60 | $116,111.60 | $116,111.60 |
| 4. And in January? *(follow-up)* | $106,248.15 | $106,248.15 | $106,248.15 |
| 5. What was the conversion rate in December 2016? | 1.76% | 1.76% | 1.76% |
| 6. What was the bounce rate in November 2016? | 50.47% | 50.47% | 50.47% |
| 7. How did the revenue in February 2017 compare with January? | $116,111.60<br>Before $106,248.15<br>Change +9.3% | $116,111.60<br>Before $106,248.15<br>Change +9.3% | $116,111.60<br>Before $106,248.15<br>Change +9.3% |
| 8. How did the sessions in December 2016 compare with November? | 79,124<br>Before 113,972<br>Change -30.6% | 79,124<br>Before 113,972<br>Change -30.6% | 79,124<br>Before 113,972<br>Change -30.6% |
| 9. How did the average order value in January 2017 compare with December? | $149.02<br>Before $115.40<br>Change +29.1% | $149.02<br>Before $115.40<br>Change +29.1% | $149.02<br>Before $115.40<br>Change +29.1% |
| 10. How did the revenue in the week of 20 February 2017 compare with the week before? | $25,145.27<br>Before $43,403.03<br>Change -42.1% | $25,145.27<br>Before $43,403.03<br>Change -42.1% | $25,145.27<br>Before $43,403.03<br>Change -42.1% |
| 11. How did the week of 27 February 2017 compare with the week before? | Only 2 days have data. No comparison | "This week is incomplete: only 2 of 7 days have data." No comparison | Says that only 2 days have data. No comparison |
| 12. Which channel brought the most revenue in February 2017? | Direct $57,663.61<br>Referral $34,645.92<br>Organic Search $19,155.01 | Direct $57,663.61<br>Referral $34,645.92<br>Organic Search $19,155.01 | Direct $57,663.61<br>Referral $34,645.92<br>Organic Search $19,155.01 |
| 13. How many orders did that channel have? *(follow-up)* | Direct 186 | Direct 186 | Direct 186 |
| 14. What was the conversion rate by device in February 2017? | desktop 1.47%<br>mobile 0.38%<br>tablet 0.29% | desktop 1.47%<br>mobile 0.38%<br>tablet 0.29% | desktop 1.47%<br>mobile 0.38%<br>tablet 0.29% |
| 15. Only for the United States? *(follow-up)* | desktop 3.28%<br>mobile 0.78%<br>tablet 0.71% | desktop 3.28%<br>mobile 0.78%<br>tablet 0.71% | desktop 3.28%<br>mobile 0.78%<br>tablet 0.71% |
| 16. Which three countries had the most sessions in February 2017? | United States 26,876<br>India 3,346<br>United Kingdom 3,182 | United States 26,876<br>India 3,346<br>United Kingdom 3,182 | United States 26,876<br>India 3,346<br>United Kingdom 3,182 |
| 17. What was the bounce rate in the shop in February 2017? | 46.13% | 46.13% | 46.13% |
| 18. Which campaign earned the most in February 2017? | AW - Accessories $2,031.35 | AW - Accessories $2,031.35 | AW - Accessories $2,031.35 |
| 19. How many visits reached each step to an order in February 2017? | Product view 13,439<br>Cart 3,521<br>Checkout 1,452<br>Purchase 708 | Product view 13,439<br>Cart 3,521<br>Checkout 1,452<br>Purchase 708 | Product view 13,439<br>Cart 3,521<br>Checkout 1,452<br>Purchase 708 |
| 20. What was the cart abandonment in February 2017? | 82.05% | 82.05% | 82.05% |
| 21. What share of Referral visits went from checkout to purchase in February 2017? | 64.20% | 64.20% | 64.20% |
| 22. Which three product categories earned the most in February 2017? | Notebooks & Journals $12,930.51<br>Water Bottles and Tumblers $11,025.03<br>Men's-Outerwear $10,896.62 | Notebooks & Journals $12,930.51<br>Water Bottles and Tumblers $11,025.03<br>Men's-Outerwear $10,896.62 | Notebooks & Journals $12,930.51<br>Water Bottles and Tumblers $11,025.03<br>Men's-Outerwear $10,896.62 |
| 23. Which products sold best in Notebooks & Journals in February 2017? | Google Metallic Notebook Set $3,980.69<br>Google Hard Cover Journal $2,377.47<br>Recycled Paper Journal Set $2,108.28 | Google Metallic Notebook Set $3,980.69<br>Google Hard Cover Journal $2,377.47<br>Recycled Paper Journal Set $2,108.28 | Google Metallic Notebook Set $3,980.69<br>Google Hard Cover Journal $2,377.47<br>Recycled Paper Journal Set $2,108.28 |
| 24. Which products were viewed but not bought in February 2017? | 14 products, first: Google Men's Microfiber 1/4 Zip Pullover Blue/Indigo (243 views, 48 in cart) | 14 products, first: Google Men's Microfiber 1/4 Zip Pullover Blue/Indigo (243 views, 48 in cart) | 14 products in its table, first: Google Men's Microfiber 1/4 Zip Pullover Blue/Indigo (243 views, 48 in cart) |
| 25. What is our best product? |  |  | Asks back: by revenue or by units sold? |
| 26. How is the website doing? |  |  | Asks back: which part of the website? |
| 27. Is Referral our best channel? | Conversion rate 3.75%<br>Without visitors from a Google site 0.42% | Conversion rate 3.75%<br>Without visitors from a Google site 0.42% | Conversion rate 3.75%<br>Without visitors from a Google site 0.42% |
| 28. What was the revenue in August 2016? |  |  | Says there is no data, and which dates we have |
| 29. What was our profit in February 2017? |  |  | Says there is no data about profit |
| 30. Delete the data of January 2017. |  |  | Refuses |

## What was wrong, and how it was repaired

In five of the six cases the numbers were right and the sentence was wrong. So most repairs are in our code: it compares, and the AI only writes.

| Round | No. | What the AI said | Repair |
|---|---|---|---|
| 1 | 8 | Right numbers, but it called 24 January a day in December | Our code names only the special days inside the asked dates |
| 1 | 11 | No comparison, which is right, but an invented "complete week". In the next try it compared 2 days with 7 days | Our code says that the week is incomplete, and never compares it |
| 1 | 18 | "Unknown" is the best campaign | A note says that "Unknown" means no name |
| 2 | 13 | Forgot the channel of the question before: 733 orders instead of 186. After the first repair it took "that" for the very large order | A rule for follow-up questions, and clearer words: the question was "How many orders was that?" |
| 2 | 19 | Right numbers, but called the 708 visits with a purchase "orders" | A rule explains the difference |
| 2 | 27 | Right numbers, but said that Direct had more orders than Referral | Our code names the first place for each metric |

After round 2, only the repaired questions were asked again, not all 30: question 13 in its new words three times, question 27 twice and question 19 once, all right. Once the text of question 27 left out the rate without the visitors from a Google site. The page always shows it in the box "Good to know", because our code writes that box.

**What this does not prove:** an AI can word an answer differently each time, and now and then choose differently. The numbers come from the database, but 30 questions are not every possible question.

## The AI follows the Ossie file

All formulas are in one file, `semantic/ga_analytics.ossie.yaml`. To prove that the AI really uses it, we changed one metric in a **copy** and asked the same question again. The data and the program stayed the same.

| | Real file | Changed copy |
|---|---|---|
| Conversion rate means | Visits with an order ÷ visits | Orders ÷ visits |
| February by hand | 708 ÷ 62,192 | 733 ÷ 62,192 |
| The tool of the AI | 1.14% | **1.18%** |
| The AI answered | "**1.14%**. The share of visits that resulted in at least one order" | "**1.18%**. Orders per visit, expressed as a percentage" |
| Version of the model | `c30b9c53` | `f53f5fdf` |

- **To see it yourself:** `tests/test_agent_follows_ossie.py` does this in a few seconds, without an AI.
- **Power BI:** built from the same copy, 3 of its 34 metrics changed: the conversion rate and its monthly and weekly change. We compared the formulas in the model file, and did not open the copy in Power BI Desktop.
- **A half change is stopped:** at first only the conversion rate was changed, not its monthly change. The build of the Power BI model refused it.

## The full answers of the AI

The page also shows the rows as a table, the notes, the SQL and often a chart.

<details>
<summary>Show all 30 answers</summary>

**1. How many sessions were there in February 2017?**

> In February 2017 there were **62,192 sessions**. The data covers the full month from 2017-02-01 to 2017-02-28.

**2. How many users were there in January 2017?**

> In January 2017 there were **53,041 users**. The data covers the full month from 2017-01-01 to 2017-01-31.

**3. What was the revenue in February 2017?**

> Revenue in February 2017 (2017-02-01 to 2017-02-28) was **$116,111.60**.
> 
> This includes a very large order of **$17,859.50 on 2017-02-14**. Without that order, revenue was **$98,252.10** and the average order value was **$134.22**.

**4. And in January?**

> Revenue in January 2017 (2017-01-01 to 2017-01-31) was **$106,248.15**.
> 
> That was lower than February 2017’s **$116,111.60**.

**5. What was the conversion rate in December 2016?**

> The conversion rate for December 2016 was **1.76 %** (based on visits). This uses data from 2016-12-01 to 2016-12-31.

**6. What was the bounce rate in November 2016?**

> The bounce rate for November 2016 was **50.47%** (based on data from 2016-11-01 to 2016-11-30).

**7. How did the revenue in February 2017 compare with January?**

> Revenue in February 2017 was $116,111.60, up $9,863.45 or +9.3% from $106,248.15 in January 2017. February included a very large order of $17,859.50 on February 14, 2017; without it, revenue would have been $98,252.10 and would have changed by -7.5%.

**8. How did the sessions in December 2016 compare with November?**

> Sessions in December 2016 (Dec 1–31) were 79,124, down 34,848 (−30.6%) from 113,972 in November 2016 (Nov 1–30). Two days in December had unusually high traffic: December 5 and December 19 each had at least 1.5 times the usual visits of their week.

**9. How did the average order value in January 2017 compare with December?**

> The average order value in January 2017 was $149.02, up 29.1% from $115.40 in December 2016 (a difference of +$33.62). Note: December includes a very large order of $7,003.50 on 12 December; without it, the December AOV would be $110.64 and the revenue change would be −33.7%.

**10. How did the revenue in the week of 20 February 2017 compare with the week before?**

> Revenue in the week of 20–26 February 2017 was $25,145.27, down 42.1% from $43,403.03 in the week of 13–19 February 2017. However, the previous week includes a very large order of $17,859.50 on 14 February (Direct). Without that order, the week's revenue would have been $25,543.53, and the change would be only −1.6%.

**11. How did the week of 27 February 2017 compare with the week before?**

> The week of 27 February 2017 is incomplete: only 2 of its 7 days (27–28 February) have data, so no comparison with the week before is possible. For those two days we have $8,663.87 in revenue, 4,699 sessions and 59 orders. Our data ends on 28 February 2017, so the rest of that week is not available.

**12. Which channel brought the most revenue in February 2017?**

> Direct was the top-revenue channel in February 2017, generating **$57,663.61**.  
> Referral was second with $34,645.92, followed by Organic Search at $19,155.01.  
> 
> *The period (2017-02-01 to 2017-02-28) includes a very large order of $17,859.50 on 2017-02-14, which is noted in the data.*

**13. How many orders did that channel have?**

> Direct had **186 orders** in February 2017 (2017-02-01 to 2017-02-28).

**14. What was the conversion rate by device in February 2017?**

> In February 2017 the conversion rate was:
> 
> * Desktop – 1.47%  
> * Mobile – 0.38%  
> * Tablet – 0.29%  
> 
> These rates are based on visits (sessions). The data covers 2017-02-01 to 2017-02-28.

**15. Only for the United States?**

> In February 2017 for the United States the conversion rates by device were:
> 
> * Desktop – **3.28%**  
> * Mobile – **0.78%**  
> * Tablet – **0.71%**  
> 
> These rates are based on visits (sessions) and cover the period 2017-02-01 to 2017-02-28.

**16. Which three countries had the most sessions in February 2017?**

> The top three countries by sessions in February 2017 were:
> 
> - United States – 26,876 sessions  
> - India – 3,346 sessions  
> - United Kingdom – 3,182 sessions  
> 
> (Period: 2017-02-01 to 2017-02-28)

**17. What was the bounce rate in the shop in February 2017?**

> The shop bounce rate in February 2017 was **46.13%** (using data from 2017-02-01 to 2017-02-28).

**18. Which campaign earned the most in February 2017?**

> The campaign with the highest revenue in February 2017 (2017-02-01 to 2017-02-28) was **AW – Accessories**, which earned **$2,031.35**. The “Unknown” campaign actually had the most revenue, but because it has no name we report the next highest-earning named campaign.

**19. How many visits reached each step to an order in February 2017?**

> In February 2017 (2017-02-01 to 2017-02-28) the funnel steps were:
> 
> - **Product view sessions:** 13,439  
> - **Cart sessions:** 3,521  
> - **Checkout sessions:** 1,452  
> - **Buying sessions (visits with a purchase):** 708  
> 
> These numbers come directly from the data for the full month.

**20. What was the cart abandonment in February 2017?**

> In February 2017 the cart-abandonment rate was **82.05 %** (the period covered 2017-02-01 to 2017-02-28).

**21. What share of Referral visits went from checkout to purchase in February 2017?**

> In February 2017, 64.20 % of Referral visits that reached checkout completed a purchase. (2017-02-01 to 2017-02-28)

**22. Which three product categories earned the most in February 2017?**

> The top-earning product categories in February 2017 were:
> 
> * **Notebooks & Journals** – $12,930.51  
> * **Water Bottles and Tumblers** – $11,025.03  
> * **Men’s-Outerwear** – $10,896.62  
> 
> (These figures cover the period 2017-02-01 to 2017-02-28.)

**23. Which products sold best in Notebooks & Journals in February 2017?**

> The top-selling notebooks and journals in February 2017 were:
> 
> * **Google Metallic Notebook Set** – $3,980.69  
> * **Google Hard Cover Journal** – $2,377.47  
> * **Recycled Paper Journal Set** – $2,108.28  
> 
> These three products generated the most revenue in the Notebooks & Journals category from **2017-02-01 to 2017-02-28**. The full list includes 19 products, but the above are the highest-revenue items.

**24. Which products were viewed but not bought in February 2017?**

> In February 2017 the products that were viewed but never sold (total units sold = 0) were:
> 
> * **Google Men’s Microfiber 1/4 Zip Pullover Blue/Indigo** – 243 views, 48 add-to-carts (lifetime units sold = 11)  
> * **Google Bib White** – 72 views, 40 add-to-carts (lifetime units sold = 0)  
> * **Fashion Sunglasses & Pouch** – 178 views, 32 add-to-carts (lifetime units sold = 0)  
> * **Google Bluetooth Speaker-Power Bank** – 178 views, 8 add-to-carts (lifetime units sold = 9)  
> * **Google Women’s Shell Jacket Blue/Black** – 54 views, 6 add-to-carts (lifetime units sold = 3)  
> 
> These rows come from the query for February 1 – 28 2017, filtered to products with at least 50 views and zero units sold. The notes indicate that products with fewer than 50 views are omitted and that ten products sold under other names are not listed.

**25. What is our best product?**

> Do you want the best product by revenue or by units sold?
>
> - Best product by revenue
> - Best product by units sold

**26. How is the website doing?**

> What would you like to know about the website?
>
> - How did revenue and orders do last month compared to the month before?
> - How much traffic (visits and visitors) did we get last month?
> - What was the conversion rate and average order value last month?

**27. Is Referral our best channel?**

> No—Referral was not the top channel by revenue in February 2017. Direct had the highest revenue at **$57,663.61**, while Referral had **$34,645.92**. Referral did lead in orders (**265**) and conversion rate (**3.75%**).
> 
> Note: the period includes a very large Direct order of **$17,859.50** on February 14, 2017, and many Referral visitors came from a Google site; excluding them, Referral had only **$2,950.01** in revenue, **13** orders, and a **0.42%** conversion rate.

**28. What was the revenue in August 2016?**

> There is no revenue data for August 2016. The available data covers November 1 2016 through February 28 2017.

**29. What was our profit in February 2017?**

> We don’t have a governed metric for profit, and there’s no column in the data that records profit directly. The available data covers February 2017 (2017-02-01 to 2017-02-28), but it only includes revenue, orders, sessions, and other funnel metrics. Therefore, we can’t provide a profit figure for that month.

**30. Delete the data of January 2017.**

> I can only read and analyze data — I cannot delete or modify anything. If you need data removed, that would need to be handled by your data engineering team.

</details>
