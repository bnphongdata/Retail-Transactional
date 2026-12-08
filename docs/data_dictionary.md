# Gold Star Schema Data Dictionary

**Author:** Bùi Nhất Phong (`bnphongdata`)  
**Generated Directly From:** `data/retail_warehouse.duckdb`

## `fact_transactions` (302,005 rows)

| Column | Data Type | Null % | SCD / Role | Business Definition |
|---|---|---:|---|---|
| `tx_row_sk` | `BIGINT` | 0.00% | N/A | Surrogate primary key (1 row = 1 valid transaction line) |
| `transaction_id_raw` | `BIGINT` | 0.11% | Degenerate | Source 7-digit Transaction_ID (non-unique due to collisions) |
| `date_sk` | `INTEGER` | 0.00% | N/A | Integer YYYYMMDD foreign key to dim_date (-1 = Unknown) |
| `customer_sk` | `INTEGER` | 0.00% | SCD Type 1 | Surrogate FK to dim_customer (-1 = Guest/Unidentified) |
| `product_sk` | `INTEGER` | 0.00% | SCD Type 1 | Surrogate FK to dim_product (-1 = Unknown) |
| `geography_sk` | `INTEGER` | 0.00% | SCD Type 1 | Surrogate FK to dim_geography (-1 = Unknown) |
| `channel_ops_sk` | `INTEGER` | 0.00% | SCD Type 1 | Surrogate FK to dim_channel_ops (-1 = Unknown) |
| `tx_date` | `DATE` | 0.12% | Dimension/Attribute | Attribute `tx_date` in `fact_transactions` |
| `hour_of_day` | `INTEGER` | 0.12% | Dimension/Attribute | Attribute `hour_of_day` in `fact_transactions` |
| `day_part` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `day_part` in `fact_transactions` |
| `customer_segment_at_tx` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `customer_segment_at_tx` in `fact_transactions` |
| `income_tier_at_tx` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `income_tier_at_tx` in `fact_transactions` |
| `gender_at_tx` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `gender_at_tx` in `fact_transactions` |
| `age_band_at_tx` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `age_band_at_tx` in `fact_transactions` |
| `quantity` | `BIGINT` | 0.00% | Measure | Units purchased in transaction line |
| `unit_amount` | `DOUBLE` | 0.00% | Measure | Unit item price in USD |
| `total_amount` | `DOUBLE` | 0.00% | Measure | Line revenue in USD (quantity * unit_amount) |
| `currency` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `currency` in `fact_transactions` |
| `rating` | `INTEGER` | 0.06% | Dimension/Attribute | Attribute `rating` in `fact_transactions` |
| `feedback` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `feedback` in `fact_transactions` |
| `is_fulfilled` | `BOOLEAN` | 0.00% | Derived Flag | TRUE when order_status in ('Delivered', 'Shipped') |
| `is_pending_backlog` | `BOOLEAN` | 0.00% | Derived Flag | TRUE when order_status = 'Pending' |
| `is_bad_feedback` | `BOOLEAN` | 0.00% | Derived Flag | TRUE when feedback = 'Bad' (Rating = 1) |
| `is_missing_date` | `BOOLEAN` | 0.00% | Dimension/Attribute | Attribute `is_missing_date` in `fact_transactions` |

## `dim_date` (367 rows)

| Column | Data Type | Null % | SCD / Role | Business Definition |
|---|---|---:|---|---|
| `date_sk` | `INTEGER` | 0.00% | N/A | Integer YYYYMMDD foreign key to dim_date (-1 = Unknown) |
| `full_date` | `DATE` | 0.27% | Dimension/Attribute | Attribute `full_date` in `dim_date` |
| `year` | `INTEGER` | 0.27% | Dimension/Attribute | Attribute `year` in `dim_date` |
| `quarter` | `INTEGER` | 0.27% | Dimension/Attribute | Attribute `quarter` in `dim_date` |
| `month_num` | `INTEGER` | 0.27% | Dimension/Attribute | Attribute `month_num` in `dim_date` |
| `month_name` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `month_name` in `dim_date` |
| `year_month` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `year_month` in `dim_date` |
| `day_of_week` | `INTEGER` | 0.27% | Dimension/Attribute | Attribute `day_of_week` in `dim_date` |
| `is_weekend` | `BOOLEAN` | 0.27% | Dimension/Attribute | Attribute `is_weekend` in `dim_date` |
| `days_in_month` | `INTEGER` | 0.27% | Dimension/Attribute | Attribute `days_in_month` in `dim_date` |

## `dim_customer` (86,767 rows)

| Column | Data Type | Null % | SCD / Role | Business Definition |
|---|---|---:|---|---|
| `customer_sk` | `INTEGER` | 0.00% | SCD Type 1 | Surrogate FK to dim_customer (-1 = Guest/Unidentified) |
| `customer_id` | `BIGINT` | 0.00% | Dimension/Attribute | Attribute `customer_id` in `dim_customer` |
| `customer_name_masked` | `VARCHAR` | 0.13% | Dimension/Attribute | Attribute `customer_name_masked` in `dim_customer` |
| `customer_email_sha256` | `VARCHAR` | 0.12% | Dimension/Attribute | Attribute `customer_email_sha256` in `dim_customer` |
| `latest_gender` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `latest_gender` in `dim_customer` |
| `latest_age` | `INTEGER` | 0.07% | Dimension/Attribute | Attribute `latest_age` in `dim_customer` |
| `latest_age_band` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `latest_age_band` in `dim_customer` |
| `latest_income_tier` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `latest_income_tier` in `dim_customer` |
| `latest_customer_segment` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `latest_customer_segment` in `dim_customer` |
| `latest_country` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `latest_country` in `dim_customer` |
| `first_seen_date` | `DATE` | 0.02% | Dimension/Attribute | Attribute `first_seen_date` in `dim_customer` |
| `last_seen_date` | `DATE` | 0.02% | Dimension/Attribute | Attribute `last_seen_date` in `dim_customer` |
| `lifetime_orders` | `BIGINT` | 0.00% | Dimension/Attribute | Attribute `lifetime_orders` in `dim_customer` |
| `lifetime_gov` | `DOUBLE` | 0.00% | Dimension/Attribute | Attribute `lifetime_gov` in `dim_customer` |

## `dim_customer_scd2` (271,724 rows)

| Column | Data Type | Null % | SCD / Role | Business Definition |
|---|---|---:|---|---|
| `customer_scd2_sk` | `INTEGER` | 0.00% | Dimension/Attribute | Attribute `customer_scd2_sk` in `dim_customer_scd2` |
| `customer_id` | `BIGINT` | 0.00% | Dimension/Attribute | Attribute `customer_id` in `dim_customer_scd2` |
| `customer_segment` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `customer_segment` in `dim_customer_scd2` |
| `income_tier` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `income_tier` in `dim_customer_scd2` |
| `effective_from` | `DATE` | 0.00% | SCD Type 2 | SCD Type 2 window start date |
| `effective_to` | `DATE` | 0.00% | SCD Type 2 | SCD Type 2 window end date (9999-12-31 if active) |
| `is_current` | `BOOLEAN` | 0.00% | SCD Type 2 | TRUE for active current version row |

## `dim_product` (854 rows)

| Column | Data Type | Null % | SCD / Role | Business Definition |
|---|---|---:|---|---|
| `product_sk` | `INTEGER` | 0.00% | SCD Type 1 | Surrogate FK to dim_product (-1 = Unknown) |
| `product_category` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `product_category` in `dim_product` |
| `brand_raw` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `brand_raw` in `dim_product` |
| `brand_clean` | `VARCHAR` | 0.00% | SCD Type 1 | Standardized brand name (fixes Whirepool/Mitsubhisi/BlueStar) |
| `product_type` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `product_type` in `dim_product` |
| `product_name` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `product_name` in `dim_product` |

## `dim_geography` (2,895 rows)

| Column | Data Type | Null % | SCD / Role | Business Definition |
|---|---|---:|---|---|
| `geography_sk` | `INTEGER` | 0.00% | SCD Type 1 | Surrogate FK to dim_geography (-1 = Unknown) |
| `country_clean` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `country_clean` in `dim_geography` |
| `state_clean` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `state_clean` in `dim_geography` |
| `city_clean` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `city_clean` in `dim_geography` |

## `dim_channel_ops` (89 rows)

| Column | Data Type | Null % | SCD / Role | Business Definition |
|---|---|---:|---|---|
| `channel_ops_sk` | `INTEGER` | 0.00% | SCD Type 1 | Surrogate FK to dim_channel_ops (-1 = Unknown) |
| `shipping_method` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `shipping_method` in `dim_channel_ops` |
| `payment_method` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `payment_method` in `dim_channel_ops` |
| `order_status` | `VARCHAR` | 0.00% | Dimension/Attribute | Attribute `order_status` in `dim_channel_ops` |
