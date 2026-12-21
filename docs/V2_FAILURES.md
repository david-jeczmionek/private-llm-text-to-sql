# Where prompt v2 still fails

Llama 3.2 3B with prompt v2 fails 19 of the first 60 questions (45 dev and held-out batch 1).
One row per question is in [`results/v2/failures.csv`](../results/v2/failures.csv).

The v3 views (`order_overview`, `ticket_overview`) were designed against these failures, six of
which are batch-1 questions (h01, h08, h10, h12, h14, h15). Batch 1 is therefore held out for v1
and v2 but not for v3; for v3 only batch 2 (h16 to h55) is
([BENCHMARK.md](BENCHMARK.md#held-out-questions)).

| Failure | n | Example |
|---|---|---|
| Uses the `sales_lines` view where the raw tables are needed (order status, customers without sales) | 5 | counts customers with no order via `sales_lines`, so a customer whose only order was cancelled counts as never having ordered |
| Uses the raw tables where `sales_lines` is needed | 1 | averages the discount over all `order_items` lines, cancelled and returned ones included: 14.97% against 15.01% |
| Date arithmetic without `julianday` | 4 | `AVG(resolved_at - opened_at)`: SQLite subtracts the leading year digits, so the average is about 0 hours |
| Joins on the raw tables (self-join, wrong key) | 2 | joins on `e.account_manager_id`, a column that does not exist, and fails all three attempts |
| Wrong grain or formula | 2 | average order value as `AVG(revenue)` over order lines |
| Multi-step growth with window functions | 2 | `LAG()` over months when asked for a year-over-year figure |
| Adds or drops a filter | 3 | adds "this year" because a prompt example does; `status = 'shipped'` for shipped 2025 orders, which by now are all delivered (or returned) |
