# Evaluation: Llama 3.2 3B Instruct (Q4_K_M), prompt v2, on Apple M3 Pro, llama.cpp in Docker, 8 CPU threads

40 questions, run 2026-12-16. Temperature 0.

holdout: questions written after the v1 error analysis (h01-h55), not used to write the v1 or v2 prompt.

| Split | n | First attempt | Final | Strict |
|---|---|---|---|---|
| holdout | 40 | 42.5 % | 47.5 % | 32.5 % |

All questions:

| Metric | Value |
|---|---|
| Execution accuracy, first attempt | 42.5 % |
| Execution accuracy, after self-correction | 47.5 % |
| Execution accuracy, strict (no extra columns) | 32.5 % |
| Questions with a query that runs | 90.0 % |
| Fixed by feeding back the database error | 2 |
| Answers with a number not found in the result | 0 of 36 |
| One-row answers that state the value | 21/22 |
| Same, results that are not all NULL | 21/21 |
| SQL time per question, median / p90 | 4.5 s / 10.7 s |
| Question to answer, median | 7.5 s |

## By category (dev split)

| Category | n | First attempt | Final |
|---|---|---|---|

## Failures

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
WHERE launched_on IS NOT NULL
```
Returned [[220.04]], expected [[218.74]]

**h25 (holdout, group_by)** Gross margin by region in 2026

```sql
SELECT region, ROUND(100.0 * SUM(gross_margin), 1) AS gross_margin_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
GROUP BY region ORDER BY gross_margin_pct DESC
```
Returned [['Western Europe', 271164192.0], ['Central Europe', 122780572.0], ['Southern Europe', 82201551.0]], expected [['Central Europe', 1227805.72], ['Nordics', 430569.27], ['Southern Europe', 822015.51]]

**h26 (holdout, ranking)** Which 3 customers placed the most orders in 2025, counting every status?

```sql
SELECT c.company_name, COUNT(*) AS orders
FROM customers c
WHERE strftime('%Y', signup_date) = '2025'
GROUP BY c.company_name
ORDER BY orders DESC
LIMIT 3
```
Returned [['Alpine Gear Gdansk', 1], ['Alpine Outdoor Cologne', 1], ['Alpine Outdoor Turin', 1]], expected [['Basecamp Outdoor Paris'], ['Basecamp Sports Cologne'], ['Meadow Mountain Shop']]

**h27 (holdout, ranking)** Which product had the highest gross margin in 2026?

```sql
SELECT product_name, ROUND(100.0 * SUM(gross_margin) / SUM(revenue), 1) AS gross_margin_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
GROUP BY product_name
ORDER BY gross_margin_pct DESC
LIMIT 1
```
Returned [['Dynamic Rope 60m', 55.1]], expected [['Arctic -20 Down Bag']]

**h33 (holdout, time_series)** Number of support tickets opened per month in 2026

```sql
SELECT 
  strftime('%Y-%m', o.order_date) AS month, 
  COUNT(DISTINCT st.ticket_id) AS tickets_opened
FROM orders o
JOIN support_tickets st ON o.order_id = st.order_id
WHERE o.order_date BETWEEN '2026-01-01' AND '2026-11-30'
GROUP BY month
ORDER BY month
```
Returned [['2026-01', 21], ['2026-02', 11], ['2026-03', 12]], expected [['2026-01', 17], ['2026-02', 20], ['2026-03', 10]]

**h34 (holdout, time_series)** Units sold per quarter in 2024

```sql
SELECT 
  ROUND(CAST(strftime('%Y-%m', order_date) AS INTEGER) / 3) AS quarter,
  ROUND(SUM(quantity), 0) AS units_sold
FROM sales_lines
WHERE strftime('%Y', order_date) = '2024'
GROUP BY quarter
ORDER BY quarter
```
Returned [[674.0, 42558.0]], expected [[1, 7980], [2, 8868], [3, 12935]]

**h35 (holdout, time_series)** Number of marketplace orders per month in 2026, counting every status

```sql
SELECT 
  strftime('%Y-%m', order_date) AS month, 
  COUNT(order_id) AS num_orders
FROM orders
WHERE strftime('%Y', order_date) = '2026'
GROUP BY month
ORDER BY month
```
Returned [['2026-01', 215], ['2026-02', 174], ['2026-03', 185]], expected [['2026-01', 32], ['2026-02', 19], ['2026-03', 25]]

**h37 (holdout, business_rule)** What percentage of 2026 orders were cancelled?

```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN status = 'cancelled' THEN 1 END) / COUNT(*), 1) AS cancelled_orders_pct
FROM orders
```
Returned [[4.0]], expected [[4.43]]

**h39 (holdout, business_rule)** What was the average number of days to ship an order to a customer in Norway in 2025?

```sql
SELECT ROUND(AVG(shipped_date - order_date), 2) AS avg_days_to_ship
FROM orders
WHERE strftime('%Y', order_date) = '2025' AND country = 'Norway'
```
Error: no such column: country

**h41 (holdout, join)** Who is the manager of each Account Manager?

```sql
SELECT account_manager, full_name AS manager_name
FROM employees
WHERE title = 'Account Manager'
```
Error: no such column: account_manager

**h42 (holdout, join)** How many orders did customers in Germany place in 2025, counting every status?

```sql
SELECT COUNT(DISTINCT order_id) AS num_orders
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025' AND country = 'Germany'
```
Returned [[383]], expected [[407]]

**h44 (holdout, join)** How many support tickets are linked to returned orders?

```sql
SELECT COUNT(DISTINCT ticket_id) AS returned_tickets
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

**h46 (holdout, tickets)** How many high or urgent priority tickets were opened in 2026?

```sql
SELECT COUNT(*) AS high_urgent_tickets
FROM support_tickets
WHERE strftime('%Y', opened_at) = '2026'
  AND priority = 'high' OR priority = 'urgent'
```
Returned [[92]], expected [[57]]

**h49 (holdout, tickets)** What percentage of tickets have no satisfaction score?

```sql
SELECT ROUND(100.0 * COUNT(*) / COUNT(csat_score), 1) AS no_csat_pct
FROM support_tickets
```
Returned [[150.9]], expected [[33.71]]

**h51 (holdout, multi_step)** How many customers placed an order in each of the years 2024, 2025 and 2026, counting every status?

```sql
SELECT strftime('%Y', order_date) AS year, COUNT(DISTINCT customer_id) AS num_customers
FROM sales_lines
GROUP BY year
```
Returned [['2024', 140], ['2025', 196], ['2026', 247]], expected [[138]]

**h52 (holdout, multi_step)** Which product categories had lower revenue in 2026 than in 2025?

```sql
SELECT p.category, ROUND(SUM(CASE WHEN strftime('%Y', order_date) = '2025' THEN revenue ELSE 0 END), 2) AS revenue_2025,
  ROUND(SUM(CASE WHEN strftime('%Y', order_date) = '2026' THEN revenue ELSE 0 END), 2) AS revenue_2026,
  ROUND(100.0 * (SUM(CASE WHEN strftime('%Y', order_date) = '2026' THEN revenue ELSE 0 END) - SUM(CASE WHEN strftime('%Y', order_date) = '2025' THEN revenue ELSE 0 END)) / SUM(CASE WHEN strftime('%Y', order_date) = '2025' THEN revenue ELSE 0 END), 1) AS revenue_decrease_pct
FROM sales_lines s
JOIN products p ON s.product_id = p.product_id
WHERE strftime('%Y', order_date) IN ('2025', '2026')
GROUP BY p.category
HAVING ROUND(100.0 * (SUM(CASE WHEN strftime('%Y', order_date) = '2026' THEN revenue ELSE 0 END) - SUM(CASE WHEN strftime('%Y', order_date) = '2025' THEN revenue ELSE 0 END)) / SUM(CASE WHEN strftime('%Y', order_date) = '2025' THEN revenue ELSE 0 END), 1) < 1
ORDER BY revenue_decrease_pct DESC
```
Returned [['Electronics', 1446439.38, 1451292.44, 0.3], ['Footwear', 1447756.36, 1258643.05, -13.1]], expected [['Footwear']]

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
AND order_id IN (SELECT order_id FROM orders WHERE status = 'shipped' AND strftime('%Y', order_date) = '2025')
AND order_id IN (SELECT order_id FROM order_items WHERE quantity > 0 AND strftime('%Y', order_date) = '2025')
```
Returned [[None]], expected [[49680.46]]

**h55 (holdout, multi_step)** In which month of 2026 was the share of web orders highest, counting every status?

```sql
SELECT strftime('%Y-%m', order_date) AS month, ROUND(100.0 * COUNT(CASE WHEN channel = 'web' THEN order_id END) / COUNT(order_id), 1) AS web_share
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026'
GROUP BY month
ORDER BY web_share DESC
LIMIT 1
```
Returned [['2026-06', 27.6]], expected [['2026-03']]

