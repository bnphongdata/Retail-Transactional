# Tableau Calculated Fields — Retail Transactional Warehouse

**Author:** Bùi Nhất Phong (`bnphongdata`)  
**Connection Grain:** `fact_transactions` joined (`N:1`) to `dim_date`, `dim_customer`, `dim_product`, `dim_geography`, `dim_channel_ops`.

---

## 1. Core Commercial KPIs

```text
// Gross Order Value (GOV)
SUM([total_amount])

// Fulfilled Revenue (Delivered + Shipped)
SUM(IF [is_fulfilled] THEN [total_amount] ELSE 0 END)

// Pending Backlog Value
SUM(IF [is_pending_backlog] THEN [total_amount] ELSE 0 END)

// Pending Backlog Share %
[Pending Backlog Value] / NULLIF([Gross Order Value (GOV)], 0)

// Active Identified Customers (Excl. sk = -1 Guest)
COUNTD(IF [customer_sk] <> -1 THEN [customer_sk] END)

// Median Order Value (Preferred over Mean for right-skewed baskets)
MEDIAN([total_amount])
```

## 2. Experience & Quality KPIs

```text
// Bad Feedback Rate % (Wilson CI ready)
SUM(IF [is_bad_feedback] THEN 1 ELSE 0 END)
/ NULLIF(SUM(IF [feedback] <> "Unknown" THEN 1 ELSE 0 END), 0)
```

## 3. Trading-Day Normalized Time Intelligence

```text
// Daily GOV Run Rate (Normalizes 28/29/30/31-day calendar months)
[Gross Order Value (GOV)] / COUNTD([full_date])
```

## 4. Cohort Retention (LOD)

```text
// Customer First Purchase Month
{ FIXED [customer_sk] : MIN(DATETRUNC('month', [tx_date])) }

// Cohort Month Index
DATEDIFF('month', [Customer First Purchase Month], DATETRUNC('month', [tx_date]))

// Cohort Retention %
COUNTD([customer_sk]) / ATTR({ FIXED [Customer First Purchase Month] : COUNTD([customer_sk]) })
```

## 5. ABC Pareto Cumulative Share %

```text
// Compute Using: product_name (Sorted Descending by SUM(total_amount))
RUNNING_SUM(SUM([total_amount])) / TOTAL(SUM([total_amount]))
```
