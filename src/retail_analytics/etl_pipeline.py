"""Medallion ETL Pipeline (Bronze -> Silver -> Gold Kimball Star Schema).

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import polars as pl

from retail_analytics.config import (
    BRAND_TYPO_MAP,
    BRONZE_DIR,
    DUCKDB_PATH,
    GOLD_DIR,
    OUTPUTS_DIR,
    RAW_CSV_PATH,
    REPORTING_CURRENCY,
    SILVER_DIR,
)

PII_SALT = "retail_tx_2026_bnphongdata"


def _mask_name(name: str | None) -> str:
    """Mask personal names while preserving initials for auditability."""
    if not name or not name.strip():
        return "Unknown"
    parts = name.strip().split()
    return " ".join(f"{p[0]}***" for p in parts if p)


def _hash_email(email: str | None) -> str:
    """Return salted SHA-256 prefix for anonymized PII linkage."""
    if not email or not email.strip():
        return "unknown"
    digest = hashlib.sha256(f"{PII_SALT}:{email.strip().lower()}".encode()).hexdigest()
    return digest[:16]


def build_bronze(raw_csv: Path = RAW_CSV_PATH) -> tuple[Path, int]:
    """Ingest raw CSV into immutable Bronze Parquet with audit metadata."""
    BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    batch_id = datetime.now(UTC).strftime("batch_%Y%m%dT%H%M%SZ")
    ingested_at = datetime.now(UTC).isoformat()

    df = pl.read_csv(raw_csv, infer_schema_length=10000, ignore_errors=False)
    df_bronze = df.with_row_index(name="_raw_row_num", offset=1).with_columns(
        pl.lit(ingested_at).alias("_ingested_at"),
        pl.lit(raw_csv.name).alias("_source_file"),
        pl.lit(batch_id).alias("_batch_id"),
    )
    bronze_path = BRONZE_DIR / "transactions_bronze.parquet"
    df_bronze.write_parquet(bronze_path, compression="zstd")
    return bronze_path, df_bronze.height


def build_silver(bronze_path: Path) -> tuple[Path, dict]:
    """Standardize, deduplicate, recover math, mask PII, and log lineage."""
    SILVER_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    df = pl.read_parquet(bronze_path)
    raw_rows = df.height
    raw_cols = [c for c in df.columns if not c.startswith("_")]

    # 1. Exact duplicate removal across business columns
    exact_dups = int(df.select(raw_cols).is_duplicated().sum())
    df_dedup = df.unique(subset=raw_cols, keep="first", maintain_order=True)
    exact_dups_removed = raw_rows - df_dedup.height

    # 2. Ambiguous date defense (%m/%d/%Y and %m-%d-%y verified against Year)
    df_dated = df_dedup.with_columns(
        pl.coalesce([
            pl.col("Date").str.strptime(pl.Date, "%m/%d/%Y", strict=False),
            pl.col("Date").str.strptime(pl.Date, "%m-%d-%y", strict=False),
            pl.col("Date").str.strptime(pl.Date, "%m/%d/%y", strict=False),
            pl.col("Date").str.strptime(pl.Date, "%m-%d-%Y", strict=False),
        ]).alias("tx_date"),
        pl.col("Time").str.split(":").list.get(0).cast(pl.Int32, strict=False).alias("hour_of_day"),
    )

    unparsed_dates = int(
        df_dated.filter(pl.col("Date").is_not_null() & pl.col("tx_date").is_null()).height
    )
    missing_date_rows = int(df_dated.filter(pl.col("tx_date").is_null()).height)
    source_month_mismatches = int(
        df_dated.filter(
            pl.col("tx_date").is_not_null()
            & pl.col("Month").is_not_null()
            & (pl.col("tx_date").dt.strftime("%B") != pl.col("Month"))
        ).height
    )

    # 3. Deterministic math recovery: Total_Amount = Total_Purchases * Amount
    rec_qty_count = int(
        df_dated.filter(
            pl.col("Total_Purchases").is_null()
            & pl.col("Amount").is_not_null()
            & pl.col("Total_Amount").is_not_null()
        ).height
    )
    rec_amt_count = int(
        df_dated.filter(
            pl.col("Amount").is_null()
            & pl.col("Total_Purchases").is_not_null()
            & pl.col("Total_Amount").is_not_null()
        ).height
    )
    rec_tot_count = int(
        df_dated.filter(
            pl.col("Total_Amount").is_null()
            & pl.col("Total_Purchases").is_not_null()
            & pl.col("Amount").is_not_null()
        ).height
    )

    df_math = df_dated.with_columns(
        pl.when(
            pl.col("Total_Purchases").is_null()
            & pl.col("Amount").is_not_null()
            & pl.col("Total_Amount").is_not_null()
            & (pl.col("Amount") > 0)
        )
        .then((pl.col("Total_Amount") / pl.col("Amount")).round(0).cast(pl.Int64))
        .otherwise(pl.col("Total_Purchases"))
        .alias("quantity"),
        pl.when(
            pl.col("Amount").is_null()
            & pl.col("Total_Purchases").is_not_null()
            & pl.col("Total_Amount").is_not_null()
            & (pl.col("Total_Purchases") > 0)
        )
        .then(pl.col("Total_Amount") / pl.col("Total_Purchases").cast(pl.Float64))
        .otherwise(pl.col("Amount"))
        .alias("unit_amount"),
        pl.when(
            pl.col("Total_Amount").is_null()
            & pl.col("Total_Purchases").is_not_null()
            & pl.col("Amount").is_not_null()
        )
        .then(pl.col("Total_Purchases").cast(pl.Float64) * pl.col("Amount"))
        .otherwise(pl.col("Total_Amount"))
        .alias("total_amount"),
    )

    # Quarantine rows with unrecoverable financials or non-positive amounts
    invalid_math_mask = (
        pl.col("quantity").is_null()
        | pl.col("unit_amount").is_null()
        | pl.col("total_amount").is_null()
        | (pl.col("quantity") <= 0)
        | (pl.col("unit_amount") <= 0)
        | (pl.col("total_amount") <= 0)
    )
    df_quarantine = df_math.filter(invalid_math_mask)
    quarantine_path = SILVER_DIR / "quarantine_rows.parquet"
    df_quarantine.write_parquet(quarantine_path, compression="zstd")

    df_valid = df_math.filter(~invalid_math_mask)

    # 4. PII Masking/Hashing + SCD Type 1 standardizations + derived analytical flags
    df_silver = (
        df_valid.with_row_index(name="tx_row_sk", offset=1)
        .with_columns(
            pl.col("tx_row_sk").cast(pl.Int64),
            pl.col("Transaction_ID").cast(pl.Int64).alias("transaction_id_raw"),
            pl.col("Customer_ID").cast(pl.Int64).alias("customer_id"),
            pl.col("Name")
            .map_elements(_mask_name, return_dtype=pl.String)
            .alias("customer_name_masked"),
            pl.col("Email")
            .map_elements(_hash_email, return_dtype=pl.String)
            .alias("customer_email_sha256"),
            pl.col("Country").fill_null("Unknown").str.strip_chars().alias("country_clean"),
            pl.col("State").fill_null("Unknown").str.strip_chars().alias("state_clean"),
            pl.col("City").fill_null("Unknown").str.strip_chars().alias("city_clean"),
            pl.col("Gender").fill_null("Unknown").str.strip_chars().alias("gender_clean"),
            pl.col("Income").fill_null("Unknown").str.strip_chars().alias("income_tier"),
            pl.col("Customer_Segment")
            .fill_null("Unknown")
            .str.strip_chars()
            .alias("customer_segment"),
            pl.col("Age").cast(pl.Int32).alias("age"),
            pl.when(pl.col("Age").is_null())
            .then(pl.lit("Unknown"))
            .when(pl.col("Age") <= 25)
            .then(pl.lit("18-25"))
            .when(pl.col("Age") <= 35)
            .then(pl.lit("26-35"))
            .when(pl.col("Age") <= 45)
            .then(pl.lit("36-45"))
            .when(pl.col("Age") <= 55)
            .then(pl.lit("46-55"))
            .otherwise(pl.lit("56+"))
            .alias("age_band"),
            pl.col("Product_Category")
            .fill_null("Unknown")
            .str.strip_chars()
            .alias("product_category"),
            pl.col("Product_Brand").fill_null("Unknown").str.strip_chars().alias("brand_raw"),
            pl.col("Product_Brand")
            .fill_null("Unknown")
            .str.strip_chars()
            .replace(BRAND_TYPO_MAP)
            .alias("brand_clean"),
            pl.col("Product_Type").fill_null("Unknown").str.strip_chars().alias("product_type"),
            pl.col("products").fill_null("Unknown").str.strip_chars().alias("product_name"),
            pl.col("Shipping_Method")
            .fill_null("Unknown")
            .str.strip_chars()
            .alias("shipping_method"),
            pl.col("Payment_Method")
            .fill_null("Unknown")
            .str.strip_chars()
            .alias("payment_method"),
            pl.col("Order_Status").fill_null("Unknown").str.strip_chars().alias("order_status"),
            pl.col("Feedback").fill_null("Unknown").str.strip_chars().alias("feedback"),
            pl.col("Ratings").cast(pl.Int32).alias("rating"),
            pl.when(pl.col("hour_of_day").is_null())
            .then(pl.lit("Unknown"))
            .when(pl.col("hour_of_day") < 6)
            .then(pl.lit("Night (00-05)"))
            .when(pl.col("hour_of_day") < 12)
            .then(pl.lit("Morning (06-11)"))
            .when(pl.col("hour_of_day") < 18)
            .then(pl.lit("Afternoon (12-17)"))
            .otherwise(pl.lit("Evening (18-23)"))
            .alias("day_part"),
            pl.col("Order_Status").is_in(["Delivered", "Shipped"]).fill_null(False).alias(
                "is_fulfilled"
            ),
            (pl.col("Order_Status") == "Pending").fill_null(False).alias("is_pending_backlog"),
            (pl.col("Feedback") == "Bad").fill_null(False).alias("is_bad_feedback"),
            pl.col("tx_date").is_null().alias("is_missing_date"),
            pl.when(pl.col("tx_date").is_not_null())
            .then(pl.col("tx_date").dt.strftime("%Y%m%d").cast(pl.Int32))
            .otherwise(pl.lit(-1, dtype=pl.Int32))
            .alias("date_sk"),
            pl.lit(REPORTING_CURRENCY).alias("currency"),
        )
        .select([
            "tx_row_sk",
            "transaction_id_raw",
            "customer_id",
            "customer_name_masked",
            "customer_email_sha256",
            "age",
            "age_band",
            "gender_clean",
            "income_tier",
            "customer_segment",
            "country_clean",
            "state_clean",
            "city_clean",
            "tx_date",
            "date_sk",
            "is_missing_date",
            "hour_of_day",
            "day_part",
            "quantity",
            "unit_amount",
            "total_amount",
            "currency",
            "product_category",
            "brand_raw",
            "brand_clean",
            "product_type",
            "product_name",
            "shipping_method",
            "payment_method",
            "order_status",
            "feedback",
            "rating",
            "is_fulfilled",
            "is_pending_backlog",
            "is_bad_feedback",
            "_raw_row_num",
            "_ingested_at",
            "_batch_id",
        ])
    )

    silver_path = SILVER_DIR / "transactions_silver.parquet"
    df_silver.write_parquet(silver_path, compression="zstd")

    # Transaction_ID collision diagnostics (different customers sharing 7-digit IDs)
    dup_tx_id_rows = int(
        df_silver.filter(
            pl.col("transaction_id_raw").is_not_null()
            & pl.col("transaction_id_raw").is_duplicated()
        ).height
    )
    guest_rows = int(df_silver.filter(pl.col("customer_id").is_null()).height)

    audit = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source_file": RAW_CSV_PATH.name,
        "reporting_currency": REPORTING_CURRENCY,
        "bronze_rows": raw_rows,
        "exact_duplicate_rows_detected": exact_dups,
        "exact_duplicate_rows_removed": exact_dups_removed,
        "unparsed_non_null_dates": unparsed_dates,
        "missing_date_rows_routed_to_unknown": missing_date_rows,
        "source_month_column_mismatches_overridden": source_month_mismatches,
        "recovered_quantity_rows": rec_qty_count,
        "recovered_unit_amount_rows": rec_amt_count,
        "recovered_total_amount_rows": rec_tot_count,
        "total_math_rows_recovered": rec_qty_count + rec_amt_count + rec_tot_count,
        "quarantined_unrecoverable_rows": df_quarantine.height,
        "silver_valid_rows": df_silver.height,
        "silver_total_gov": float(df_silver["total_amount"].sum()),
        "source_tx_id_collision_rows_preserved": dup_tx_id_rows,
        "guest_null_customer_rows": guest_rows,
        "distinct_customers": int(
            df_silver.filter(pl.col("customer_id").is_not_null())["customer_id"].n_unique()
        ),
        "date_min": str(df_silver["tx_date"].min()),
        "date_max": str(df_silver["tx_date"].max()),
        "pii_columns_removed_or_hashed": ["Name (masked)", "Email (SHA-256)", "Phone (dropped)", "Address (dropped)"],
    }

    audit_path = OUTPUTS_DIR / "data_quality_audit.json"
    audit_path.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    return silver_path, audit


def build_gold(silver_path: Path) -> dict:
    """Build Kimball Star Schema, SCD Type 2, Gold marts, and run DQ gates in DuckDB."""
    GOLD_DIR.mkdir(parents=True, exist_ok=True)
    if DUCKDB_PATH.exists():
        DUCKDB_PATH.unlink()

    con = duckdb.connect(str(DUCKDB_PATH))
    try:
        con.execute(
            f"CREATE OR REPLACE TABLE stg_silver AS SELECT * FROM read_parquet('{silver_path.as_posix()}');"
        )

        # 1. dim_date (contiguous calendar + sk=-1 Unknown)
        min_d, max_d = con.execute(
            "SELECT MIN(tx_date), MAX(tx_date) FROM stg_silver WHERE tx_date IS NOT NULL;"
        ).fetchone()
        con.execute(
            f"""
            CREATE OR REPLACE TABLE dim_date AS
            SELECT -1 AS date_sk,
                   NULL::DATE AS full_date,
                   NULL::INT AS year,
                   NULL::INT AS quarter,
                   NULL::INT AS month_num,
                   'Unknown' AS month_name,
                   'Unknown' AS year_month,
                   NULL::INT AS day_of_week,
                   NULL::BOOLEAN AS is_weekend,
                   NULL::INT AS days_in_month
            UNION ALL
            SELECT
                CAST(strftime(d, '%Y%m%d') AS INT) AS date_sk,
                d::DATE AS full_date,
                EXTRACT('year' FROM d)::INT AS year,
                EXTRACT('quarter' FROM d)::INT AS quarter,
                EXTRACT('month' FROM d)::INT AS month_num,
                strftime(d, '%b') AS month_name,
                strftime(d, '%Y-%m') AS year_month,
                EXTRACT('isodow' FROM d)::INT AS day_of_week,
                (EXTRACT('isodow' FROM d) IN (6, 7)) AS is_weekend,
                EXTRACT('day' FROM (date_trunc('month', d) + INTERVAL '1 month' - INTERVAL '1 day'))::INT AS days_in_month
            FROM generate_series(DATE '{min_d}', DATE '{max_d}', INTERVAL '1 day') AS t(d);
            """
        )

        # 2. dim_customer (SCD Type 1 latest profile + sk=-1 Guest)
        con.execute(
            """
            CREATE OR REPLACE TABLE dim_customer AS
            WITH ranked AS (
                SELECT
                    customer_id,
                    customer_name_masked,
                    customer_email_sha256,
                    gender_clean,
                    age,
                    age_band,
                    income_tier,
                    customer_segment,
                    country_clean,
                    tx_date,
                    tx_row_sk,
                    ROW_NUMBER() OVER (
                        PARTITION BY customer_id
                        ORDER BY COALESCE(tx_date, DATE '1900-01-01') DESC, tx_row_sk DESC
                    ) AS rn_latest,
                    MIN(tx_date) OVER (PARTITION BY customer_id) AS first_seen_date,
                    MAX(tx_date) OVER (PARTITION BY customer_id) AS last_seen_date,
                    COUNT(*) OVER (PARTITION BY customer_id) AS lifetime_orders,
                    SUM(total_amount) OVER (PARTITION BY customer_id) AS lifetime_gov
                FROM stg_silver
                WHERE customer_id IS NOT NULL
            )
            SELECT
                -1 AS customer_sk,
                NULL::BIGINT AS customer_id,
                'Guest / Unidentified' AS customer_name_masked,
                'unknown' AS customer_email_sha256,
                'Unknown' AS latest_gender,
                NULL::INT AS latest_age,
                'Unknown' AS latest_age_band,
                'Unknown' AS latest_income_tier,
                'Unknown' AS latest_customer_segment,
                'Unknown' AS latest_country,
                NULL::DATE AS first_seen_date,
                NULL::DATE AS last_seen_date,
                0::BIGINT AS lifetime_orders,
                0.0::DOUBLE AS lifetime_gov
            UNION ALL
            SELECT
                ROW_NUMBER() OVER (ORDER BY customer_id)::INT AS customer_sk,
                customer_id,
                customer_name_masked,
                customer_email_sha256,
                gender_clean AS latest_gender,
                age AS latest_age,
                age_band AS latest_age_band,
                income_tier AS latest_income_tier,
                customer_segment AS latest_customer_segment,
                country_clean AS latest_country,
                first_seen_date,
                last_seen_date,
                lifetime_orders,
                lifetime_gov
            FROM ranked
            WHERE rn_latest = 1;
            """
        )

        # 3. dim_customer_scd2 (SCD Type 2 tracking segment & income transitions)
        con.execute(
            """
            CREATE OR REPLACE TABLE dim_customer_scd2 AS
            WITH ordered AS (
                SELECT
                    customer_id,
                    COALESCE(tx_date, DATE '2023-03-01') AS event_date,
                    tx_row_sk,
                    customer_segment,
                    income_tier,
                    LAG(customer_segment) OVER (
                        PARTITION BY customer_id
                        ORDER BY COALESCE(tx_date, DATE '1900-01-01'), tx_row_sk
                    ) AS prev_segment,
                    LAG(income_tier) OVER (
                        PARTITION BY customer_id
                        ORDER BY COALESCE(tx_date, DATE '1900-01-01'), tx_row_sk
                    ) AS prev_income
                FROM stg_silver
                WHERE customer_id IS NOT NULL
            ),
            changes AS (
                SELECT
                    customer_id,
                    event_date,
                    tx_row_sk,
                    customer_segment,
                    income_tier
                FROM ordered
                WHERE prev_segment IS NULL
                   OR prev_segment IS DISTINCT FROM customer_segment
                   OR prev_income IS DISTINCT FROM income_tier
            ),
            windows AS (
                SELECT
                    customer_id,
                    customer_segment,
                    income_tier,
                    event_date AS effective_from,
                    LEAD(event_date) OVER (
                        PARTITION BY customer_id ORDER BY event_date, tx_row_sk
                    ) AS next_effective_date
                FROM changes
            )
            SELECT
                ROW_NUMBER() OVER (ORDER BY customer_id, effective_from)::INT AS customer_scd2_sk,
                customer_id,
                customer_segment,
                income_tier,
                effective_from,
                COALESCE(next_effective_date - INTERVAL '1 day', DATE '9999-12-31')::DATE AS effective_to,
                (next_effective_date IS NULL) AS is_current
            FROM windows;
            """
        )

        # 4. dim_product (+ sk=-1)
        con.execute(
            """
            CREATE OR REPLACE TABLE dim_product AS
            WITH uniq AS (
                SELECT DISTINCT
                    product_category,
                    brand_raw,
                    brand_clean,
                    product_type,
                    product_name
                FROM stg_silver
            )
            SELECT
                -1 AS product_sk,
                'Unknown' AS product_category,
                'Unknown' AS brand_raw,
                'Unknown' AS brand_clean,
                'Unknown' AS product_type,
                'Unknown' AS product_name
            UNION ALL
            SELECT
                ROW_NUMBER() OVER (
                    ORDER BY product_category, brand_clean, product_type, product_name, brand_raw
                )::INT AS product_sk,
                product_category,
                brand_raw,
                brand_clean,
                product_type,
                product_name
            FROM uniq;
            """
        )

        # 5. dim_geography (+ sk=-1)
        con.execute(
            """
            CREATE OR REPLACE TABLE dim_geography AS
            WITH uniq AS (
                SELECT DISTINCT country_clean, state_clean, city_clean
                FROM stg_silver
            )
            SELECT
                -1 AS geography_sk,
                'Unknown' AS country_clean,
                'Unknown' AS state_clean,
                'Unknown' AS city_clean
            UNION ALL
            SELECT
                ROW_NUMBER() OVER (ORDER BY country_clean, state_clean, city_clean)::INT AS geography_sk,
                country_clean,
                state_clean,
                city_clean
            FROM uniq;
            """
        )

        # 6. dim_channel_ops (+ sk=-1)
        con.execute(
            """
            CREATE OR REPLACE TABLE dim_channel_ops AS
            WITH uniq AS (
                SELECT DISTINCT shipping_method, payment_method, order_status
                FROM stg_silver
            )
            SELECT
                -1 AS channel_ops_sk,
                'Unknown' AS shipping_method,
                'Unknown' AS payment_method,
                'Unknown' AS order_status
            UNION ALL
            SELECT
                ROW_NUMBER() OVER (ORDER BY shipping_method, payment_method, order_status)::INT AS channel_ops_sk,
                shipping_method,
                payment_method,
                order_status
            FROM uniq;
            """
        )

        # 7. fact_transactions (Grain: 1 row = 1 deduplicated valid transaction line item)
        con.execute(
            """
            CREATE OR REPLACE TABLE fact_transactions AS
            SELECT
                s.tx_row_sk,
                s.transaction_id_raw,
                COALESCE(d.date_sk, -1) AS date_sk,
                COALESCE(c.customer_sk, -1) AS customer_sk,
                COALESCE(p.product_sk, -1) AS product_sk,
                COALESCE(g.geography_sk, -1) AS geography_sk,
                COALESCE(o.channel_ops_sk, -1) AS channel_ops_sk,
                s.tx_date,
                s.hour_of_day,
                s.day_part,
                s.customer_segment AS customer_segment_at_tx,
                s.income_tier AS income_tier_at_tx,
                s.gender_clean AS gender_at_tx,
                s.age_band AS age_band_at_tx,
                s.quantity,
                s.unit_amount,
                s.total_amount,
                s.currency,
                s.rating,
                s.feedback,
                s.is_fulfilled,
                s.is_pending_backlog,
                s.is_bad_feedback,
                s.is_missing_date
            FROM stg_silver s
            LEFT JOIN dim_date d
                ON s.date_sk = d.date_sk
            LEFT JOIN dim_customer c
                ON s.customer_id = c.customer_id
            LEFT JOIN dim_product p
                ON s.product_category = p.product_category
               AND s.brand_raw = p.brand_raw
               AND s.brand_clean = p.brand_clean
               AND s.product_type = p.product_type
               AND s.product_name = p.product_name
            LEFT JOIN dim_geography g
                ON s.country_clean = g.country_clean
               AND s.state_clean = g.state_clean
               AND s.city_clean = g.city_clean
            LEFT JOIN dim_channel_ops o
                ON s.shipping_method = o.shipping_method
               AND s.payment_method = o.payment_method
               AND s.order_status = o.order_status;
            """
        )

        # 8. Gold Marts: Monthly KPIs, ABC Pareto, Cohort Retention
        con.execute(
            """
            CREATE OR REPLACE TABLE mart_monthly_kpis AS
            SELECT
                d.year_month,
                MAX(d.days_in_month) AS days_in_month,
                COUNT(*) AS tx_count,
                COUNT(DISTINCT CASE WHEN f.customer_sk <> -1 THEN f.customer_sk END) AS active_customers,
                SUM(f.quantity) AS total_units,
                SUM(f.total_amount) AS gross_order_value,
                SUM(CASE WHEN f.is_fulfilled THEN f.total_amount ELSE 0 END) AS fulfilled_revenue,
                SUM(CASE WHEN f.is_pending_backlog THEN f.total_amount ELSE 0 END) AS pending_backlog_value,
                SUM(f.total_amount) / MAX(d.days_in_month) AS daily_gov_run_rate,
                COUNT(*)::DOUBLE / MAX(d.days_in_month) AS daily_tx_run_rate,
                AVG(f.total_amount) AS mean_aov,
                MEDIAN(f.total_amount) AS median_aov,
                AVG(f.rating) AS mean_rating,
                AVG(CASE WHEN f.feedback <> 'Unknown' THEN CASE WHEN f.is_bad_feedback THEN 1.0 ELSE 0.0 END END) AS bad_feedback_rate
            FROM fact_transactions f
            JOIN dim_date d ON f.date_sk = d.date_sk
            WHERE d.date_sk <> -1
            GROUP BY d.year_month
            ORDER BY d.year_month;
            """
        )

        con.execute(
            """
            CREATE OR REPLACE TABLE mart_abc_pareto AS
            WITH prod_rev AS (
                SELECT
                    p.product_name,
                    p.product_category,
                    COUNT(*) AS tx_count,
                    SUM(f.quantity) AS total_units,
                    SUM(f.total_amount) AS product_gov,
                    AVG(f.rating) AS avg_rating,
                    AVG(CASE WHEN f.feedback <> 'Unknown' THEN CASE WHEN f.is_bad_feedback THEN 1.0 ELSE 0.0 END END) AS bad_feedback_rate
                FROM fact_transactions f
                JOIN dim_product p ON f.product_sk = p.product_sk
                WHERE p.product_sk <> -1
                GROUP BY p.product_name, p.product_category
            ),
            ranked AS (
                SELECT
                    *,
                    SUM(product_gov) OVER () AS total_gov,
                    SUM(product_gov) OVER (
                        ORDER BY product_gov DESC, product_name ASC
                        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                    ) AS cum_gov,
                    ROW_NUMBER() OVER (ORDER BY product_gov DESC, product_name ASC) AS rev_rank,
                    COUNT(*) OVER () AS total_skus
                FROM prod_rev
            )
            SELECT
                rev_rank,
                product_name,
                product_category,
                tx_count,
                total_units,
                product_gov,
                product_gov / total_gov AS rev_share,
                cum_gov / total_gov AS cum_rev_share,
                CASE
                    WHEN (cum_gov / total_gov) <= 0.80 THEN 'A'
                    WHEN (cum_gov / total_gov) <= 0.95 THEN 'B'
                    ELSE 'C'
                END AS abc_class,
                avg_rating,
                bad_feedback_rate
            FROM ranked
            ORDER BY rev_rank;
            """
        )

        con.execute(
            """
            CREATE OR REPLACE TABLE mart_cohort_retention AS
            WITH cust_tx AS (
                SELECT
                    f.customer_sk,
                    DATE_TRUNC('month', f.tx_date)::DATE AS tx_month,
                    f.total_amount
                FROM fact_transactions f
                WHERE f.customer_sk <> -1 AND f.tx_date IS NOT NULL
            ),
            first_cohort AS (
                SELECT customer_sk, MIN(tx_month) AS cohort_month
                FROM cust_tx
                GROUP BY customer_sk
            ),
            cohort_sizes AS (
                SELECT cohort_month, COUNT(*) AS cohort_size
                FROM first_cohort
                GROUP BY cohort_month
            ),
            activity AS (
                SELECT
                    fc.cohort_month,
                    DATE_DIFF('month', fc.cohort_month, ct.tx_month)::INT AS month_index,
                    COUNT(DISTINCT ct.customer_sk) AS active_customers,
                    SUM(ct.total_amount) AS cohort_gov
                FROM cust_tx ct
                JOIN first_cohort fc ON ct.customer_sk = fc.customer_sk
                GROUP BY fc.cohort_month, month_index
            )
            SELECT
                strftime(a.cohort_month, '%Y-%m') AS cohort_ym,
                cs.cohort_size,
                a.month_index,
                a.active_customers,
                a.active_customers::DOUBLE / cs.cohort_size AS retention_rate,
                a.cohort_gov
            FROM activity a
            JOIN cohort_sizes cs ON a.cohort_month = cs.cohort_month
            ORDER BY cohort_ym, a.month_index;
            """
        )

        # 9. Mandatory Data Quality Gates
        gates = {}
        pk_checks = [
            ("dim_date", "date_sk"),
            ("dim_customer", "customer_sk"),
            ("dim_customer_scd2", "customer_scd2_sk"),
            ("dim_product", "product_sk"),
            ("dim_geography", "geography_sk"),
            ("dim_channel_ops", "channel_ops_sk"),
            ("fact_transactions", "tx_row_sk"),
        ]
        for tbl, pk in pk_checks:
            total, distinct_pk = con.execute(
                f"SELECT COUNT(*), COUNT(DISTINCT {pk}) FROM {tbl};"
            ).fetchone()
            assert total == distinct_pk, f"PK uniqueness failed for {tbl}.{pk}: {total} != {distinct_pk}"
            gates[f"unique_{tbl}_{pk}"] = int(total)

        fk_checks = [
            ("dim_date", "date_sk"),
            ("dim_customer", "customer_sk"),
            ("dim_product", "product_sk"),
            ("dim_geography", "geography_sk"),
            ("dim_channel_ops", "channel_ops_sk"),
        ]
        for dim_tbl, fk in fk_checks:
            orphans = con.execute(
                f"""
                SELECT COUNT(*)
                FROM fact_transactions f
                LEFT JOIN {dim_tbl} d ON f.{fk} = d.{fk}
                WHERE d.{fk} IS NULL;
                """
            ).fetchone()[0]
            assert orphans == 0, f"Orphan FK found in fact_transactions.{fk}: {orphans}"
            gates[f"orphans_{fk}"] = int(orphans)

        silver_sum, gold_sum = con.execute(
            """
            SELECT
                (SELECT SUM(total_amount) FROM stg_silver),
                (SELECT SUM(total_amount) FROM fact_transactions);
            """
        ).fetchone()
        diff = abs(float(silver_sum) - float(gold_sum))
        assert diff < 1e-2, f"Financial reconciliation failed: diff={diff}"
        gates["silver_sum_gov"] = float(silver_sum)
        gates["gold_sum_gov"] = float(gold_sum)
        gates["reconciliation_diff"] = float(diff)

        # Export Gold tables to Parquet (ZSTD)
        gold_tables = [
            "dim_date",
            "dim_customer",
            "dim_customer_scd2",
            "dim_product",
            "dim_geography",
            "dim_channel_ops",
            "fact_transactions",
            "mart_monthly_kpis",
            "mart_abc_pareto",
            "mart_cohort_retention",
        ]
        for tbl in gold_tables:
            out_pq = GOLD_DIR / f"{tbl}.parquet"
            con.execute(f"COPY {tbl} TO '{out_pq.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD);")

        # Update audit JSON with Gold gates
        audit_path = OUTPUTS_DIR / "data_quality_audit.json"
        if audit_path.exists():
            audit_data = json.loads(audit_path.read_text(encoding="utf-8"))
            audit_data["gold_quality_gates"] = gates
            audit_path.write_text(json.dumps(audit_data, indent=2), encoding="utf-8")

        return gates
    finally:
        con.close()


def run_etl() -> tuple[dict, dict]:
    """Execute full Bronze -> Silver -> Gold Medallion ETL pipeline."""
    bronze_path, bronze_rows = build_bronze()
    silver_path, audit = build_silver(bronze_path)
    gates = build_gold(silver_path)
    return audit, gates


if __name__ == "__main__":
    audit_res, gates_res = run_etl()
    print("=== DATA QUALITY AUDIT ===")
    print(json.dumps(audit_res, indent=2))
    print("=== GOLD QUALITY GATES ===")
    print(json.dumps(gates_res, indent=2))
