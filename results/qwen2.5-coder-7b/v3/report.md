# Evaluation: Qwen2.5-Coder 7B Instruct (Q4_K_M), prompt v3, on Apple M3 Pro, llama.cpp in Docker, 8 CPU threads

100 questions, run 2026-12-16. Temperature 0.

holdout: batch 2 (h16-h55), the only questions not used to design the v3 views. Batch 1 (h01-h15) is held out for v1 and v2 only: the v3 views were designed from the v2 failures on the dev questions and batch 1.

| Split | n | First attempt | Final | Strict |
|---|---|---|---|---|
| dev | 45 | 86.7 % | 88.9 % | 62.2 % |
| batch 1 | 15 | 86.7 % | 93.3 % | 66.7 % |
| holdout | 40 | 77.5 % | 80.0 % | 60.0 % |

All questions:

| Metric | Value |
|---|---|
| Execution accuracy, first attempt | 83.0 % |
| Execution accuracy, after self-correction | 86.0 % |
| Execution accuracy, strict (no extra columns) | 62.0 % |
| Questions with a query that runs | 99.0 % |
| Fixed by feeding back the database error | 3 |
| Answers with a number not found in the result | 3 of 99 |
| One-row answers that state the value | 47/49 |
| Same, results that are not all NULL | 47/48 |
| SQL time per question, median / p90 | 7.5 s / 15.0 s |
| Question to answer, median | 14.8 s |

## By category (dev split)

| Category | n | First attempt | Final |
|---|---|---|---|
| aggregate | 8 | 75.0 % | 87.5 % |
| group_by | 6 | 100.0 % | 100.0 % |
| ranking | 6 | 100.0 % | 100.0 % |
| time_series | 4 | 75.0 % | 75.0 % |
| business_rule | 5 | 80.0 % | 80.0 % |
| join | 5 | 80.0 % | 80.0 % |
| tickets | 4 | 75.0 % | 75.0 % |
| multi_step | 4 | 100.0 % | 100.0 % |
| follow_up | 3 | 100.0 % | 100.0 % |

## Failures

**q04 (dev, aggregate)** What was the average order value in 2025, i.e. revenue per order?

```sql
SELECT AVG(revenue) AS avg_order_value_eur
FROM sales_lines WHERE strftime('%Y', order_date) = '2025'
```
Returned [[1924.38]], expected [[4206.21]]

**q23 (dev, time_series)** Number of orders per year, counting every status

```sql
SELECT strftime('%Y', order_date) AS year, status, COUNT(order_id) AS order_count
FROM orders GROUP BY year, status ORDER BY year, status
```
Returned [['2024', 'cancelled', 92], ['2024', 'delivered', 1964], ['2024', 'returned', 61]], expected [['2024', 2117], ['2025', 2455], ['2026', 2598]]

**q28 (dev, business_rule)** What was the value of cancelled orders in 2025, at the price after discount?

```sql
SELECT SUM(revenue) AS cancelled_order_value_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025' AND order_id IN (
  SELECT order_id
  FROM orders
  WHERE status IN ('cancelled', 'returned')
)
```
Returned [[None]], expected [[301242.02]]

**q30 (dev, join)** How many customers does each account manager have?

```sql
SELECT account_manager_id, account_manager, COUNT(DISTINCT customer_id) AS customer_count
FROM sales_lines
GROUP BY account_manager_id, account_manager
ORDER BY customer_count DESC
```
Returned [[10, 'Mateo Schmidt', 49], [7, 'Lena Visser', 33], [6, 'Henrik Dvorak', 31]], expected [['Chloe Hansen', 9], ['Emma Bianchi', 16], ['Emma Lopez', 15]]

**q36 (dev, tickets)** What percentage of resolved tickets were resolved within 24 hours?

```sql
SELECT ROUND(100.0 * SUM(CASE WHEN hours_to_resolve <= 1 THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_resolved_within_24_hours
FROM ticket_overview WHERE is_resolved = 1
```
Returned [[2.5]], expected [[50.76]]

**h11 (batch 1, join)** How many orders came from each customer segment in 2026, counting every status?

```sql
SELECT segment, COUNT(order_id) AS total_orders
FROM orders WHERE strftime('%Y', order_date) = '2026'
GROUP BY segment
```
Error: no such column: segment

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
SELECT SUM(order_value) AS returned_order_value_eur
FROM order_overview WHERE strftime('%Y', order_date) = '2025' AND status = 'returned'
```
Returned [[207427.54]], expected [[207427.55]]

**h45 (holdout, join)** How many customers are served by each Regional Sales Manager's team of account managers?

```sql
SELECT e.full_name AS manager, COUNT(c.customer_id) AS customer_count
FROM employees e
JOIN customers c ON e.employee_id = c.account_manager_id
WHERE e.title = 'Account Manager'
GROUP BY e.full_name
ORDER BY customer_count DESC
```
Returned [['Mateo Schmidt', 52], ['Lena Visser', 35], ['Henrik Dvorak', 33]], expected [['Chloe Garcia', 93], ['Jakub Dubois', 92], ['Jan Rossi', 31]]

**h51 (holdout, multi_step)** How many customers placed an order in each of the years 2024, 2025 and 2026, counting every status?

```sql
SELECT strftime('%Y', order_date) AS year, COUNT(DISTINCT customer_id) AS customer_count
FROM orders
GROUP BY year
ORDER BY year
```
Returned [['2024', 140], ['2025', 197], ['2026', 249]], expected [[138]]

**h54 (holdout, multi_step)** What was the average 2025 revenue per customer, counting only customers who bought something in 2025?

```sql
SELECT AVG(revenue) AS avg_revenue_per_customer
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
```
Returned [[1924.38]], expected [[49680.46]]

**h55 (holdout, multi_step)** In which month of 2026 was the share of web orders highest, counting every status?

```sql
SELECT strftime('%m', order_date) AS month, 
       100.0 * COUNT(CASE WHEN channel = 'web' THEN 1 ELSE NULL END) / COUNT(*) AS web_order_share
FROM orders WHERE strftime('%Y', order_date) = '2026'
GROUP BY month ORDER BY web_order_share DESC LIMIT 1
```
Returned [['03', 27.57]], expected [['2026-03']]

