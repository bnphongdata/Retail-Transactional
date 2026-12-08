# Retail Transactional Data Warehouse — Medallion Star Schema, Statistical Forensics & Executive BI (DuckDB + Polars)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/Warehouse-DuckDB%20%2B%20Polars-FFF000?logo=duckdb&logoColor=black)
![BI](https://img.shields.io/badge/BI-Streamlit%20%7C%20Power%20BI%20DAX%20%7C%20Tableau-1B365D)
![QA](https://img.shields.io/badge/QA-Ruff%20%2B%20Pytest%206%2F6%20Passed-009E73)
![License](https://img.shields.io/badge/License-MIT-blue)
![Author](https://img.shields.io/badge/Author-B%C3%B9i%20Nh%E1%BA%A5t%20Phong-0F172A)

> **TL;DR:** End-to-end Tier-B Retail Transactional Lakehouse (**Bronze → Silver → Gold Kimball Star Schema** + **SCD Type 1 & 2**) built on **302,010 raw transactions (`$413.04M` GOV, `2023-03-01` to `2024-02-29`)** using **Polars, DuckDB SQL, ZSTD Parquet, and Python 3.12**. Combines veteran statistical inference (**Wilson 95% CI, Mann-Whitney + Cliff's Delta, Benjamini-Hochberg FDR, Kitagawa Mix-Shift, HC3 Logit, STL Time-Series, Kaplan-Meier Survival, Out-of-Time BG/NBD CLV, and K-Means Clustering**) with a **Power BI DAX / Tableau semantic layer**, **Streamlit dashboard**, and **Bilingual (EN & VI) CEO/CFO DOCX reports** by **Bùi Nhất Phong** (`@bnphongdata`).

---

## Table of Contents

- [Executive Summary & Key Metrics](#executive-summary--key-metrics)
- [Architecture & Star Schema Data Model](#architecture--star-schema-data-model)
- [Data Quality, Messy Input Defense & Lineage](#data-quality-messy-input-defense--lineage)
- [Key Analytical Findings](#key-analytical-findings)
- [Visual Analytics Gallery](#visual-analytics-gallery)
- [BI Semantic Layer & Executive Deliverables](#bi-semantic-layer--executive-deliverables)
- [Repository Structure](#repository-structure)
- [Quickstart & Reproduction](#quickstart--reproduction)
- [Citation, Author & License](#citation-author--license)

---

## Executive Summary & Key Metrics

| KPI / Forensic Metric | Verified Value (`USD`) | Business Meaning & Statistical Guardrail |
|---|---:|---|
| **Gross Order Value (GOV)** | **`$413,040,080.74`** | `100%` reconciled between Silver & Gold (`reconciliation_diff = $0.00`) across `302,005` valid orders |
| **Fulfilled Revenue (`Delivered` + `Shipped`)** | **`$267,511,394.86`** (`64.77%`) | Realized top-line; remaining `35.15%` (`$145.17M`) sits in `Processing` (`$78.15M`) & `Pending` (`$67.02M`) |
| **Pending Backlog Value** | **`$67,024,969.73`** (`16.23%`) | Highest operational risk queue (`16.15%` Bad Feedback; `HC3 Logit OR = 1.16x` vs. Delivered) |
| **Order Value (Median / IQR)** | **`$1,041.13`** / **`$1,591.24`** | Right-skewed (`Skew = 0.97`, Mean `$1,367.66`, `P90 = $3,091.47`, `P99 = $4,487.59`) |
| **Trading-Day Daily Run Rate (`Feb-24` vs `Jan-24`)** | **`$1,142.4K/day`** (`+1.9%`) | Feb-24 `-4.7%` raw dip (`$33.13M` vs `$34.75M`) is purely a 29-day leap-year calendar artifact |
| **Overall Bad Feedback Rate (Wilson 95% CI)** | **`14.35%`** (`[14.22%, 14.47%]`) | `Regular` segment posts **`16.74%`** vs. `Premium` **`9.35%`** (`+7.39 pp`; `99.4%` Pure Rate via Kitagawa) |
| **SKU Pareto Concentration (Class A)** | **`214 SKUs` (`44.0%`) → `79.84%` GOV** | Class-A products drive `$329.77M` (`Product Gini = 0.5136`) out of `486` product-category SKUs |
| **Customer Account Concentration (Gini)** | **`0.3707`** (`86,766` accounts) | Top `20%` of accounts represent `41.0%` of GOV; `Customer_ID` median LTV `$4,229.64` (`IQR $4,307.71`) |
| **Out-of-Time BG/NBD Validation (`Dec-23–Feb-24`)** | **Decile Lift `1.00x`** (`r = 0.001`) | Proves `Customer_ID` exhibits stationary Poisson behavior—prevents wasteful ID-level churn promos |
| **K-Means RFM Clustering (`k = 2`)** | **Silhouette `0.423`, ARI `0.944`** | `Core Champions` (`57,197` accts, `$351.87M`) vs. `At-Risk / Low Value` (`29,569` accts, `$60.72M`) |

---

## Architecture & Star Schema Data Model

### Medallion Pipeline Flow

```mermaid
flowchart LR
    RAW["Raw CSV<br/>302,010 rows (80.3 MB)"] --> BRONZE["Bronze Parquet (ZSTD)<br/>Audit cols + _batch_id"]
    BRONZE --> SILVER["Silver Parquet (ZSTD)<br/>Deduplicated, Date/Math Fixed,<br/>PII Hashed/Masked"]
    SILVER --> GOLD["Gold Kimball Star Schema<br/>DuckDB + ZSTD Parquet<br/>(5 Dims + SCD2 + Fact + Marts)"]
    GOLD --> STATS["Veteran Statistical Engine<br/>Kitagawa, HC3 Logit, STL,<br/>KM Survival, BG/NBD, K-Means"]
    GOLD --> BI["BI Semantic Layer<br/>Power BI DAX, Tableau,<br/>Streamlit App"]
    STATS --> EXEC["Executive Delivery<br/>6x 200-DPI PNGs +<br/>Bilingual EN/VI DOCX"]
```

### Gold Kimball Star Schema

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

### Technology Stack Justification

| Layer | Technology | Why Chosen for Tier-B (`80 MB` / `302k` rows) |
|---|---|---|
| **Ingestion & Cleaning** | `Polars 2.2` + `ZSTD Parquet` | Vectorized multi-format date coalescing, math recovery, and PII hashing in `< 2s` |
| **Analytical Warehouse** | `DuckDB 2.0` | In-process columnar SQL for Kimball Star Schema, SCD Type 2 windows, and zero-orphan DQ gates |
| **Statistical & ML Rigor** | `SciPy`, `Statsmodels`, `Scikit-Learn`, `Lifetimes` | Non-parametric inference, BH-FDR, HC3 Logit (`VIF < 5`), STL, KM Survival, BG/NBD CLV |
| **BI & Executive Output** | `Power BI DAX`, `Tableau`, `Streamlit`, `Matplotlib`, `python-docx` | Governed SSOT metrics across interactive web BI and board-ready EN/VI Word briefings |

---

## Data Quality, Messy Input Defense & Lineage

Five real-world data traps were detected during raw profiling and remediated without blind dropping:

1. **Mixed Date Formats & Corrupted Source `Month` (`73,197` Rows):** Source `Date` mixes `%m/%d/%Y` (`182,895` rows) and `%m-%d-%y` (`118,756` rows), plus `359` NULLs routed to `date_sk = -1`. While `Year` matched `100%`, the source `Month` column disagreed with the actual date on **`73,197` rows** (e.g., `8/25/2023` labeled `February`). Silver overrides all calendar fields deterministically from parsed `tx_date`.
2. **Deterministic Financial Recovery (`1,065` Rows):** Across complete rows, `Total_Purchases × Amount = Total_Amount` holds within `9e-7`. Silver deterministically recovers `361` missing quantities, `355` missing unit amounts, and `349` missing totals—quarantining only **`1`** unrecoverable row.
3. **7-Digit `Transaction_ID` Collisions (`14,299` Rows Preserved):** Only `4` exact duplicate row pairs (`8` rows) exist, whereas `7,091` `Transaction_ID` values repeat across unrelated customers/dates. Deduplicating by `Transaction_ID` would destroy millions in valid GOV; Gold assigns surrogate `tx_row_sk`.
4. **PII Privacy Guardrail:** Raw `Phone` and `Address` are dropped before Silver; `Name` is masked to initials (`customer_name_masked`), and `Email` is salted-SHA-256 hashed (`customer_email_sha256`).
5. **SCD Type 1 & Type 2 Governance:** `dim_product` applies SCD Type 1 brand standardization (`Whirepool` → `Whirlpool`, `Mitsubhisi` → `Mitsubishi`, `BlueStar` → `Blue Star`), while `dim_customer_scd2` preserves `271,724` effective-dated `(customer_segment, income_tier)` historical state rows.

Full reconciliation logs and column-level schema metadata are documented in [docs/data_lineage_and_cleaning.md](docs/data_lineage_and_cleaning.md), [docs/data_dictionary.md](docs/data_dictionary.md), and [docs/kpi_framework.md](docs/kpi_framework.md).

---

## Key Analytical Findings

1. **Operational Backlog Traps `$145.17M` (`35.2%` of GOV):** `Pending` orders (`$67.02M`, `16.23%`) and `Processing` orders (`$78.15M`, `18.92%`) leave over a third of Gross Order Value unfulfilled. `Pending` orders carry the highest Bad Feedback rate (**`16.15%`**, `HC3 Logit OR = 1.16x`, `p = 1.8e-24`).
2. **Calendar Illusion Resolved (`+1.9%` Daily Growth):** Apparent Feb-2024 contraction (`$33.13M` vs. Jan-2024 `$34.75M`, `-4.7%` MoM) disappears once normalized for leap-year days (`29` vs. `31`): daily GOV run rate rose from **`$1,120.9K/day`** to **`$1,142.4K/day`** (`826.9` to `833.3` orders/day).
3. **`Regular` Segment Suffers `+7.39 pp` Higher Dissatisfaction (No Simpson's Paradox):** `Regular` (`$200.19M`, `48.5%` GOV) posts **`16.74%`** Bad Feedback vs. `Premium` (`$87.79M`) at **`9.35%`** (Bootstrap 95% CI: `[+7.09, +7.71] pp`, BH-FDR `q < 1e-300`). Kitagawa decomposition confirms **`99.4%` (`+7.35 pp`) is Pure Rate Effect**, not category or country mix-shift.
4. **Payment & Regional Friction (`Debit Card`, `USA`, `UK`):** In multivariable `HC3` Logistic Regression (`Max VIF = 2.13`), **`Debit Card`** (`OR = 1.39x`, `16.91%` Bad Feedback), **`USA`** (`OR = 1.33x`, `$129.87M`, `15.80%`), and **`UK`** (`OR = 1.29x`, `$86.77M`, `15.70%`) are the strongest independent dissatisfaction drivers compared to `Australia` (`11.95%`) and `Cash` (`12.80%`).
5. **Stationary Poisson Customer IDs (Honest BG/NBD Validation):** Out-of-time BG/NBD validation (`2023-03..2023-11` calibration → `2023-12..2024-02` holdout across `82,555` accounts) yields **`1.00x` top-vs-bottom decile lift** (`MAE = 0.735` orders, `r = 0.001`), and Kaplan-Meier repeat timing is invariant across segments (`Log-Rank chi2 = 2.61, p = 0.106`). Executives should target **checkout, regional SLA, and segment-tier CX** rather than individual ID-based churn offers.

---

## Visual Analytics Gallery

| Revenue Run-Rate & Calendar Normalization | Operational Backlog & CX Risk |
|---|---|
| ![Monthly Gross Order Value and trading-day normalized daily run rate chart showing Feb-2024 daily run rate rose 1.9%](reports/figures/01_monthly_gov_and_daily_run_rate.png) | ![Order status revenue breakdown and Bad Feedback rate with Wilson 95% CI showing 145.2M unfulfilled GOV](reports/figures/02_order_status_funnel_and_cx.png) |
| **Multivariable Logit Drivers & Kitagawa Decomposition** | **Country & Payment Method Risk (Wilson 95% CI)** |
| ![Logistic regression odds ratios forest plot and Kitagawa decomposition proving 99.4% pure rate effect](reports/figures/03_bad_feedback_drivers_forest_kitagawa.png) | ![Country and payment method Bad Feedback rates with Wilson 95% CI highlighting USA, UK, and Debit Card](reports/figures/04_country_and_payment_wilson_ci.png) |
| **SKU ABC Pareto & K-Means RFM Clusters** | **Cohort Retention & Kaplan-Meier Survival** |
| ![ABC product Pareto curve showing 214 Class-A SKUs drive 79.8% GOV and K-Means RFM clusters with BG/NBD holdout note](reports/figures/05_abc_pareto_and_rfm_clusters.png) | ![Monthly cohort retention heatmap stabilizing at 23 to 26 percent and Kaplan-Meier time-to-repeat survival curves](reports/figures/06_cohort_retention_and_km_survival.png) |

---

## BI Semantic Layer & Executive Deliverables

- **English Executive Report:** [reports/Retail_Transactional_Executive_Report_EN.docx](reports/Retail_Transactional_Executive_Report_EN.docx)
- **Vietnamese CEO Report:** [reports/Retail_Transactional_Bao_Cao_CEO_VI.docx](reports/Retail_Transactional_Bao_Cao_CEO_VI.docx)
- **Power BI Project (PBIP + TMDL + 3-Page PBIR):** [bi/powerbi_project/RetailTransactional.pbip](bi/powerbi_project/RetailTransactional.pbip)
- **Power BI Semantic Measures:** [bi/powerbi_dax_measures.dax](bi/powerbi_dax_measures.dax)
- **Tableau Calculated Fields:** [bi/tableau_calculated_fields.md](bi/tableau_calculated_fields.md)
- **Interactive Streamlit BI App:** [app/dashboard.py](app/dashboard.py)
- **KPI & Governance Docs:** [docs/kpi_framework.md](docs/kpi_framework.md) · [docs/data_lineage_and_cleaning.md](docs/data_lineage_and_cleaning.md) · [docs/data_dictionary.md](docs/data_dictionary.md)

<details>
<summary><strong>Click to expand: 90-Day Experimentation Design (15% Randomized Holdout + MDE) & Audit Artifacts</strong></summary>

- **Primary Experiment (`Debit Card` & `USA/UK` Checkout/SLA Intervention):**
  - Baseline `Bad Feedback Rate`: `14.35%`
  - Target MDE: `-2.0 percentage points` (`α = 0.05`, `Power = 80%`)
  - Required Sample Size: **`n >= 4,538` transactions per arm** (`15%` randomized holdout control group, monitored for SRM `p > 0.01` and CUPED pre-period variance reduction).
- **Machine-Readable Audit JSONs:**
  - [reports/outputs/data_quality_audit.json](reports/outputs/data_quality_audit.json)
  - [reports/outputs/analytics_summary.json](reports/outputs/analytics_summary.json)

</details>

---

## Repository Structure

```text
Retail Transactional/
├── .github/workflows/ci.yml               # Ruff + Pytest CI pipeline
├── app/dashboard.py                       # Interactive Streamlit + Plotly BI dashboard
├── bi/
│   ├── powerbi_project/                   # Power BI .pbip + TMDL Semantic Model + 3-page PBIR
│   ├── powerbi_dax_measures.dax           # Governed Power BI DAX semantic pack
│   └── tableau_calculated_fields.md       # Tableau LOD & Pareto formulas
├── docs/
│   ├── kpi_framework.md                   # SSOT KPI definitions & commercial driver tree
│   ├── data_lineage_and_cleaning.md       # Row reconciliation & Star Schema ERD
│   └── data_dictionary.md                 # Auto-generated DuckDB Gold schema catalog
├── reports/
│   ├── figures/                           # 6x 200-DPI executive PNG charts
│   ├── outputs/                           # JSON audit & statistical test results
│   ├── Retail_Transactional_Executive_Report_EN.docx
│   └── Retail_Transactional_Bao_Cao_CEO_VI.docx
├── src/retail_analytics/
│   ├── config.py                          # Paths, palette, and SCD standardization maps
│   ├── stats_helpers.py                   # Robust stats, Cliff's Delta, Wilson CI, BH-FDR, Kitagawa
│   ├── etl_pipeline.py                    # Bronze -> Silver -> Gold DuckDB/Parquet ETL
│   ├── analytics.py                       # Hypothesis tests, STL, KM, BG/NBD, K-Means, Logit, Basket
│   ├── charts.py                          # 200-DPI Matplotlib executive visual generator
│   ├── generate_docs_and_reports.py       # Lineage, dictionary & bilingual DOCX builder
│   └── run_all.py                         # Single-command end-to-end orchestrator
├── tests/test_pipeline_and_stats.py       # Unit & DuckDB warehouse reconciliation tests
├── LICENSE                                # MIT License (Bùi Nhất Phong)
├── pyproject.toml                         # uv + Python 3.12 project & Ruff/Pytest config
└── README.md
```

---

## Quickstart & Reproduction

> **Dataset Note:** Raw data (`retail_data.csv/retail_data.csv`, `80.3 MB`) and generated Bronze/Silver/Gold binaries (`data/`) are gitignored to keep the repository lightweight. Place the source CSV at `retail_data.csv/retail_data.csv` before running the full pipeline.

```powershell
# 1. Install Python 3.12 environment and dependencies
uv sync

# 2. Run the full end-to-end pipeline (ETL -> Stats/CLV -> 200-DPI Charts -> Docs & Bilingual DOCX)
uv run python -m retail_analytics.run_all

# 3. Launch the interactive Streamlit Executive BI Dashboard
uv run streamlit run app/dashboard.py

# 4. Run code quality & warehouse reconciliation checks
uv run ruff check src tests app
uv run pytest -v
```

---

## Citation, Author & License

- **Author:** **Bùi Nhất Phong** ([@bnphongdata](https://github.com/bnphongdata))
- **Dataset:** Retail Transactional Dataset (`retail_data.csv`, `302,010` multi-country omnichannel retail orders, `2023-03` to `2024-02`).
- **License:** Released under the [MIT License](LICENSE).
