# Evaluation: Llama 3.2 3B Instruct (Q4_K_M), prompt v1, on Apple M3 Pro, llama.cpp in Docker, 8 CPU threads

40 questions, run 2026-12-16. Temperature 0.

holdout: questions written after the v1 error analysis (h01-h55), not used to write the v1 or v2 prompt.

| Split | n | First attempt | Final | Strict |
|---|---|---|---|---|
| holdout | 40 | 40.0 % | 42.5 % | 30.0 % |

All questions:

| Metric | Value |
|---|---|
| Execution accuracy, first attempt | 40.0 % |
| Execution accuracy, after self-correction | 42.5 % |
| Execution accuracy, strict (no extra columns) | 30.0 % |
| Questions with a query that runs | 82.5 % |
| Fixed by feeding back the database error | 1 |
| Answers with a number not found in the result | 0 of 33 |
| One-row answers that state the value | 15/18 |
| Same, results that are not all NULL | 15/16 |
| SQL time per question, median / p90 | 4.5 s / 18.4 s |
| Question to answer, median | 7.5 s |

## By category (dev split)

| Category | n | First attempt | Final |
|---|---|---|---|

## Failures

**h16 (holdout, aggregate)** How many orders have the status processing?

```sql
SELECT COUNT(*) AS num_orders
FROM sales_lines
WHERE order_date BETWEEN '2024-01-01' AND '2026-11-30'
  AND status = 'processing'
```
Error: no such column: status

**h18 (holdout, aggregate)** How many distinct customers placed at least one order in 2026, counting every status?

```sql
SELECT COUNT(DISTINCT customer_id) AS distinct_customers
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026'
```
Returned [[247]], expected [[249]]

**h19 (holdout, aggregate)** What is the average list price of the products that are still sold?

```sql
SELECT ROUND(AVG(list_price), 2) AS avg_list_price
FROM products
WHERE launched_on IS NULL
```
Returned [[None]], expected [[218.74]]

**h23 (holdout, group_by)** Number of orders by status in 2025

```sql
SELECT strftime('%Y', order_date) AS year, status, COUNT(*) AS num_orders
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
GROUP BY status
ORDER BY num_orders DESC
```
Error: no such column: status

**h25 (holdout, group_by)** Gross margin by region in 2026

```sql
SELECT region, ROUND(100.0 * SUM(gross_margin) / SUM(revenue), 1) AS gross_margin_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
GROUP BY region ORDER BY gross_margin_pct DESC
```
Returned [['Nordics', 44.8], ['Western Europe', 44.2], ['Southern Europe', 44.1]], expected [['Central Europe', 1227805.72], ['Nordics', 430569.27], ['Southern Europe', 822015.51]]

**h27 (holdout, ranking)** Which product had the highest gross margin in 2026?

```sql
SELECT product_name, ROUND(100.0 * SUM(gross_margin) / SUM(revenue), 1) AS gross_margin_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
GROUP BY product_name
ORDER BY gross_margin_pct DESC
LIMIT 1
```
Returned [['Dynamic Rope 60m', 55.1]], expected [['Arctic -20 Down Bag']]

**h34 (holdout, time_series)** Units sold per quarter in 2024

```sql
SELECT 
  strftime('%Y-%m', order_date) AS quarter,
  ROUND(SUM(quantity), 0) AS units_sold
FROM sales_lines
WHERE strftime('%Y', order_date) = '2024'
GROUP BY quarter
ORDER BY quarter
```
Returned [['2024-01', 2965.0], ['2024-02', 2470.0], ['2024-03', 2545.0]], expected [[1, 7980], [2, 8868], [3, 12935]]

**h35 (holdout, time_series)** Number of marketplace orders per month in 2026, counting every status

```sql
SELECT 
  strftime('%Y-%m', order_date) AS year_month, 
  COUNT(*) AS num_orders
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026'
GROUP BY year_month
ORDER BY year_month
```
Returned [['2026-01', 444], ['2026-02', 346], ['2026-03', 366]], expected [['2026-01', 32], ['2026-02', 19], ['2026-03', 25]]

**h36 (holdout, business_rule)** What was the value of returned orders in 2025, at the price after discount?

```sql
SELECT ROUND(SUM(discount * quantity * unit_price), 2) AS total_returned
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025' AND revenue < 0
```
Returned [[None]], expected [[207427.55]]

**h37 (holdout, business_rule)** What percentage of 2026 orders were cancelled?

```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN status = 'cancelled' THEN 1 END) / COUNT(*), 1) AS cancelled_pct
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026' AND status = 'cancelled'
```
Error: no such column: status

**h39 (holdout, business_rule)** What was the average number of days to ship an order to a customer in Norway in 2025?

```sql
SELECT ROUND(AVG(DATEDIFF(julianday(T1.shipped_date), julianday(T1.order_date))), 2) AS avg_days_to_ship
FROM orders AS T1
JOIN sales_lines AS T2 ON T1.order_id = T2.order_id
WHERE strftime('%Y', T1.order_date) = '2025' AND T1.region = 'Nordics' AND T1.country = 'Norway'
```
Error: no such function: DATEDIFF

**h40 (holdout, business_rule)** What was the revenue in 2025 from order lines sold at a discount of 20% or more?

```sql
SELECT ROUND(SUM(quantity * unit_price * (1 - discount)), 2) AS revenue_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025' AND discount >= 0.20
```
Returned [[11241.98]], expected [[11242.1]]

**h42 (holdout, join)** How many orders did customers in Germany place in 2025, counting every status?

```sql
SELECT COUNT(*) AS num_orders
FROM orders
WHERE strftime('%Y', order_date) = '2025' AND country = (SELECT region FROM customers WHERE customer_id IN (SELECT customer_id FROM orders WHERE strftime('%Y', order_date) = '2025' AND country = 'Germany'))
```
Error: no such column: country

**h43 (holdout, join)** Which customers have opened more than 5 support tickets?

```sql
SELECT customer_id, COUNT(*) AS tickets
FROM support_tickets
GROUP BY customer_id
HAVING COUNT(*) > 5
```
Returned [[15, 6], [22, 6], [33, 10]], expected [['Baltic Trading'], ['Glacier Mountain Shop'], ['Ridge Sports Paris']]

**h44 (holdout, join)** How many support tickets are linked to returned orders?

```sql
SELECT COUNT(*) AS num_tickets
FROM support_tickets
WHERE order_id IN (SELECT order_id FROM sales_lines WHERE status = 'returned')
```
Error: no such column: status

**h45 (holdout, join)** How many customers are served by each Regional Sales Manager's team of account managers?

```sql
SELECT e.region, COUNT(DISTINCT c.customer_id) AS num_customers
FROM employees e
JOIN customers c ON e.account_manager_id = c.account_manager_id
GROUP BY e.region
```
Error: no such column: e.account_manager_id

**h48 (holdout, tickets)** What is the longest time any ticket took to resolve, in hours?

```sql
SELECT MAX(resolved_at - opened_at) AS max_resolution_time
FROM support_tickets
```
Returned [[1]], expected [[371.9]]

**h49 (holdout, tickets)** What percentage of tickets have no satisfaction score?

```sql
SELECT ROUND(100.0 * COUNT(*) / COUNT(CASE WHEN csat_score IS NOT NULL THEN ticket_id END), 1) AS no_csat_pct
FROM support_tickets
```
Returned [[150.9]], expected [[33.71]]

**h50 (holdout, tickets)** Which ticket priority has the highest average satisfaction score?

```sql
SELECT priority, ROUND(AVG(csat_score), 2) AS avg_csat
FROM support_tickets WHERE csat_score IS NOT NULL
GROUP BY priority
ORDER BY avg_csat DESC
```
Returned [['urgent', 4.11], ['high', 3.77], ['medium', 3.42]], expected [['urgent']]

**h51 (holdout, multi_step)** How many customers placed an order in each of the years 2024, 2025 and 2026, counting every status?

```sql
SELECT 
  strftime('%Y', order_date) AS year, 
  COUNT(*) AS num_customers
FROM sales_lines
GROUP BY year
```
Returned [['2024', 4349], ['2025', 5060], ['2026', 5282]], expected [[138]]

**h53 (holdout, multi_step)** What share of 2025 revenue came from the 10 customers with the most 2025 revenue, in percent?

```sql
SELECT ROUND(100.0 * SUM(revenue) / SUM(revenue), 2) AS revenue_share
FROM (
  SELECT customer_id, SUM(revenue) AS revenue
  FROM sales_lines
  WHERE strftime('%Y', order_date) = '2025'
  GROUP BY customer_id
  ORDER BY SUM(revenue) DESC
  LIMIT 10
) AS top_customers
```
Returned [[100.0]], expected [[47.3]]

**h54 (holdout, multi_step)** What was the average 2025 revenue per customer, counting only customers who bought something in 2025?

```sql
SELECT ROUND(AVG(revenue), 2) AS avg_revenue
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
AND revenue > 0
```
Returned [[1924.38]], expected [[49680.46]]

**h55 (holdout, multi_step)** In which month of 2026 was the share of web orders highest, counting every status?

```sql
WITH monthly_web_orders AS (
  SELECT 
    strftime('%Y-%m', order_date) AS month,
    SUM(CASE WHEN channel = 'web' THEN revenue ELSE 0 END) AS web_revenue
  FROM sales_lines
  GROUP BY month
)
SELECT month, ROUND(web_revenue, 2) AS web_revenue_eur
FROM monthly_web_orders
ORDER BY web_revenue DESC
LIMIT 1
```
Returned [['2024-12', 61038.65]], expected [['2026-03']]

