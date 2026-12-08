# Retail Transactional KPI Framework & Driver Tree (Single Source of Truth)

**Author:** Bùi Nhất Phong (`bnphongdata`)  
**Reporting Currency:** USD (`$`)  
**Coverage Window:** `2023-03-01` to `2024-02-29` (12 complete calendar months, 366 days)

---

## 1. Executive Decision & Strategic Questions

Management needs to transition from raw POS/e-commerce transaction logs to a governed analytical warehouse capable of answering:
1. **Top-Line Growth & Fulfillment Risk:** How much Gross Order Value (GOV) is realized (`Delivered`/`Shipped`) versus trapped in `Processing`/`Pending` backlog, and is apparent Feb-2024 softness a calendar artifact or real decay?
2. **Customer Retention & Lifetime Value:** What is the true cadence-aware `P(Alive)` and 90-day/365-day expected CLV across `86,766` active customer accounts without false-churning infrequent buyers?
3. **Experience & Margin Leakage Drivers:** Why do `Regular` segment orders, `Debit Card` payments, `Pending` orders, and `USA` transactions exhibit disproportionately elevated `Bad` feedback rates, and is this driven by operational rate decay or category/brand mix-shift?

---

## 2. Commercial Driver Tree

$$\text{Realized Revenue} = \text{Active Buyers} \times \text{Orders per Buyer} \times \text{Avg Basket Value} \times (1 - \text{Unfulfilled Backlog Rate})$$

$$\text{Gross Order Value (GOV)} = \sum_{i} \text{Total\_Purchases}_i \times \text{Unit\_Amount}_i$$

---

## 3. Single Source of Truth (SSOT) Metric Definitions

| Metric Name | Grain | Exact Formula | Exclusions / Guardrails | Owner |
|---|---|---|---|---|
| **Gross Order Value (GOV)** | Transaction line | `SUM(total_amount)` | Excludes 8 exact row duplicates & 1 unrecoverable math-null row | Finance / FP&A |
| **Realized (Fulfilled) Revenue** | Transaction line | `SUM(total_amount)` where `order_status IN ('Delivered', 'Shipped')` | Excludes `Pending` & `Processing` backlog | Finance / Ops |
| **Pending Backlog Value** | Transaction line | `SUM(total_amount)` where `order_status = 'Pending'` | Tracks working-capital / fulfillment bottleneck | Supply Chain Ops |
| **Valid Transactions** | Transaction line | `COUNT(tx_row_sk)` | Keyed by surrogate `tx_row_sk` (not `Transaction_ID` due to 7,091 source ID collisions) | Data Engineering |
| **Active Customers** | Customer | `COUNT(DISTINCT customer_id)` where `customer_sk <> -1` | Excludes `308` Guest / NULL `Customer_ID` rows (`sk = -1`) | CRM / Growth |
| **Average Order Value (AOV)** | Transaction line | `SUM(total_amount) / COUNT(tx_row_sk)` | Paired with **Median & IQR** due to right-skew (`Skew > 0.8`) | Commercial BI |
| **Daily Run Rate (Trading-Day Norm.)** | Month | `Monthly_GOV / Days_In_Month` | Normalizes 28/29/30/31-day calendar lengths | FP&A |
| **Bad Feedback Rate %** | Transaction line | `COUNT(feedback = 'Bad') / COUNT(feedback IS NOT NULL)` | Paired with **Wilson 95% CI**; requires `n >= 30` for ranking | CX / Quality |
| **Repeat Buyer Rate %** | Customer | `COUNT(orders >= 2) / COUNT(customers)` | Computed on non-guest accounts (`customer_sk <> -1`) | CRM / Retention |
