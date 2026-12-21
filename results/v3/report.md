# Evaluation: Llama 3.2 3B Instruct (Q4_K_M), prompt v3, on Apple M3 Pro, llama.cpp in Docker, 8 CPU threads

100 questions, run 2026-12-16. Temperature 0.

holdout: batch 2 (h16-h55), the only questions not used to design the v3 views. Batch 1 (h01-h15) is held out for v1 and v2 only: the v3 views were designed from the v2 failures on the dev questions and batch 1.

| Split | n | First attempt | Final | Strict |
|---|---|---|---|---|
| dev | 45 | 66.7 % | 75.6 % | 55.6 % |
| batch 1 | 15 | 60.0 % | 60.0 % | 46.7 % |
| holdout | 40 | 45.0 % | 55.0 % | 40.0 % |

All questions:

| Metric | Value |
|---|---|
| Execution accuracy, first attempt | 57.0 % |
| Execution accuracy, after self-correction | 65.0 % |
| Execution accuracy, strict (no extra columns) | 48.0 % |
| Questions with a query that runs | 94.0 % |
| Fixed by feeding back the database error | 8 |
| Answers with a number not found in the result | 7 of 94 |
| One-row answers that state the value | 40/47 |
| Same, results that are not all NULL | 40/44 |
| SQL time per question, median / p90 | 3.6 s / 10.6 s |
| Question to answer, median | 5.9 s |

## By category (dev split)

| Category | n | First attempt | Final |
|---|---|---|---|
| aggregate | 8 | 62.5 % | 87.5 % |
| group_by | 6 | 100.0 % | 100.0 % |
| ranking | 6 | 83.3 % | 83.3 % |
| time_series | 4 | 50.0 % | 50.0 % |
| business_rule | 5 | 80.0 % | 80.0 % |
| join | 5 | 20.0 % | 40.0 % |
| tickets | 4 | 50.0 % | 75.0 % |
| multi_step | 4 | 50.0 % | 50.0 % |
| follow_up | 3 | 100.0 % | 100.0 % |

## Failures

**q04 (dev, aggregate)** What was the average order value in 2025, i.e. revenue per order?

```sql
SELECT ROUND(AVG(revenue), 2) AS avg_revenue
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

**q21 (dev, time_series)** Monthly revenue in 2026

```sql
SELECT 
  ROUND(SUM(revenue), 2) AS monthly_revenue_eur,
  ROUND(100.0 * SUM(revenue) / COUNT(DISTINCT strftime('%Y-%m', order_date)), 1) AS monthly_revenue_pct
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026'
GROUP BY strftime('%Y-%m', order_date) ORDER BY strftime('%Y-%m', order_date)
```
Returned [[939721.84, 93972184.0], [828439.73, 82843973.0], [823639.79, 82363979.0]], expected [['2026-01', 939721.84], ['2026-02', 828439.73], ['2026-03', 823639.79]]

**q22 (dev, time_series)** Revenue by quarter in 2025

```sql
SELECT 
  ROUND(100.0 * (SUM(revenue) - LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y-%m', order_date))), 1) AS revenue_change,
  ROUND(SUM(revenue), 2) AS revenue_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
GROUP BY 
  (strftime('%Y', order_date) + 1) / 3
ORDER BY 
  (strftime('%Y', order_date) + 1) / 3 DESC
LIMIT 4
```
Returned [[None, 9737370.3]], expected [[1984226.58], [2622062.01], [1904613.33]]

**q28 (dev, business_rule)** What was the value of cancelled orders in 2025, at the price after discount?

```sql
SELECT ROUND(SUM(discount * quantity * unit_price), 2) AS cancelled_orders_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025' AND status IN ('cancelled', 'returned')
```
Error: no such column: status

**q30 (dev, join)** How many customers does each account manager have?

```sql
SELECT e.full_name, COUNT(DISTINCT c.customer_id) AS num_customers
FROM employees e
JOIN customers c ON e.account_manager_id = c.account_manager_id
GROUP BY e.full_name
ORDER BY num_customers DESC
```
Error: no such column: e.account_manager_id

**q31 (dev, join)** List the account managers who report to the Regional Sales Manager for the Nordics

```sql
SELECT DISTINCT full_name
FROM employees
WHERE title = 'Regional Sales Manager' AND region = 'Nordics'
```
Returned [['Jan Rossi']], expected [['Nora Huber'], ['Emma Bianchi'], ['Lena Kowalski']]

**q32 (dev, join)** How many customers have never placed an order?

```sql
SELECT COUNT(customer_id) AS num_customers
FROM customers
WHERE customer_id NOT IN (SELECT customer_id FROM sales_lines)
```
Returned [[9]], expected [[8]]

**q36 (dev, tickets)** What percentage of resolved tickets were resolved within 24 hours?

```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN hours_to_resolve <= 24 THEN 1 ELSE NULL END) / COUNT(*), 1) AS pct_resolved_within_24hrs
FROM ticket_overview
```
Returned [[50.6]], expected [[50.76]]

**q39 (dev, multi_step)** Revenue growth in percent from January-November 2025 to January-November 2026

```sql
SELECT ROUND(100.0 * (SUM(revenue) - LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y-%m', order_date)))
  / LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y-%m', order_date)), 1) AS revenue_growth_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2025' AND strftime('%Y-%m', order_date) BETWEEN '2025-01-01' AND '2026-11-30'
```
Returned [[None]], expected [[39.04]]

**q40 (dev, multi_step)** How many customers placed an order in 2025 but none in 2026?

```sql
SELECT COUNT(DISTINCT customer_id) AS num_customers
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
AND order_id NOT IN (SELECT order_id FROM sales_lines WHERE strftime('%Y', order_date) = '2026')
```
Returned [[196]], expected [[3]]

**h02 (batch 1, aggregate)** What was total gross margin in 2026?

```sql
SELECT ROUND(100.0 * SUM(gross_margin), 1) AS gross_margin_pct
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026'
```
Returned [[519203242.0]], expected [[5192032.42]]

**h08 (batch 1, time_series)** Monthly revenue of the Winter Sports category in 2025

```sql
SELECT ROUND(SUM(revenue), 2) AS revenue_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025' AND category = 'Winter Sports'
  AND strftime('%Y-%m', order_date) IN ('2025-01', '2025-02', '2025-03', '2025-04', '2025-05', '2025-06', '2025-07', '2025-08', '2025-09', '2025-10', '2025-11', '2025-12')
```
Returned [[1507726.37]], expected [['2025-01', 351635.35], ['2025-02', 107441.31], ['2025-03', 156978.05]]

**h10 (batch 1, business_rule)** Of the 2025 orders that were shipped, what percentage shipped within 2 days?

```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN shipped_date - order_date <= 2 THEN 1 END) / COUNT(*), 1) AS shipped_within_2_days
FROM orders
WHERE strftime('%Y', order_date) = '2025' AND status = 'shipped'
```
Returned [[None]], expected [[41.47]]

**h12 (batch 1, join)** Which account managers have more than 30 customers?

```sql
SELECT manager_id AS account_manager, COUNT(*) AS num_customers
FROM employees
GROUP BY manager_id
HAVING COUNT(*) > 30
```
Returned [], expected [['Henrik Dvorak'], ['Lena Visser'], ['Mateo Schmidt']]

**h14 (batch 1, tickets)** Average hours to resolve Billing tickets

```sql
SELECT category, AVG(CASE WHEN category = 'Billing' THEN (julianday(resolved_at) - julianday(opened_at)) * 24 END) AS avg_hours_to_resolve
FROM support_tickets
GROUP BY category
```
Returned [['Billing', 38.05], ['Delivery delay', None], ['Other', None]], expected [[38.0]]

**h15 (batch 1, multi_step)** Which product categories grew revenue by more than 40% from 2024 to 2025?

```sql
SELECT category, ROUND(100.0 * (SUM(revenue) - SUM(revenue_2024) OVER (ORDER BY strftime('%Y', order_date))), 1) AS growth_pct
FROM (
  SELECT order_id, strftime('%Y', order_date) AS year, revenue, category
  FROM sales_lines
  WHERE strftime('%Y', order_date) IN ('2024', '2025')
) AS subquery
GROUP BY category
HAVING ROUND(100.0 * (SUM(revenue) - SUM(revenue_2024) OVER (ORDER BY strftime('%Y', order_date))), 1) > 40
ORDER BY growth_pct DESC
```
Error: no such column: revenue_2024

**h19 (holdout, aggregate)** What is the average list price of the products that are still sold?

```sql
SELECT ROUND(AVG(list_price), 2) AS avg_list_price
FROM products
WHERE list_price > 0
```
Returned [[220.04]], expected [[218.74]]

**h23 (holdout, group_by)** Number of orders by status in 2025

```sql
SELECT 
  status, 
  ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM orders WHERE strftime('%Y', order_date) = '2025'), 1) AS percent
FROM orders
WHERE strftime('%Y', order_date) = '2025'
GROUP BY status
ORDER BY status
```
Returned [['cancelled', 3.3], ['delivered', 94.3], ['returned', 2.4]], expected [['cancelled', 82], ['delivered', 2315], ['returned', 58]]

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

**h31 (holdout, time_series)** Monthly gross margin in 2025

```sql
SELECT 
  ROUND(100.0 * SUM(gross_margin) / SUM(revenue), 1) AS gross_margin_pct,
  ROUND(SUM(gross_margin) / 12, 2) AS monthly_gross_margin_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
GROUP BY strftime('%Y-%m', order_date) ORDER BY strftime('%Y-%m', order_date)
```
Returned [[39.5, 28457.29], [41.1, 15018.73], [41.8, 23744.79]], expected [['2025-01', 341487.54], ['2025-02', 180224.73], ['2025-03', 284937.52]]

**h35 (holdout, time_series)** Number of marketplace orders per month in 2026, counting every status

```sql
SELECT 
  strftime('%Y-%m', order_date) AS month,
  COUNT(*) AS num_orders
FROM orders
WHERE strftime('%Y', order_date) = '2026'
GROUP BY month
ORDER BY month
```
Returned [['2026-01', 215], ['2026-02', 174], ['2026-03', 185]], expected [['2026-01', 32], ['2026-02', 19], ['2026-03', 25]]

**h36 (holdout, business_rule)** What was the value of returned orders in 2025, at the price after discount?

```sql
SELECT ROUND(SUM(revenue), 2) AS total_returned
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025' AND status IN ('cancelled', 'returned')
```
Error: no such column: status

**h37 (holdout, business_rule)** What percentage of 2026 orders were cancelled?

```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN status = 'cancelled' THEN 1 END) / COUNT(*), 1) AS cancelled_pct
FROM orders
```
Returned [[4.0]], expected [[4.43]]

**h39 (holdout, business_rule)** What was the average number of days to ship an order to a customer in Norway in 2025?

```sql
SELECT ROUND(AVG(CASE WHEN shipped_date IS NOT NULL THEN (julianday(shipped_date) - julianday(order_date)) * 24 ELSE NULL END), 2) AS avg_days_to_ship
FROM orders
WHERE strftime('%Y', order_date) = '2025'
  AND country = 'Norway'
```
Error: no such column: country

**h41 (holdout, join)** Who is the manager of each Account Manager?

```sql
SELECT e.employee_id, e.full_name AS account_manager, e.manager_id
FROM employees e
WHERE e.title = 'Regional Sales Manager'
```
Returned [[2, 'Chloe Garcia', 1], [3, 'Jakub Dubois', 1], [4, 'Jan Rossi', 1]], expected [['Henrik Dvorak', 'Chloe Garcia'], ['Lena Visser', 'Chloe Garcia'], ['Nora Rossi', 'Chloe Garcia']]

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
SELECT ROUND(100.0 * COUNT(*) / COUNT(csat_score) * CASE WHEN csat_score IS NULL THEN 1 ELSE 0 END, 1) AS no_csat_pct
FROM support_tickets
```
Returned [[0.0]], expected [[33.71]]

**h51 (holdout, multi_step)** How many customers placed an order in each of the years 2024, 2025 and 2026, counting every status?

```sql
SELECT strftime('%Y', order_date) AS year, COUNT(*) AS num_customers
FROM orders
GROUP BY year
```
Returned [['2024', 2117], ['2025', 2455], ['2026', 2598]], expected [[138]]

**h52 (holdout, multi_step)** Which product categories had lower revenue in 2026 than in 2025?

```sql
SELECT category, ROUND(100.0 * (SUM(revenue) - LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y', order_date)))
  / LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y', order_date)), 1) AS revenue_decrease_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2025'
GROUP BY category
ORDER BY revenue_decrease_pct DESC
```
Returned [['Electronics', 482.9], ['Winter Sports', 42.2], ['Footwear', 0.1]], expected [['Footwear']]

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
AND order_id IN (SELECT order_id FROM orders WHERE status = 'shipped' AND strftime('%Y', order_date) = '2025')
AND revenue > 0
```
Returned [[None]], expected [[49680.46]]

**h55 (holdout, multi_step)** In which month of 2026 was the share of web orders highest, counting every status?

```sql
WITH sales_lines_month AS (
  SELECT strftime('%Y-%m', order_date) AS month, channel, COUNT(*) AS num_orders
  FROM sales_lines
  GROUP BY strftime('%Y-%m', order_date), channel
)
SELECT month, ROUND(num_orders / SUM(num_orders) OVER (PARTITION BY month), 1) AS share
FROM sales_lines_month
WHERE channel = 'web'
ORDER BY share DESC
LIMIT 1
```
Returned [['2024-01', 1.0]], expected [['2026-03']]

