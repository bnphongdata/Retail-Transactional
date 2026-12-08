# Data Lineage, Cleaning Rules & Star Schema Model

**Author:** Bùi Nhất Phong (`bnphongdata`)  
**Source File:** `retail_data.csv` (`302,010` raw rows)  
**Reporting Currency:** `USD`  
**Date Coverage:** `2023-03-01` to `2024-02-29` (12 complete calendar months)

---

## 1. Row & Value Reconciliation Ledger

| Pipeline Stage | Rule / Transformation | Row Delta | Resulting Rows |
|---|---|---:|---:|
| **Bronze Ingestion** | Immutable raw CSV ingestion + `_ingested_at`, `_source_file`, `_batch_id` | — | `302,010` |
| **Exact Deduplication** | Remove exact duplicate rows across all 30 business columns (`keep='first'`) | `-4` | `302,006` |
| **Financial Quarantine** | Quarantine rows with >=2 missing math fields (`Total_Purchases`, `Amount`, `Total_Amount`) | `-1` | `302,005` |
| **Gold `fact_transactions`** | Load Silver valid rows into Kimball Star Schema (`reconciliation_diff = 0.000000`) | `0` | `302,005` |

---

## 2. Messy Input Defense & Cleaning Rules Applied

1. **Mixed Date Format Defense (`0` Unparsed Non-Null Dates):**
   - Source `Date` contains both `%m/%d/%Y` (`182,895` rows) and `%m-%d-%y` (`118,756` rows), plus `359` NULLs routed to `date_sk = -1` (`Unknown Date`).
   - Verified `Year` matches parsed `tx_date` on **100%** of dated rows, while the source `Month` column disagrees with `tx_date` on **`73,197` rows** (e.g., `8/25/2023` labeled `February`). Silver overrides `Month` deterministically from `tx_date`.
2. **Deterministic Financial Math Recovery (`1,065` Rows Recovered):**
   - Verified `ABS(Total_Purchases * Amount - Total_Amount) <= 9e-7` across all complete rows.
   - Recovered `361` missing quantities, `355` missing unit amounts, and `349` missing total amounts deterministically; quarantined only `1` unrecoverable row.
3. **7-Digit `Transaction_ID` Collision Preservation (`14,299` Rows):**
   - `7,091` `Transaction_ID` values repeat across different customers/dates due to 7-digit ID collisions. Deduplicating by `Transaction_ID` would silently drop valid revenue. Silver assigns a deterministic surrogate primary key `tx_row_sk`.
4. **PII & Privacy Guardrail:**
   - Dropped raw `Phone` and `Address` prior to Silver/Gold.
   - Masked `Name` to initials (`customer_name_masked`) and salted-SHA-256 hashed `Email` (`customer_email_sha256`).
5. **SCD Type 1 & Type 2 Design:**
   - **Type 1 (`dim_product`):** Standardized brand typos (`Whirepool` -> `Whirlpool`, `Mitsubhisi` -> `Mitsubishi`, `BlueStar` -> `Blue Star`) while retaining `brand_raw`.
   - **Type 2 (`dim_customer_scd2`):** Tracks historical `(customer_id, customer_segment, income_tier)` transitions across `271,724` effective-dated version rows.

---

## 3. Gold Kimball Star Schema (`erDiagram`)

```mermaid
erDiagram
    dim_date ||--o{ fact_transactions : "date_sk"
    dim_customer ||--o{ fact_transactions : "customer_sk"
    dim_product ||--o{ fact_transactions : "product_sk"
    dim_geography ||--o{ fact_transactions : "geography_sk"
    dim_channel_ops ||--o{ fact_transactions : "channel_ops_sk"
    dim_customer ||--o{ dim_customer_scd2 : "customer_id"

    fact_transactions {
        bigint tx_row_sk PK
        bigint transaction_id_raw
        int date_sk FK
        int customer_sk FK
        int product_sk FK
        int geography_sk FK
        int channel_ops_sk FK
        bigint quantity
        double unit_amount
        double total_amount
        int rating
        string feedback
        boolean is_fulfilled
        boolean is_pending_backlog
        boolean is_bad_feedback
    }
```
