# Evaluation: Llama 3.2 3B Instruct (Q4_K_M), prompt v1, on Apple M3 Pro, llama.cpp in Docker, 8 CPU threads

60 questions, run 2026-12-13. Temperature 0.

holdout: questions written after the v1 error analysis (h01-h55), not used to write the v1 or v2 prompt.

| Split | n | First attempt | Final | Strict |
|---|---|---|---|---|
| dev | 45 | 62.2 % | 64.4 % | 44.4 % |
| holdout | 15 | 53.3 % | 60.0 % | 46.7 % |

All questions:

| Metric | Value |
|---|---|
| Execution accuracy, first attempt | 60.0 % |
| Execution accuracy, after self-correction | 63.3 % |
| Execution accuracy, strict (no extra columns) | 45.0 % |
| Questions with a query that runs | 93.3 % |
| Fixed by feeding back the database error | 2 |
| Answers with a number not found in the result | 0 of 56 |
| One-row answers that state the value | 16/25 |
| Same, results that are not all NULL | 16/20 |
| SQL time per question, median / p90 | 2.7 s / 7.0 s |
| Question to answer, median | 4.9 s |

## By category (dev split)

| Category | n | First attempt | Final |
|---|---|---|---|
| aggregate | 8 | 75.0 % | 75.0 % |
| group_by | 6 | 83.3 % | 83.3 % |
| ranking | 6 | 83.3 % | 83.3 % |
| time_series | 4 | 50.0 % | 50.0 % |
| business_rule | 5 | 40.0 % | 40.0 % |
| join | 5 | 20.0 % | 40.0 % |
| tickets | 4 | 50.0 % | 50.0 % |
| multi_step | 4 | 50.0 % | 50.0 % |
| follow_up | 3 | 100.0 % | 100.0 % |

## Failures

**q04 (dev, aggregate)** What was the average order value in 2025, i.e. revenue per order?

```sql
SELECT ROUND(AVG(revenue), 2) AS avg_revenue
FROM sales_lines WHERE strftime('%Y', order_date) = '2025'
```
Returned [[1924.38]], expected [[4206.21]]

**q06 (dev, aggregate)** What was the average number of days to ship an order in 2026?

```sql
SELECT ROUND(AVG(ROUND((julianday(date('now', 'day', 'mon', 'd', 'y')) - julianday(order_date)) / 86400, 0)), 2) AS avg_days_to_ship
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
```
Returned [[None]], expected [[2.96]]

**q10 (dev, group_by)** Number of orders by sales channel in 2025, counting every status

```sql
SELECT channel, COUNT(*) AS num_orders
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
GROUP BY channel
```
Returned [['marketplace', 778], ['sales_rep', 2818], ['web', 1464]], expected [['marketplace', 372], ['sales_rep', 1364], ['web', 719]]

**q18 (dev, ranking)** Which 3 product categories have the lowest gross margin %?

```sql
SELECT category, ROUND(100.0 * SUM(gross_margin) / SUM(revenue), 1) AS gross_margin_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2026'
GROUP BY category ORDER BY gross_margin_pct ASC LIMIT 3
```
Returned [['Winter Sports', 40.8], ['Tents', 42.8], ['Sleeping Bags', 43.4]], expected [['Winter Sports'], ['Footwear'], ['Sleeping Bags']]

**q22 (dev, time_series)** Revenue by quarter in 2025

```sql
SELECT 
  ROUND(100.0 * SUM(revenue), 2) AS revenue_eur,
  ROUND(100.0 * SUM(revenue) / 3.15, 2) AS revenue_eur_qtr,
  ROUND(100.0 * SUM(revenue) / 12.25, 2) AS revenue_eur_sem
FROM sales_lines WHERE strftime('%Y', order_date) = '2025'
GROUP BY ROUND(100.0 * SUM(revenue) / 3.15)
ORDER BY ROUND(100.0 * SUM(revenue) / 3.15) DESC
LIMIT 4
```
Error: aggregate functions are not allowed in the GROUP BY clause

**q23 (dev, time_series)** Number of orders per year, counting every status

```sql
SELECT strftime('%Y', order_date) AS year, COUNT(*) AS num_orders
FROM sales_lines
GROUP BY year
ORDER BY year
```
Returned [['2024', 4349], ['2025', 5060], ['2026', 5282]], expected [['2024', 2117], ['2025', 2455], ['2026', 2598]]

**q26 (dev, business_rule)** What percentage of orders were returned, per year?

```sql
SELECT strftime('%Y', order_date) AS year, ROUND(100.0 * COUNT(CASE WHEN status = 'returned' THEN 1 END) / COUNT(*), 1) AS return_pct
FROM sales_lines
WHERE strftime('%Y', order_date) BETWEEN '2024-01-01' AND '2026-11-30'
GROUP BY year
```
Error: no such column: status

**q28 (dev, business_rule)** What was the value of cancelled orders in 2025, at the price after discount?

```sql
SELECT ROUND(SUM(discount * quantity * unit_price), 2) AS cancelled_revenue_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025' AND revenue < 0
```
Returned [[None]], expected [[301242.02]]

**q29 (dev, business_rule)** What was the average discount in percent on sold order lines between 24 and 30 November 2025?

```sql
SELECT ROUND(100.0 * AVG(discount), 2) AS avg_discount_pct
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
  AND strftime('%Y-%m', order_date) BETWEEN '2025-11-24' AND '2025-11-30'
  AND order_date NOT IN (SELECT order_date FROM orders WHERE status IN ('cancelled', 'returned'))
```
Returned [[None]], expected [[15.01]]

**q30 (dev, join)** How many customers does each account manager have?

```sql
SELECT account_manager, COUNT(DISTINCT customer_id) AS num_customers
FROM sales_lines
GROUP BY account_manager
ORDER BY num_customers DESC
```
Returned [['Mateo Schmidt', 49], ['Lena Visser', 33], ['Henrik Dvorak', 31]], expected [['Chloe Hansen', 9], ['Emma Bianchi', 16], ['Emma Lopez', 15]]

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

**q35 (dev, tickets)** Average hours to resolve a ticket, by priority

```sql
SELECT priority, ROUND(AVG(resolved_at - opened_at), 1) AS avg_hours_to_resolve
FROM support_tickets
WHERE resolved_at IS NOT NULL
GROUP BY priority
ORDER BY avg_hours_to_resolve DESC
```
Returned [['urgent', 0.0], ['medium', 0.0], ['low', 0.0]], expected [['high', 18.7], ['low', 74.4], ['medium', 39.3]]

**q36 (dev, tickets)** What percentage of resolved tickets were resolved within 24 hours?

```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN resolved_at IS NOT NULL THEN 1 ELSE NULL END) / COUNT(*), 2) AS pct_resolved_within_24hrs
FROM support_tickets
```
Returned [[99.62]], expected [[50.76]]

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
AND customer_id NOT IN (SELECT customer_id FROM sales_lines WHERE strftime('%Y', order_date) = '2026')
```
Returned [[4]], expected [[3]]

**h01 (holdout, aggregate)** How many orders were returned in 2026?

```sql
SELECT COUNT(order_id) AS num_returns
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026' AND status IN ('cancelled', 'returned')
```
Error: no such column: status

**h03 (holdout, group_by)** How many orders did each channel get in 2026, including cancelled ones?

```sql
SELECT channel, COUNT(*) AS num_orders
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026'
GROUP BY channel
```
Returned [['marketplace', 625], ['sales_rep', 3365], ['web', 1292]], expected [['marketplace', 314], ['sales_rep', 1633], ['web', 651]]

**h10 (holdout, business_rule)** Of the 2025 orders that were shipped, what percentage shipped within 2 days?

```sql
SELECT ROUND(100.0 * COUNT(*) / SUM(CASE WHEN strftime('%d', shipped_date) - strftime('%d', order_date) <= 2 THEN 1 ELSE 0 END),
  2) AS shipped_within_2_days_pct
FROM orders WHERE strftime('%Y', order_date) = '2025' AND status = 'shipped'
```
Returned [[None]], expected [[41.47]]

**h12 (holdout, join)** Which account managers have more than 30 customers?

```sql
SELECT manager_id, COUNT(*) AS num_customers
FROM employees
GROUP BY manager_id
HAVING COUNT(*) > 30
```
Returned [], expected [['Henrik Dvorak'], ['Lena Visser'], ['Mateo Schmidt']]

**h14 (holdout, tickets)** Average hours to resolve Billing tickets

```sql
SELECT category, ROUND(AVG(resolved_at - opened_at), 2) AS avg_hours_to_resolve
FROM support_tickets WHERE category = 'Billing'
GROUP BY category
```
Returned [['Billing', 0.0]], expected [[38.0]]

**h15 (holdout, multi_step)** Which product categories grew revenue by more than 40% from 2024 to 2025?

```sql
SELECT category, ROUND(100.0 * (SUM(revenue) - LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y', order_date), strftime('%Y-%m', order_date)))
  / LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y', order_date), strftime('%Y-%m', order_date)), 1) AS growth_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '2025'
GROUP BY category
HAVING ROUND(100.0 * (SUM(revenue) - LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y', order_date), strftime('%Y-%m', order_date)))
  / LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y', order_date), strftime('%Y-%m', order_date)), 1) > 40
ORDER BY growth_pct DESC
```
Error: misuse of window function LAG()

