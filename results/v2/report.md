# Evaluation: Llama 3.2 3B Instruct (Q4_K_M), prompt v2, on Apple M3 Pro, llama.cpp in Docker, 8 CPU threads

60 questions, run 2026-12-13. Temperature 0.

holdout: questions written after the v1 error analysis (h01-h55), not used to write the v1 or v2 prompt.

| Split | n | First attempt | Final | Strict |
|---|---|---|---|---|
| dev | 45 | 68.9 % | 71.1 % | 51.1 % |
| holdout | 15 | 60.0 % | 60.0 % | 46.7 % |

All questions:

| Metric | Value |
|---|---|
| Execution accuracy, first attempt | 66.7 % |
| Execution accuracy, after self-correction | 68.3 % |
| Execution accuracy, strict (no extra columns) | 50.0 % |
| Questions with a query that runs | 93.3 % |
| Fixed by feeding back the database error | 1 |
| Answers with a number not found in the result | 2 of 56 |
| One-row answers that state the value | 21/26 |
| Same, results that are not all NULL | 21/23 |
| SQL time per question, median / p90 | 2.9 s / 7.7 s |
| Question to answer, median | 4.9 s |

## By category (dev split)

| Category | n | First attempt | Final |
|---|---|---|---|
| aggregate | 8 | 75.0 % | 75.0 % |
| group_by | 6 | 100.0 % | 100.0 % |
| ranking | 6 | 83.3 % | 83.3 % |
| time_series | 4 | 75.0 % | 75.0 % |
| business_rule | 5 | 60.0 % | 60.0 % |
| join | 5 | 20.0 % | 40.0 % |
| tickets | 4 | 50.0 % | 50.0 % |
| multi_step | 4 | 50.0 % | 50.0 % |
| follow_up | 3 | 100.0 % | 100.0 % |

## Failures

**q04 (dev, aggregate)** What was the average order value in 2025, i.e. revenue per order?

```sql
SELECT ROUND(AVG(revenue), 2) AS avg_revenue
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
```
Returned [[1924.38]], expected [[4206.21]]

**q06 (dev, aggregate)** What was the average number of days to ship an order in 2026?

```sql
SELECT ROUND(AVG(shipped_date - order_date), 2) AS avg_days_to_ship
FROM orders WHERE strftime('%Y', order_date) = '2026'
```
Returned [[0.0]], expected [[2.96]]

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
  ROUND(100.0 * SUM(revenue) / 3, 2) AS revenue_per_quarter_eur,
  ROUND(100.0 * SUM(revenue) / 12, 2) AS revenue_per_month_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
  AND strftime('%Y-%m', order_date) BETWEEN '2024-10-01' AND '2025-03-31'
GROUP BY ROUND((CAST(strftime('%m', order_date) AS INTEGER) + 2) / 3)
```
Returned [[198422658.0, 66140886.0, 16535221.5]], expected [[1984226.58], [2622062.01], [1904613.33]]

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
FROM order_items
WHERE order_id IN (
  SELECT order_id
  FROM orders
  WHERE order_date BETWEEN '2025-11-24' AND '2025-11-30'
)
```
Returned [[14.97]], expected [[15.01]]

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
SELECT DISTINCT em.account_manager
FROM employees em
JOIN customers c ON em.account_manager_id = c.account_manager_id
WHERE em.region = 'Nordics' AND em.title = 'Regional Sales Manager'
```
Error: no such column: em.account_manager

**q32 (dev, join)** How many customers have never placed an order?

```sql
SELECT COUNT(customer_id) AS num_customers
FROM customers
WHERE customer_id NOT IN (SELECT customer_id FROM sales_lines)
```
Returned [[9]], expected [[8]]

**q35 (dev, tickets)** Average hours to resolve a ticket, by priority

```sql
SELECT priority, ROUND(AVG(resolved_at - opened_at), 2) AS avg_hours_to_resolve
FROM support_tickets
WHERE resolved_at IS NOT NULL
GROUP BY priority ORDER BY avg_hours_to_resolve DESC
```
Returned [['medium', 0.01], ['low', 0.01], ['urgent', 0.0]], expected [['high', 18.7], ['low', 74.4], ['medium', 39.3]]

**q36 (dev, tickets)** What percentage of resolved tickets were resolved within 24 hours?

```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN resolved_at IS NOT NULL AND resolved_at - opened_at <= 24 THEN ticket_id END) / COUNT(ticket_id), 1) AS pct_resolved_within_24hrs
FROM support_tickets
```
Returned [[99.6]], expected [[50.76]]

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
SELECT COUNT(order_id) AS returned_orders
FROM sales_lines
WHERE strftime('%Y', order_date) = '2026' AND status IN ('returned', 'cancelled')
```
Error: no such column: status

**h08 (holdout, time_series)** Monthly revenue of the Winter Sports category in 2025

```sql
SELECT ROUND(SUM(revenue), 2) AS revenue_eur
FROM sales_lines
WHERE strftime('%Y', order_date) = '2025'
  AND strftime('%Y-%m', order_date) = '2025-01'
  OR strftime('%Y-%m', order_date) = '2025-02'
  OR strftime('%Y-%m', order_date) = '2025-03'
  OR strftime('%Y-%m', order_date) = '2025-04'
  OR strftime('%Y-%m', order_date) = '2025-05'
  OR strftime('%Y-%m', order_date) = '2025-06'
  OR strftime('%Y-%m', order_date) = '2025-07'
  OR strftime('%Y-%m', order_date) = '2025-08'
  OR strftime('%Y-%m', order_date) = '2025-09'
  OR strftime('%Y-%m', order_date) = '2025-10'
  OR strftime('%Y-%m', order_date) = '2025-11'
  OR strftime('%Y-%m', order_date) = '2025-12'
```
Returned [[9737370.3]], expected [['2025-01', 351635.35], ['2025-02', 107441.31], ['2025-03', 156978.05]]

**h10 (holdout, business_rule)** Of the 2025 orders that were shipped, what percentage shipped within 2 days?

```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN strftime('%J', shipped_date) - strftime('%J', order_date) <= 2 THEN 1 END) / COUNT(*), 1) AS shipped_within_2_days_pct
FROM orders WHERE strftime('%Y', order_date) = '2025' AND status = 'shipped'
```
Returned [[None]], expected [[41.47]]

**h12 (holdout, join)** Which account managers have more than 30 customers?

```sql
SELECT e.full_name, COUNT(DISTINCT c.customer_id) AS num_customers
FROM employees e
JOIN customers c ON e.account_manager_id = c.account_manager_id
GROUP BY e.full_name
HAVING COUNT(DISTINCT c.customer_id) > 30
```
Error: no such column: e.account_manager_id

**h14 (holdout, tickets)** Average hours to resolve Billing tickets

```sql
SELECT category, ROUND(AVG(resolved_at - opened_at) * 24, 2) AS avg_hours
FROM support_tickets WHERE category = 'Billing'
GROUP BY category
```
Returned [['Billing', 0.0]], expected [[38.0]]

**h15 (holdout, multi_step)** Which product categories grew revenue by more than 40% from 2024 to 2025?

```sql
SELECT category, ROUND(100.0 * (SUM(revenue) - SUM(revenue_2024) OVER (ORDER BY strftime('%Y', order_date))), 1) AS growth_pct
FROM (
  SELECT strftime('%Y', order_date) AS year, category, SUM(revenue) AS revenue_2025
  FROM sales_lines
  WHERE strftime('%Y', order_date) = '2025'
  GROUP BY year, category
) AS subquery
LEFT JOIN (
  SELECT strftime('%Y', order_date) AS year, category, SUM(revenue) AS revenue_2024
  FROM sales_lines
  WHERE strftime('%Y', order_date) = '2024'
  GROUP BY year, category
) AS subquery_2024 ON subquery.year = subquery_2024.year
WHERE subquery_2024.revenue_2024 IS NOT NULL
GROUP BY category
HAVING ROUND(100.0 * (SUM(revenue) - SUM(revenue_2024)) / SUM(revenue_2024), 1) > 40
ORDER BY growth_pct DESC
```
Error: ambiguous column name: category

