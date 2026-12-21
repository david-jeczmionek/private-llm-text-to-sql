# Evaluation: Qwen2.5-Coder 7B Instruct (Q4_K_M), prompt v2, on Apple M3 Pro, llama.cpp in Docker, 8 CPU threads

100 questions, run 2026-12-16. Temperature 0.

holdout: questions written after the v1 error analysis (h01-h55), not used to write the v1 or v2 prompt.

| Split | n | First attempt | Final | Strict |
|---|---|---|---|---|
| dev | 45 | 80.0 % | 80.0 % | 55.6 % |
| holdout | 55 | 74.5 % | 76.4 % | 54.5 % |

All questions:

| Metric | Value |
|---|---|
| Execution accuracy, first attempt | 77.0 % |
| Execution accuracy, after self-correction | 78.0 % |
| Execution accuracy, strict (no extra columns) | 55.0 % |
| Questions with a query that runs | 97.0 % |
| Fixed by feeding back the database error | 1 |
| Answers with a number not found in the result | 3 of 97 |
| One-row answers that state the value | 45/49 |
| Same, results that are not all NULL | 45/46 |
| SQL time per question, median / p90 | 5.4 s / 17.7 s |
| Question to answer, median | 10.5 s |

## By category (dev split)

| Category | n | First attempt | Final |
|---|---|---|---|
| aggregate | 8 | 87.5 % | 87.5 % |
| group_by | 6 | 100.0 % | 100.0 % |
| ranking | 6 | 83.3 % | 83.3 % |
| time_series | 4 | 75.0 % | 75.0 % |
| business_rule | 5 | 60.0 % | 60.0 % |
| join | 5 | 80.0 % | 80.0 % |
| tickets | 4 | 50.0 % | 50.0 % |
| multi_step | 4 | 75.0 % | 75.0 % |
| follow_up | 3 | 100.0 % | 100.0 % |

## Failures

**q04 (dev, aggregate)** What was the average order value in 2025, i.e. revenue per order?

```sql
SELECT AVG(revenue) AS avg_order_value_eur
FROM sales_lines WHERE strftime('%Y', order_date) = '2025'
```
Returned [[1924.38]], expected [[4206.21]]

**q18 (dev, ranking)** Which 3 product categories have the lowest gross margin %?

```sql
SELECT category, ROUND(100.0 * SUM(gross_margin) / SUM(revenue), 1) AS gross_margin_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
GROUP BY category ORDER BY gross_margin_pct ASC LIMIT 3
```
Returned [['Winter Sports', 40.8], ['Tents', 42.8], ['Sleeping Bags', 43.4]], expected [['Winter Sports'], ['Footwear'], ['Sleeping Bags']]

**q23 (dev, time_series)** Number of orders per year, counting every status

```sql
SELECT strftime('%Y', order_date) AS year, status, COUNT(order_id) AS order_count
FROM orders GROUP BY year, status ORDER BY year, status
```
Returned [['2024', 'cancelled', 92], ['2024', 'delivered', 1964], ['2024', 'returned', 61]], expected [['2024', 2117], ['2025', 2455], ['2026', 2598]]

**q26 (dev, business_rule)** What percentage of orders were returned, per year?

```sql
SELECT strftime('%Y', order_date) AS year, 
  ROUND(100.0 * SUM(CASE WHEN status = 'returned' THEN 1 ELSE 0 END) / COUNT(*), 1) AS return_pct
FROM sales_lines GROUP BY year ORDER BY year
```
Error: no such column: status

**q28 (dev, business_rule)** What was the value of cancelled orders in 2025, at the price after discount?

```sql
SELECT SUM(quantity * unit_price * (1 - discount)) AS cancelled_order_value_eur
FROM sales_lines WHERE strftime('%Y', order_date) = '2025' AND order_id IN (
  SELECT order_id FROM orders WHERE status = 'cancelled'
)
```
Returned [[None]], expected [[301242.02]]

**q30 (dev, join)** How many customers does each account manager have?

```sql
SELECT account_manager_id, account_manager, COUNT(DISTINCT customer_id) AS customer_count
FROM sales_lines GROUP BY account_manager_id, account_manager ORDER BY customer_count DESC
```
Returned [[10, 'Mateo Schmidt', 49], [7, 'Lena Visser', 33], [6, 'Henrik Dvorak', 31]], expected [['Chloe Hansen', 9], ['Emma Bianchi', 16], ['Emma Lopez', 15]]

**q35 (dev, tickets)** Average hours to resolve a ticket, by priority

```sql
SELECT priority, ROUND(AVG(hours_to_resolve), 2) AS avg_hours_to_resolve
FROM (
  SELECT (julianday(resolved_at) - julianday(opened_at)) * 24 AS hours_to_resolve
  FROM support_tickets WHERE resolved_at IS NOT NULL
)
GROUP BY priority ORDER BY avg_hours_to_resolve DESC
```
Error: no such column: priority

**q36 (dev, tickets)** What percentage of resolved tickets were resolved within 24 hours?

```sql
SELECT ROUND(100.0 * SUM(CASE WHEN resolved_at IS NOT NULL AND (julianday(resolved_at) - julianday(opened_at)) * 24 <= 24 THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_resolved_within_24_hours
FROM support_tickets
```
Returned [[50.6]], expected [[50.76]]

**q40 (dev, multi_step)** How many customers placed an order in 2025 but none in 2026?

```sql
SELECT COUNT(DISTINCT customer_id) AS customers_with_orders_2025_no_2026
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
AND customer_id NOT IN (
  SELECT customer_id
  FROM sales_lines
  WHERE strftime('%Y', order_date) = '2026'
)
```
Returned [[4]], expected [[3]]

**h01 (holdout, aggregate)** How many orders were returned in 2026?

```sql
SELECT COUNT(*) AS returned_orders
FROM sales_lines WHERE strftime('%Y', order_date) = '2026' AND order_id IN (SELECT order_id FROM orders WHERE status = 'returned')
```
Returned [[0]], expected [[78]]

**h10 (holdout, business_rule)** Of the 2025 orders that were shipped, what percentage shipped within 2 days?

```sql
SELECT ROUND(100.0 * SUM(CASE WHEN shipped_date IS NOT NULL AND julianday(shipped_date) - julianday(order_date) <= 2 THEN 1 ELSE 0 END) / COUNT(order_id), 1) AS pct_within_2_days
FROM orders WHERE strftime('%Y', order_date) = '2025' AND status = 'shipped'
```
Returned [[None]], expected [[41.47]]

**h11 (holdout, join)** How many orders came from each customer segment in 2026, counting every status?

```sql
SELECT segment, COUNT(DISTINCT order_id) AS order_count
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
GROUP BY segment
```
Returned [['Online', 420], ['Retail', 756], ['Wholesale', 1229]], expected [['Online', 454], ['Retail', 804], ['Wholesale', 1340]]

**h18 (holdout, aggregate)** How many distinct customers placed at least one order in 2026, counting every status?

```sql
SELECT COUNT(DISTINCT customer_id) AS distinct_customers
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
```
Returned [[247]], expected [[249]]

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
GROUP BY product_name ORDER BY gross_margin_pct DESC LIMIT 1
```
Returned [['Dynamic Rope 60m', 55.1]], expected [['Arctic -20 Down Bag']]

**h31 (holdout, time_series)** Monthly gross margin in 2025

```sql
SELECT strftime('%Y-%m', order_date) AS month, ROUND(100.0 * SUM(gross_margin) / SUM(revenue), 1) AS gross_margin_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2025'
GROUP BY month ORDER BY month
```
Returned [['2025-01', 39.5], ['2025-02', 41.1], ['2025-03', 41.8]], expected [['2025-01', 341487.54], ['2025-02', 180224.73], ['2025-03', 284937.52]]

**h36 (holdout, business_rule)** What was the value of returned orders in 2025, at the price after discount?

```sql
SELECT SUM(revenue) AS returned_orders_value_eur
FROM sales_lines WHERE strftime('%Y', order_date) = '2025' AND order_id IN (SELECT order_id FROM orders WHERE status = 'returned')
```
Returned [[None]], expected [[207427.55]]

**h42 (holdout, join)** How many orders did customers in Germany place in 2025, counting every status?

```sql
SELECT COUNT(order_id) AS total_orders
FROM sales_lines
JOIN customers ON sales_lines.customer_id = customers.customer_id
WHERE customers.country = 'Germany' AND strftime('%Y', sales_lines.order_date) = '2025'
```
Returned [[857]], expected [[407]]

**h45 (holdout, join)** How many customers are served by each Regional Sales Manager's team of account managers?

```sql
SELECT e.full_name AS regional_sales_manager, COUNT(c.customer_id) AS customer_count
FROM employees e
JOIN employees a ON e.employee_id = a.manager_id
JOIN sales_lines s ON a.account_manager_id = s.account_manager_id
JOIN customers c ON s.customer_id = c.customer_id
WHERE e.title = 'Regional Sales Manager'
GROUP BY e.full_name
ORDER BY customer_count DESC
```
Error: no such column: a.account_manager_id

**h51 (holdout, multi_step)** How many customers placed an order in each of the years 2024, 2025 and 2026, counting every status?

```sql
SELECT strftime('%Y', order_date) AS year, COUNT(DISTINCT customer_id) AS customer_count
FROM sales_lines
WHERE order_date BETWEEN '2024-01-01' AND '2026-11-30'
GROUP BY year
```
Returned [['2024', 140], ['2025', 196], ['2026', 247]], expected [[138]]

**h54 (holdout, multi_step)** What was the average 2025 revenue per customer, counting only customers who bought something in 2025?

```sql
SELECT AVG(revenue) AS avg_revenue_per_customer
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
```
Returned [[1924.38]], expected [[49680.46]]

**h55 (holdout, multi_step)** In which month of 2026 was the share of web orders highest, counting every status?

```sql
SELECT strftime('%Y-%m', order_date) AS month, 
       ROUND(100.0 * COUNT(CASE WHEN channel = 'web' THEN 1 ELSE NULL END) / COUNT(order_id), 1) AS web_order_share
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
GROUP BY month ORDER BY web_order_share DESC LIMIT 1
```
Returned [['2026-06', 27.6]], expected [['2026-03']]

