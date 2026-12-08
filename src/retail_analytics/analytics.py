"""Veteran-grade statistical analytics, survival, BG/NBD CLV, clustering & basket engine.

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

import json
from itertools import combinations

import duckdb
import numpy as np
import pandas as pd
import polars as pl
import statsmodels.api as sm
from lifetimes import BetaGeoFitter, GammaGammaFitter
from lifetimes.utils import calibration_and_holdout_data, summary_data_from_transaction_data
from scipy import stats
from sklearn.cluster import KMeans
from sklearn.metrics import (
    adjusted_rand_score,
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)
from sklearn.preprocessing import StandardScaler
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.tsa.seasonal import STL

from retail_analytics.config import DUCKDB_PATH, GOLD_DIR, OUTPUTS_DIR
from retail_analytics.stats_helpers import (
    benjamini_hochberg_fdr,
    bootstrap_diff_ci,
    gini_coefficient,
    kitagawa_mix_shift,
    mad_modified_zscore,
    mann_whitney_with_effect,
    robust_summary,
    wilson_ci,
)


def _kaplan_meier(durations: np.ndarray, events: np.ndarray) -> dict[str, list[float]]:
    """Compute exact Kaplan-Meier survival curve S(t) for right-censored durations."""
    order = np.argsort(durations)
    t = durations[order]
    e = events[order]
    unique_times = np.unique(t[e == 1])
    s_vals = [1.0]
    t_vals = [0.0]
    surv = 1.0
    for ut in unique_times:
        at_risk = np.sum(t >= ut)
        d_i = np.sum((t == ut) & (e == 1))
        if at_risk > 0:
            surv *= 1.0 - d_i / at_risk
        t_vals.append(float(ut))
        s_vals.append(float(surv))
    return {"time_days": t_vals, "survival_prob": s_vals}


def _logrank_test_two_group(
    t1: np.ndarray, e1: np.ndarray, t2: np.ndarray, e2: np.ndarray
) -> dict[str, float]:
    """Compute Mantel-Cox Log-Rank chi-square statistic and p-value."""
    all_times = np.unique(np.concatenate([t1[e1 == 1], t2[e2 == 1]]))
    o1_minus_e1 = 0.0
    var_sum = 0.0
    for ut in all_times:
        n1 = float(np.sum(t1 >= ut))
        n2 = float(np.sum(t2 >= ut))
        n = n1 + n2
        if n <= 1:
            continue
        d1 = float(np.sum((t1 == ut) & (e1 == 1)))
        d2 = float(np.sum((t2 == ut) & (e2 == 1)))
        d = d1 + d2
        e1_exp = n1 * (d / n)
        v = (n1 * n2 * d * (n - d)) / ((n**2) * (n - 1.0))
        o1_minus_e1 += d1 - e1_exp
        var_sum += v
    chi2 = (o1_minus_e1**2) / var_sum if var_sum > 0 else 0.0
    p_val = float(stats.chi2.sf(chi2, df=1))
    return {"chi2": float(chi2), "p_value": p_val}


def run_analytics() -> dict:
    """Execute full statistical, time-series, CLV, clustering, and basket analytics."""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DUCKDB_PATH))
    try:
        fact_pd = con.execute(
            """
            SELECT
                f.tx_row_sk,
                f.transaction_id_raw,
                f.customer_sk,
                c.customer_id,
                f.tx_date,
                f.date_sk,
                f.hour_of_day,
                f.day_part,
                f.customer_segment_at_tx AS customer_segment,
                f.income_tier_at_tx AS income_tier,
                f.gender_at_tx AS gender,
                f.age_band_at_tx AS age_band,
                f.quantity,
                f.unit_amount,
                f.total_amount,
                f.rating,
                f.feedback,
                f.is_fulfilled,
                f.is_pending_backlog,
                f.is_bad_feedback,
                p.product_category,
                p.brand_clean,
                p.product_type,
                p.product_name,
                g.country_clean AS country,
                g.state_clean AS state,
                o.shipping_method,
                o.payment_method,
                o.order_status
            FROM fact_transactions f
            LEFT JOIN dim_customer c ON f.customer_sk = c.customer_sk
            LEFT JOIN dim_product p ON f.product_sk = p.product_sk
            LEFT JOIN dim_geography g ON f.geography_sk = g.geography_sk
            LEFT JOIN dim_channel_ops o ON f.channel_ops_sk = o.channel_ops_sk;
            """
        ).df()

        monthly_pd = con.execute("SELECT * FROM mart_monthly_kpis ORDER BY year_month;").df()
        pareto_pd = con.execute("SELECT * FROM mart_abc_pareto ORDER BY rev_rank;").df()
        cohort_pd = con.execute("SELECT * FROM mart_cohort_retention ORDER BY cohort_ym, month_index;").df()
    finally:
        con.close()

    # 1. Core Executive KPIs & Reconciliation
    total_gov = float(fact_pd["total_amount"].sum())
    fulfilled_rev = float(fact_pd.loc[fact_pd["is_fulfilled"], "total_amount"].sum())
    processing_rev = float(
        fact_pd.loc[fact_pd["order_status"] == "Processing", "total_amount"].sum()
    )
    pending_rev = float(fact_pd.loc[fact_pd["is_pending_backlog"], "total_amount"].sum())
    unknown_status_rev = float(
        fact_pd.loc[fact_pd["order_status"] == "Unknown", "total_amount"].sum()
    )

    cust_df = fact_pd[fact_pd["customer_sk"] != -1]
    cust_agg = (
        cust_df.groupby("customer_sk", as_index=False)
        .agg(
            customer_id=("customer_id", "first"),
            orders=("tx_row_sk", "count"),
            lifetime_gov=("total_amount", "sum"),
            avg_rating=("rating", "mean"),
            bad_count=("is_bad_feedback", "sum"),
            first_date=("tx_date", "min"),
            last_date=("tx_date", "max"),
        )
    )
    repeat_buyers = int((cust_agg["orders"] >= 2).sum())
    total_customers = int(len(cust_agg))

    fb_valid = fact_pd[fact_pd["feedback"] != "Unknown"]
    bad_fb_count = int(fb_valid["is_bad_feedback"].sum())
    bad_fb_total = int(len(fb_valid))
    bad_rate, bad_lo, bad_hi = wilson_ci(bad_fb_count, bad_fb_total)

    executive_kpis = {
        "total_transactions": int(len(fact_pd)),
        "total_units": int(fact_pd["quantity"].sum()),
        "distinct_customers": total_customers,
        "guest_transactions": int((fact_pd["customer_sk"] == -1).sum()),
        "repeat_buyers": repeat_buyers,
        "repeat_buyer_rate": repeat_buyers / total_customers,
        "total_gov": total_gov,
        "fulfilled_revenue": fulfilled_rev,
        "fulfilled_share": fulfilled_rev / total_gov,
        "processing_revenue": processing_rev,
        "processing_share": processing_rev / total_gov,
        "pending_backlog_value": pending_rev,
        "pending_share": pending_rev / total_gov,
        "unknown_status_revenue": unknown_status_rev,
        "overall_bad_feedback_rate": bad_rate,
        "overall_bad_feedback_ci_low": bad_lo,
        "overall_bad_feedback_ci_high": bad_hi,
        "overall_mean_rating": float(fact_pd["rating"].mean()),
    }

    # 2. Distribution Forensics & Concentration
    tx_amt_summary = robust_summary(fact_pd["total_amount"].to_numpy())
    unit_amt_summary = robust_summary(fact_pd["unit_amount"].to_numpy())
    qty_summary = robust_summary(fact_pd["quantity"].to_numpy())
    cust_ltv_summary = robust_summary(cust_agg["lifetime_gov"].to_numpy())

    _, tx_outlier_mask = mad_modified_zscore(fact_pd["total_amount"].to_numpy())
    _, cust_outlier_mask = mad_modified_zscore(cust_agg["lifetime_gov"].to_numpy())

    ltv_sorted = np.sort(cust_agg["lifetime_gov"].to_numpy())[::-1]
    n_c = len(ltv_sorted)
    top_1pct_share = float(ltv_sorted[: max(1, int(0.01 * n_c))].sum() / ltv_sorted.sum())
    top_5pct_share = float(ltv_sorted[: max(1, int(0.05 * n_c))].sum() / ltv_sorted.sum())
    top_20pct_share = float(ltv_sorted[: max(1, int(0.20 * n_c))].sum() / ltv_sorted.sum())

    abc_summary = (
        pareto_pd.groupby("abc_class", as_index=False)
        .agg(
            sku_count=("product_name", "count"),
            gov=("product_gov", "sum"),
            rev_share=("rev_share", "sum"),
        )
        .to_dict(orient="records")
    )

    distributions = {
        "transaction_total_amount": tx_amt_summary,
        "unit_amount": unit_amt_summary,
        "quantity": qty_summary,
        "customer_lifetime_gov": cust_ltv_summary,
        "tx_mad_outliers": int(tx_outlier_mask.sum()),
        "customer_mad_outliers": int(cust_outlier_mask.sum()),
        "customer_gini": gini_coefficient(cust_agg["lifetime_gov"].to_numpy()),
        "customer_top_1pct_share": top_1pct_share,
        "customer_top_5pct_share": top_5pct_share,
        "customer_top_20pct_share": top_20pct_share,
        "product_gini": gini_coefficient(pareto_pd["product_gov"].to_numpy()),
        "abc_summary": abc_summary,
    }

    # 3. Hypothesis Testing, Effect Size, Wilson 95% CI, Bootstrap & BH-FDR
    def _dim_breakdown(col: str) -> list[dict]:
        rows = []
        for val, grp in fact_pd.groupby(col):
            n_tot = int(len(grp))
            fb_g = grp[grp["feedback"] != "Unknown"]
            bad_n = int(fb_g["is_bad_feedback"].sum())
            fb_n = int(len(fb_g))
            r, lo, hi = wilson_ci(bad_n, fb_n)
            pend_n = int(grp["is_pending_backlog"].sum())
            pr, plo, phi = wilson_ci(pend_n, n_tot)
            rows.append({
                "level": str(val),
                "n": n_tot,
                "gov": float(grp["total_amount"].sum()),
                "gov_share": float(grp["total_amount"].sum() / total_gov),
                "median_aov": float(grp["total_amount"].median()),
                "iqr_aov": float(grp["total_amount"].quantile(0.75) - grp["total_amount"].quantile(0.25)),
                "mean_rating": float(grp["rating"].mean()),
                "bad_feedback_rate": r,
                "bad_ci_low": lo,
                "bad_ci_high": hi,
                "pending_rate": pr,
                "pending_ci_low": plo,
                "pending_ci_high": phi,
            })
        rows.sort(key=lambda d: d["gov"], reverse=True)
        return rows

    breakdowns = {
        "country": _dim_breakdown("country"),
        "customer_segment": _dim_breakdown("customer_segment"),
        "product_category": _dim_breakdown("product_category"),
        "payment_method": _dim_breakdown("payment_method"),
        "shipping_method": _dim_breakdown("shipping_method"),
        "order_status": _dim_breakdown("order_status"),
        "income_tier": _dim_breakdown("income_tier"),
        "brand_clean": _dim_breakdown("brand_clean"),
    }

    # Specific Veteran Pairwise Tests + Kruskal-Wallis + BH-FDR
    reg_df = fb_valid[fb_valid["customer_segment"] == "Regular"]
    prem_df = fb_valid[fb_valid["customer_segment"] == "Premium"]
    new_df = fb_valid[fb_valid["customer_segment"] == "New"]

    mw_seg_amt = mann_whitney_with_effect(reg_df["total_amount"].to_numpy(), prem_df["total_amount"].to_numpy())
    mw_seg_rat = mann_whitney_with_effect(reg_df["rating"].dropna().to_numpy(), prem_df["rating"].dropna().to_numpy())
    boot_bad_seg = bootstrap_diff_ci(
        reg_df["is_bad_feedback"].astype(float).to_numpy(),
        prem_df["is_bad_feedback"].astype(float).to_numpy(),
        stat_fn=np.mean,
        n_boot=2000,
    )

    usa_df = fb_valid[fb_valid["country"] == "USA"]
    aus_df = fb_valid[fb_valid["country"] == "Australia"]
    mw_geo_rat = mann_whitney_with_effect(usa_df["rating"].dropna().to_numpy(), aus_df["rating"].dropna().to_numpy())
    boot_bad_geo = bootstrap_diff_ci(
        usa_df["is_bad_feedback"].astype(float).to_numpy(),
        aus_df["is_bad_feedback"].astype(float).to_numpy(),
        stat_fn=np.mean,
        n_boot=2000,
    )

    debit_df = fb_valid[fb_valid["payment_method"] == "Debit Card"]
    cc_df = fb_valid[fb_valid["payment_method"] == "Credit Card"]
    mw_pay_rat = mann_whitney_with_effect(debit_df["rating"].dropna().to_numpy(), cc_df["rating"].dropna().to_numpy())

    pend_df = fb_valid[fb_valid["order_status"] == "Pending"]
    proc_df = fb_valid[fb_valid["order_status"] == "Processing"]
    mw_ops_rat = mann_whitney_with_effect(pend_df["rating"].dropna().to_numpy(), proc_df["rating"].dropna().to_numpy())

    kw_country = stats.kruskal(
        *[g["rating"].dropna().to_numpy() for k, g in fact_pd.groupby("country") if k != "Unknown"]
    )
    kw_seg = stats.kruskal(
        reg_df["rating"].dropna().to_numpy(),
        prem_df["rating"].dropna().to_numpy(),
        new_df["rating"].dropna().to_numpy(),
    )

    # Chi-Square + Cramer's V on Bad Feedback across dimensions
    def _chi2_cramers(col: str) -> dict[str, float]:
        sub = fb_valid[fb_valid[col] != "Unknown"]
        ct = pd.crosstab(sub[col], sub["is_bad_feedback"])
        chi2, p, _, _ = stats.chi2_contingency(ct)
        n = ct.to_numpy().sum()
        k_min = min(ct.shape) - 1
        cramers_v = float(np.sqrt(chi2 / (n * k_min))) if n > 0 and k_min > 0 else 0.0
        return {"chi2": float(chi2), "p_value": float(p), "cramers_v": cramers_v}

    chi2_tests = {
        "customer_segment_bad_fb": _chi2_cramers("customer_segment"),
        "country_bad_fb": _chi2_cramers("country"),
        "payment_method_bad_fb": _chi2_cramers("payment_method"),
        "order_status_bad_fb": _chi2_cramers("order_status"),
        "product_category_bad_fb": _chi2_cramers("product_category"),
        "brand_bad_fb": _chi2_cramers("brand_clean"),
    }

    # BH-FDR correction across all main hypothesis tests
    raw_tests = [
        ("Segment (Regular vs Premium) Rating MW", mw_seg_rat["p_value"]),
        ("Segment (Regular vs Premium) Amount MW", mw_seg_amt["p_value"]),
        ("Country (USA vs Australia) Rating MW", mw_geo_rat["p_value"]),
        ("Payment (Debit vs Credit) Rating MW", mw_pay_rat["p_value"]),
        ("Order Status (Pending vs Processing) Rating MW", mw_ops_rat["p_value"]),
        ("Kruskal Country Ratings", float(kw_country.pvalue)),
        ("Kruskal Segment Ratings", float(kw_seg.pvalue)),
        ("Chi2 Segment Bad Feedback", chi2_tests["customer_segment_bad_fb"]["p_value"]),
        ("Chi2 Country Bad Feedback", chi2_tests["country_bad_fb"]["p_value"]),
        ("Chi2 Payment Bad Feedback", chi2_tests["payment_method_bad_fb"]["p_value"]),
        ("Chi2 Status Bad Feedback", chi2_tests["order_status_bad_fb"]["p_value"]),
        ("Chi2 Category Bad Feedback", chi2_tests["product_category_bad_fb"]["p_value"]),
        ("Chi2 Brand Bad Feedback", chi2_tests["brand_bad_fb"]["p_value"]),
    ]
    q_vals, rejected = benjamini_hochberg_fdr([p for _, p in raw_tests], alpha=0.05)
    fdr_table = [
        {"test": name, "raw_p": float(p), "fdr_q": float(q), "significant_fdr_05": bool(rej)}
        for (name, p), q, rej in zip(raw_tests, q_vals, rejected, strict=True)
    ]

    # 4. Kitagawa Mix-Shift Decomposition (Simpson's Paradox Guardrail)
    def _run_kitagawa(group_col: str, g0: str, g1: str, stratum_col: str) -> dict:
        sub = fb_valid[fb_valid[group_col].isin([g0, g1]) & (fb_valid[stratum_col] != "Unknown")]
        strata = sorted(sub[stratum_col].unique())
        w0, r0, w1, r1 = [], [], [], []
        for s in strata:
            s0 = sub[(sub[group_col] == g0) & (sub[stratum_col] == s)]
            s1 = sub[(sub[group_col] == g1) & (sub[stratum_col] == s)]
            w0.append(len(s0))
            r0.append(float(s0["is_bad_feedback"].mean()) if len(s0) else 0.0)
            w1.append(len(s1))
            r1.append(float(s1["is_bad_feedback"].mean()) if len(s1) else 0.0)
        res = kitagawa_mix_shift(w0, r0, w1, r1)
        res["group_0"] = g0
        res["group_1"] = g1
        res["stratum"] = stratum_col
        return res

    kitagawa = {
        "premium_vs_regular_by_category": _run_kitagawa("customer_segment", "Premium", "Regular", "product_category"),
        "premium_vs_regular_by_country": _run_kitagawa("customer_segment", "Premium", "Regular", "country"),
        "australia_vs_usa_by_category": _run_kitagawa("country", "Australia", "USA", "product_category"),
        "australia_vs_usa_by_segment": _run_kitagawa("country", "Australia", "USA", "customer_segment"),
    }

    # 5. Time-Series Rigor: Daily STL + CUSUM + Trading-Day Normalization
    daily_df = (
        fact_pd[fact_pd["tx_date"].notna()]
        .groupby("tx_date", as_index=False)
        .agg(tx_count=("tx_row_sk", "count"), gov=("total_amount", "sum"))
        .sort_values("tx_date")
    )
    daily_series = pd.Series(daily_df["gov"].to_numpy(), index=pd.to_datetime(daily_df["tx_date"]))
    stl_res = STL(daily_series, period=7, robust=True).fit()
    rem = stl_res.resid.to_numpy()
    rem_z, rem_outliers = mad_modified_zscore(rem, threshold=3.5)
    # CUSUM on centered daily GOV
    centered = daily_series.to_numpy() - daily_series.mean()
    cusum = np.cumsum(centered)
    acf_lag1 = float(pd.Series(daily_series.to_numpy()).autocorr(lag=1))
    acf_lag7 = float(pd.Series(daily_series.to_numpy()).autocorr(lag=7))

    time_series = {
        "monthly_kpis": monthly_pd.to_dict(orient="records"),
        "daily_gov_mean": float(daily_series.mean()),
        "daily_gov_std": float(daily_series.std(ddof=1)),
        "stl_trend_min": float(stl_res.trend.min()),
        "stl_trend_max": float(stl_res.trend.max()),
        "stl_seasonal_amp": float(stl_res.seasonal.max() - stl_res.seasonal.min()),
        "stl_remainder_mad_outliers": int(rem_outliers.sum()),
        "cusum_max_abs_deviation": float(np.max(np.abs(cusum))),
        "acf_lag1": acf_lag1,
        "acf_lag7": acf_lag7,
        "jan_2024_daily_gov": float(
            monthly_pd.loc[monthly_pd["year_month"] == "2024-01", "daily_gov_run_rate"].iloc[0]
        ),
        "feb_2024_daily_gov": float(
            monthly_pd.loc[monthly_pd["year_month"] == "2024-02", "daily_gov_run_rate"].iloc[0]
        ),
    }

    # 6. Survival Analysis (Kaplan-Meier time-to-2nd-order) & BG/NBD + Gamma-Gamma CLV
    valid_cust_tx = fact_pd[(fact_pd["customer_sk"] != -1) & (fact_pd["tx_date"].notna())].copy()
    valid_cust_tx["tx_date"] = pd.to_datetime(valid_cust_tx["tx_date"])
    end_dt = pd.Timestamp("2024-02-29")

    # Survival: 1st order to 2nd order (distinct date or tx_row_sk)
    first_two = (
        valid_cust_tx.sort_values(["customer_sk", "tx_date", "tx_row_sk"])
        .groupby("customer_sk", as_index=False)
        .agg(
            first_date=("tx_date", "first"),
            first_segment=("customer_segment", "first"),
            n_orders=("tx_row_sk", "count"),
            second_date=("tx_date", lambda s: s.iloc[1] if len(s) >= 2 else pd.NaT),
        )
    )
    first_two["event"] = first_two["second_date"].notna().astype(int)
    first_two["duration_days"] = np.where(
        first_two["event"] == 1,
        (first_two["second_date"] - first_two["first_date"]).dt.days,
        (end_dt - first_two["first_date"]).dt.days,
    )
    # Exclude same-day repeat or ensure duration >= 0
    first_two["duration_days"] = np.maximum(first_two["duration_days"], 0)
    km_curves = {}
    for seg in ["Regular", "New", "Premium"]:
        sub = first_two[first_two["first_segment"] == seg]
        km_curves[seg] = _kaplan_meier(sub["duration_days"].to_numpy(), sub["event"].to_numpy())
    lr_reg_prem = _logrank_test_two_group(
        first_two.loc[first_two["first_segment"] == "Regular", "duration_days"].to_numpy(),
        first_two.loc[first_two["first_segment"] == "Regular", "event"].to_numpy(),
        first_two.loc[first_two["first_segment"] == "Premium", "duration_days"].to_numpy(),
        first_two.loc[first_two["first_segment"] == "Premium", "event"].to_numpy(),
    )

    # BG/NBD + Gamma-Gamma Out-of-Time Holdout Validation
    cal_hold = calibration_and_holdout_data(
        valid_cust_tx,
        customer_id_col="customer_sk",
        datetime_col="tx_date",
        monetary_value_col="total_amount",
        calibration_period_end="2023-11-30",
        observation_period_end="2024-02-29",
        freq="D",
    )
    bgf_cal = BetaGeoFitter(penalizer_coef=0.001)
    bgf_cal.fit(cal_hold["frequency_cal"], cal_hold["recency_cal"], cal_hold["T_cal"])
    holdout_days = 91
    cal_hold["pred_purchases_holdout"] = bgf_cal.predict(
        holdout_days, cal_hold["frequency_cal"], cal_hold["recency_cal"], cal_hold["T_cal"]
    )
    mae_hold = float(np.mean(np.abs(cal_hold["frequency_holdout"] - cal_hold["pred_purchases_holdout"])))
    rmse_hold = float(
        np.sqrt(np.mean((cal_hold["frequency_holdout"] - cal_hold["pred_purchases_holdout"]) ** 2))
    )
    corr_hold = float(np.corrcoef(cal_hold["frequency_holdout"], cal_hold["pred_purchases_holdout"])[0, 1])
    cal_hold["decile"] = pd.qcut(
        cal_hold["pred_purchases_holdout"].rank(method="first"), 10, labels=False
    )
    top_dec_actual = float(cal_hold.loc[cal_hold["decile"] == 9, "frequency_holdout"].mean())
    bot_dec_actual = float(cal_hold.loc[cal_hold["decile"] == 0, "frequency_holdout"].mean())
    decile_lift = top_dec_actual / bot_dec_actual if bot_dec_actual > 0 else 0.0

    # Full-window BG/NBD + Gamma-Gamma Scoring
    rfm_lt = summary_data_from_transaction_data(
        valid_cust_tx,
        customer_id_col="customer_sk",
        datetime_col="tx_date",
        monetary_value_col="total_amount",
        observation_period_end="2024-02-29",
        freq="D",
    )
    bgf_full = BetaGeoFitter(penalizer_coef=0.001)
    bgf_full.fit(rfm_lt["frequency"], rfm_lt["recency"], rfm_lt["T"])
    rfm_lt["p_alive"] = bgf_full.conditional_probability_alive(
        rfm_lt["frequency"], rfm_lt["recency"], rfm_lt["T"]
    )
    rfm_lt["exp_purchases_90d"] = bgf_full.conditional_expected_number_of_purchases_up_to_time(
        90, rfm_lt["frequency"], rfm_lt["recency"], rfm_lt["T"]
    )
    rfm_lt["exp_purchases_365d"] = bgf_full.conditional_expected_number_of_purchases_up_to_time(
        365, rfm_lt["frequency"], rfm_lt["recency"], rfm_lt["T"]
    )

    repeat_cal = rfm_lt[(rfm_lt["frequency"] > 0) & (rfm_lt["monetary_value"] > 0)]
    freq_mon_corr = float(repeat_cal[["frequency", "monetary_value"]].corr().iloc[0, 1])
    ggf = GammaGammaFitter(penalizer_coef=0.001)
    ggf.fit(repeat_cal["frequency"], repeat_cal["monetary_value"])

    # For customers with frequency == 0, fallback expected order value to global median/mean order value
    exp_avg_val = pd.Series(
        float(fact_pd["total_amount"].mean()), index=rfm_lt.index, dtype=float
    )
    exp_avg_val.loc[repeat_cal.index] = ggf.conditional_expected_average_profit(
        repeat_cal["frequency"], repeat_cal["monetary_value"]
    )
    rfm_lt["expected_order_value"] = exp_avg_val
    rfm_lt["clv_90d_predicted"] = rfm_lt["exp_purchases_90d"] * rfm_lt["expected_order_value"]
    rfm_lt["clv_365d_predicted"] = rfm_lt["exp_purchases_365d"] * rfm_lt["expected_order_value"]

    # 7. RFM + Validated K-Means Clustering (k=2..8 + Bootstrap ARI)
    rfm_base = cust_agg.set_index("customer_sk").join(
        rfm_lt[["frequency", "recency", "T", "monetary_value", "p_alive", "exp_purchases_90d", "clv_90d_predicted", "clv_365d_predicted"]],
        how="left",
    )
    rfm_base["recency_days"] = (end_dt - pd.to_datetime(rfm_base["last_date"])).dt.days
    rfm_base["recency_days"] = rfm_base["recency_days"].fillna(rfm_base["recency_days"].median())
    for clv_col in ["p_alive", "exp_purchases_90d", "clv_90d_predicted", "clv_365d_predicted"]:
        rfm_base[clv_col] = rfm_base[clv_col].fillna(0.0)
    feat_cols = ["recency_days", "orders", "lifetime_gov"]
    X_raw = rfm_base[feat_cols].copy()
    X_raw["orders"] = np.log1p(X_raw["orders"])
    X_raw["lifetime_gov"] = np.log1p(X_raw["lifetime_gov"])
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_raw)

    rng = np.random.default_rng(42)
    sample_idx = rng.choice(len(X_scaled), size=min(12000, len(X_scaled)), replace=False)
    X_sample = X_scaled[sample_idx]
    k_metrics = []
    for k in range(2, 9):
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels_s = km.fit_predict(X_sample)
        k_metrics.append({
            "k": k,
            "silhouette": float(silhouette_score(X_sample, labels_s)),
            "calinski_harabasz": float(calinski_harabasz_score(X_sample, labels_s)),
            "davies_bouldin": float(davies_bouldin_score(X_sample, labels_s)),
        })

    # Choose optimal k maximizing silhouette (usually k=3 or k=4)
    best_k = max(k_metrics, key=lambda d: d["silhouette"])["k"]
    km_final = KMeans(n_clusters=best_k, random_state=42, n_init=10)
    rfm_base["cluster_id"] = km_final.fit_predict(X_scaled)

    # Bootstrap ARI stability on sample
    base_labels = km_final.predict(X_sample)
    ari_scores = []
    for b in range(10):
        b_idx = rng.choice(len(X_sample), size=int(0.8 * len(X_sample)), replace=False)
        km_b = KMeans(n_clusters=best_k, random_state=100 + b, n_init=10)
        km_b.fit(X_sample[b_idx])
        pred_full_s = km_b.predict(X_sample)
        ari_scores.append(float(adjusted_rand_score(base_labels, pred_full_s)))

    # Name clusters cleanly by ascending lifetime_gov rank
    cluster_order = (
        rfm_base.groupby("cluster_id")["lifetime_gov"].mean().sort_values().index.tolist()
    )
    tier_names_map = {
        2: ["At-Risk / Low Value", "Core Champions"],
        3: ["Dormant / Low-Value", "Steady Core", "VIP Champions"],
        4: ["At-Risk / Infrequent", "Developing Buyers", "Loyal Core", "VIP Champions"],
    }.get(best_k, [f"Tier {i+1}" for i in range(best_k)])
    cluster_name_dict = {cid: tier_names_map[i] for i, cid in enumerate(cluster_order)}
    rfm_base["rfm_cluster_label"] = rfm_base["cluster_id"].map(cluster_name_dict)

    cluster_summary = (
        rfm_base.groupby("rfm_cluster_label", as_index=False)
        .agg(
            customers=("customer_id", "count"),
            avg_recency_days=("recency_days", "mean"),
            median_orders=("orders", "median"),
            mean_orders=("orders", "mean"),
            median_ltv=("lifetime_gov", "median"),
            total_gov=("lifetime_gov", "sum"),
            mean_p_alive=("p_alive", "mean"),
            total_clv_365d=("clv_365d_predicted", "sum"),
        )
        .sort_values("median_ltv", ascending=False)
        .to_dict(orient="records")
    )

    # Save Gold Customer RFM + CLV Mart
    rfm_out = rfm_base.reset_index()
    pl.from_pandas(rfm_out).write_parquet(
        GOLD_DIR / "mart_customer_rfm_clv.parquet", compression="zstd"
    )

    # 8. Driver Regression (Logit on Bad Feedback with VIF Check & HC3 Robust SE)
    reg_sample = fb_valid[
        (fb_valid["customer_segment"] != "Unknown")
        & (fb_valid["country"] != "Unknown")
        & (fb_valid["payment_method"] != "Unknown")
        & (fb_valid["order_status"] != "Unknown")
        & (fb_valid["product_category"] != "Unknown")
    ].copy()
    reg_sample["log_amount"] = np.log1p(reg_sample["total_amount"])
    X_reg = pd.get_dummies(
        reg_sample[[
            "customer_segment",
            "country",
            "payment_method",
            "order_status",
            "product_category",
            "log_amount",
        ]],
        drop_first=True,
        dtype=float,
    )
    X_reg = sm.add_constant(X_reg)
    y_reg = reg_sample["is_bad_feedback"].astype(float)

    # Compute VIF on non-constant predictors (on 25k stratified sample for speed)
    X_vif = X_reg.drop(columns=["const"]).sample(n=min(25000, len(X_reg)), random_state=42)
    vif_list = [
        {"feature": col, "vif": float(variance_inflation_factor(X_vif.to_numpy(), i))}
        for i, col in enumerate(X_vif.columns)
    ]
    max_vif = max(d["vif"] for d in vif_list)

    logit_model = sm.Logit(y_reg, X_reg).fit(disp=False, cov_type="HC3")
    logit_summary = []
    for feat in X_reg.columns:
        if feat == "const":
            continue
        coef = float(logit_model.params[feat])
        se = float(logit_model.bse[feat])
        pval = float(logit_model.pvalues[feat])
        logit_summary.append({
            "feature": feat,
            "log_odds": coef,
            "odds_ratio": float(np.exp(coef)),
            "robust_se": se,
            "p_value": pval,
        })
    logit_summary.sort(key=lambda d: abs(d["log_odds"]), reverse=True)

    # 9. Market Basket / Co-occurrence Analysis (Customer-level Product Type affinity)
    basket_pairs = {}
    type_counts = {}
    cust_baskets = (
        fact_pd[(fact_pd["customer_sk"] != -1) & (fact_pd["product_type"] != "Unknown")]
        .groupby("customer_sk")["product_type"]
        .unique()
    )
    n_baskets = len(cust_baskets)
    for items in cust_baskets:
        unique_items = sorted(set(items))
        for it in unique_items:
            type_counts[it] = type_counts.get(it, 0) + 1
        if len(unique_items) >= 2:
            for a, b in combinations(unique_items, 2):
                basket_pairs[(a, b)] = basket_pairs.get((a, b), 0) + 1

    basket_rows = []
    for (a, b), cnt in basket_pairs.items():
        if cnt < 200:
            continue
        sup = cnt / n_baskets
        sup_a = type_counts[a] / n_baskets
        sup_b = type_counts[b] / n_baskets
        lift = sup / (sup_a * sup_b)
        conf_a_to_b = cnt / type_counts[a]
        basket_rows.append({
            "item_a": a,
            "item_b": b,
            "co_occurrence_customers": cnt,
            "support": sup,
            "confidence_a_to_b": conf_a_to_b,
            "lift": lift,
        })
    basket_rows.sort(key=lambda d: d["lift"], reverse=True)
    basket_df = pd.DataFrame(basket_rows[:50])
    pl.from_pandas(basket_df).write_parquet(
        GOLD_DIR / "mart_market_basket.parquet", compression="zstd"
    )

    # 10. Experimentation Power & MDE (15% Holdout for Bad Feedback Reduction)
    p0 = bad_rate
    p1 = max(0.01, p0 - 0.02)  # Detect 2.0 pp drop in Bad Feedback rate
    z_alpha = 1.96
    z_beta = 0.8416
    p_bar = 0.5 * (p0 + p1)
    n_per_arm = int(
        np.ceil(
            (z_alpha * np.sqrt(2 * p_bar * (1 - p_bar)) + z_beta * np.sqrt(p0 * (1 - p0) + p1 * (1 - p1))) ** 2
            / ((p0 - p1) ** 2)
        )
    )

    # Also update DuckDB with the two new Gold marts
    con = duckdb.connect(str(DUCKDB_PATH))
    try:
        con.execute(
            f"CREATE OR REPLACE TABLE mart_customer_rfm_clv AS SELECT * FROM read_parquet('{(GOLD_DIR / 'mart_customer_rfm_clv.parquet').as_posix()}');"
        )
        con.execute(
            f"CREATE OR REPLACE TABLE mart_market_basket AS SELECT * FROM read_parquet('{(GOLD_DIR / 'mart_market_basket.parquet').as_posix()}');"
        )
    finally:
        con.close()

    summary = {
        "executive_kpis": executive_kpis,
        "distributions": distributions,
        "breakdowns": breakdowns,
        "hypothesis_tests": {
            "segment_reg_vs_prem_amount": mw_seg_amt,
            "segment_reg_vs_prem_rating": mw_seg_rat,
            "segment_reg_vs_prem_bad_fb_bootstrap": boot_bad_seg,
            "geo_usa_vs_aus_rating": mw_geo_rat,
            "geo_usa_vs_aus_bad_fb_bootstrap": boot_bad_geo,
            "payment_debit_vs_cc_rating": mw_pay_rat,
            "status_pending_vs_processing_rating": mw_ops_rat,
            "kruskal_country_rating_p": float(kw_country.pvalue),
            "kruskal_segment_rating_p": float(kw_seg.pvalue),
            "chi2_cramers_v": chi2_tests,
            "benjamini_hochberg_fdr": fdr_table,
        },
        "kitagawa_mix_shift": kitagawa,
        "time_series": time_series,
        "survival_and_clv": {
            "km_curves": km_curves,
            "logrank_regular_vs_premium": lr_reg_prem,
            "bgnbd_holdout_validation": {
                "calibration_end": "2023-11-30",
                "holdout_end": "2024-02-29",
                "holdout_days": holdout_days,
                "customers_evaluated": int(len(cal_hold)),
                "mae_orders": mae_hold,
                "rmse_orders": rmse_hold,
                "pearson_corr": corr_hold,
                "top_decile_actual_orders": top_dec_actual,
                "bottom_decile_actual_orders": bot_dec_actual,
                "top_vs_bottom_decile_lift": decile_lift,
            },
            "gamma_gamma_freq_monetary_corr": freq_mon_corr,
            "portfolio_mean_p_alive": float(rfm_lt["p_alive"].mean()),
            "portfolio_total_clv_90d": float(rfm_lt["clv_90d_predicted"].sum()),
            "portfolio_total_clv_365d": float(rfm_lt["clv_365d_predicted"].sum()),
        },
        "clustering_and_regression": {
            "k_sweep": k_metrics,
            "optimal_k": best_k,
            "bootstrap_ari_mean": float(np.mean(ari_scores)),
            "bootstrap_ari_min": float(np.min(ari_scores)),
            "cluster_summary": cluster_summary,
            "logit_max_vif": max_vif,
            "logit_pseudo_r2": float(logit_model.prsquared),
            "logit_top_drivers": logit_summary[:12],
        },
        "market_basket_top15": basket_rows[:15],
        "cohort_retention_sample": cohort_pd.to_dict(orient="records"),
        "experiment_design": {
            "target_metric": "Bad Feedback Rate",
            "baseline_rate": p0,
            "target_mde_pp": -2.0,
            "alpha": 0.05,
            "power": 0.80,
            "required_n_per_arm": n_per_arm,
            "recommended_holdout_pct": 0.15,
        },
    }

    summary_path = OUTPUTS_DIR / "analytics_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = run_analytics()
    print("=== ANALYTICS COMPLETE ===")
    print("GOV:", round(res["executive_kpis"]["total_gov"], 2))
    print("Fulfilled Rev:", round(res["executive_kpis"]["fulfilled_revenue"], 2))
    print("Pending Backlog:", round(res["executive_kpis"]["pending_backlog_value"], 2))
    print("Customer Gini:", round(res["distributions"]["customer_gini"], 4))
    print("Optimal k:", res["clustering_and_regression"]["optimal_k"], "ARI:", round(res["clustering_and_regression"]["bootstrap_ari_mean"], 4))
    print("BG/NBD Holdout MAE:", round(res["survival_and_clv"]["bgnbd_holdout_validation"]["mae_orders"], 4), "Decile Lift:", round(res["survival_and_clv"]["bgnbd_holdout_validation"]["top_vs_bottom_decile_lift"], 2))
    print("Logit Max VIF:", round(res["clustering_and_regression"]["logit_max_vif"], 3))
