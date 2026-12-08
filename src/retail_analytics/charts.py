"""Publication-grade 200-DPI executive visualizations (Tufte, Few, Knaflic, Okabe-Ito).

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

import json

import duckdb
import matplotlib.pyplot as plt
import numpy as np

from retail_analytics.config import DUCKDB_PATH, FIGURES_DIR, OUTPUTS_DIR, PALETTE

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": PALETTE["light_gray"],
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
})


def _add_header(fig: plt.Figure, title: str, subtitle: str) -> None:
    """Place consistent left-aligned Action Title and scope subtitle."""
    fig.suptitle(title, x=0.04, y=0.98, ha="left", fontsize=13.5, fontweight="bold", color=PALETTE["ink"])
    fig.text(0.04, 0.925, subtitle, ha="left", fontsize=9.5, color=PALETTE["slate"], parse_math=False)


def generate_all_charts() -> list[str]:
    """Generate all 6 executive PNG figures into reports/figures/."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    summary = json.loads((OUTPUTS_DIR / "analytics_summary.json").read_text(encoding="utf-8"))

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        monthly_df = con.execute("SELECT * FROM mart_monthly_kpis ORDER BY year_month;").df()
        pareto_df = con.execute("SELECT * FROM mart_abc_pareto ORDER BY rev_rank;").df()
        cohort_df = con.execute("SELECT * FROM mart_cohort_retention ORDER BY cohort_ym, month_index;").df()
    finally:
        con.close()

    saved: list[str] = []

    # 1. Monthly GOV vs Trading-Day Normalized Daily Run Rate
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 6.8), sharex=True, gridspec_kw={"height_ratios": [1.1, 1]})
    fig.subplots_adjust(top=0.84, hspace=0.22)
    _add_header(
        fig,
        "Feb-2024 Revenue Dip Is a Calendar Artifact: Daily Run Rate Actually Rose +1.9%",
        "Monthly Gross Order Value ($M) vs. Trading-Day Normalized Daily Run Rate ($K/day) | n = 301,646 dated orders (2023-03 to 2024-02)",
    )
    x = np.arange(len(monthly_df))
    bar_colors = [PALETTE["amber"] if ym == "2024-02" else "#CBD5E1" for ym in monthly_df["year_month"]]
    bars = ax1.bar(x, monthly_df["gross_order_value"] / 1e6, color=bar_colors, width=0.62)
    ax1.set_ylabel("Monthly GOV ($M)", color=PALETTE["ink"], fontsize=9.5)
    ax1.set_ylim(0, 46)
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    for _idx, b in enumerate(bars):
        ax1.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.6, f"${b.get_height():.1f}M", ha="center", va="bottom", fontsize=8, color=PALETTE["ink"])
    ax1.annotate(
        "Feb-24: 29 days\n($33.1M raw, -4.7% MoM)",
        xy=(11, monthly_df["gross_order_value"].iloc[-1] / 1e6 + 2.5),
        xytext=(7.2, 40.5),
        arrowprops=dict(arrowstyle="->", color=PALETTE["vermilion"], lw=1.3),
        fontsize=8.5,
        fontweight="bold",
        color=PALETTE["vermilion"],
    )

    daily_k = monthly_df["daily_gov_run_rate"] / 1e3
    ax2.plot(x, daily_k, color=PALETTE["navy"], marker="o", linewidth=2.4, markersize=6)
    ax2.axhline(daily_k.mean(), color=PALETTE["slate"], linestyle=":", linewidth=1.2, label=f"12-Mo Avg: ${daily_k.mean():,.1f}K/day")
    ax2.scatter([11], [daily_k.iloc[-1]], color=PALETTE["teal"], s=85, zorder=5)
    ax2.annotate(
        f"Feb-24 Daily Run Rate: ${daily_k.iloc[-1]:,.1f}K/day (+1.9% vs Jan-24)",
        xy=(11, daily_k.iloc[-1]),
        xytext=(5.8, 1175),
        arrowprops=dict(arrowstyle="->", color=PALETTE["teal"], lw=1.3),
        fontsize=8.5,
        fontweight="bold",
        color=PALETTE["teal"],
    )
    ax2.set_ylabel("Daily GOV Run Rate ($K/day)", color=PALETTE["ink"], fontsize=9.5)
    ax2.set_ylim(1040, 1210)
    ax2.set_xticks(x)
    ax2.set_xticklabels(monthly_df["year_month"], rotation=25, ha="right", fontsize=8.5)
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    ax2.legend(loc="lower left", frameon=False, fontsize=8.5)
    p1 = FIGURES_DIR / "01_monthly_gov_and_daily_run_rate.png"
    fig.savefig(p1)
    plt.close(fig)
    saved.append(str(p1))

    # 2. Order Status Fulfillment & Bad Feedback Risk
    status_rows = [r for r in summary["breakdowns"]["order_status"] if r["level"] != "Unknown"]
    status_rows.sort(key=lambda r: r["gov"], reverse=False)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 5.2))
    fig.subplots_adjust(top=0.80, wspace=0.14)
    _add_header(
        fig,
        "$145.2M (35.2% of GOV) Sits Unfulfilled; Pending Orders Drive Highest Dissatisfaction",
        "Order Status Revenue ($M) & Bad Feedback Rate (% with Wilson 95% CI) | n = 301,770 known-status transactions",
    )
    labels = [r["level"] for r in status_rows]
    gov_m = [r["gov"] / 1e6 for r in status_rows]
    s_colors = [
        PALETTE["vermilion"] if lbl == "Pending" else (PALETTE["amber"] if lbl == "Processing" else PALETTE["blue"])
        for lbl in labels
    ]
    y_pos = np.arange(len(labels))
    bars = ax1.barh(y_pos, gov_m, color=s_colors, height=0.55)
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(labels, fontsize=9.5)
    ax1.set_xlabel("Gross Order Value ($M)", fontsize=9.5)
    ax1.set_xlim(0, 235)
    ax1.grid(axis="x", linestyle="--", alpha=0.4)
    for b, r in zip(bars, status_rows, strict=True):
        ax1.text(b.get_width() + 3.0, b.get_y() + b.get_height() / 2, f"${r['gov']/1e6:.1f}M ({r['gov_share']*100:.1f}%)", va="center", fontsize=8.5, color=PALETTE["ink"])

    bad_pct = [r["bad_feedback_rate"] * 100 for r in status_rows]
    err_lo = [(r["bad_feedback_rate"] - r["bad_ci_low"]) * 100 for r in status_rows]
    err_hi = [(r["bad_ci_high"] - r["bad_feedback_rate"]) * 100 for r in status_rows]
    ax2.barh(y_pos, bad_pct, xerr=[err_lo, err_hi], color=s_colors, height=0.55, capsize=4)
    ax2.axvline(summary["executive_kpis"]["overall_bad_feedback_rate"] * 100, color=PALETTE["slate"], linestyle="--", linewidth=1.3)
    ax2.text(14.55, 3.45, "Portfolio Avg: 14.35%", fontsize=8.2, color=PALETTE["slate"], fontweight="bold")
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels([])
    ax2.set_xlabel("Bad Feedback Rate (%)", fontsize=9.5)
    ax2.set_xlim(0, 20.5)
    ax2.set_ylim(-0.5, 3.75)
    ax2.grid(axis="x", linestyle="--", alpha=0.4)
    for y_i, val, hi_e in zip(y_pos, bad_pct, err_hi, strict=True):
        ax2.text(val + hi_e + 0.35, y_i, f"{val:.2f}%", va="center", fontsize=8.5, fontweight="bold", color=PALETTE["ink"])
    p2 = FIGURES_DIR / "02_order_status_funnel_and_cx.png"
    fig.savefig(p2)
    plt.close(fig)
    saved.append(str(p2))

    # 3. HC3 Logit Drivers Forest Plot + Kitagawa Mix-Shift Proof
    drivers = summary["clustering_and_regression"]["logit_top_drivers"][:10]
    drivers_sorted = sorted(drivers, key=lambda d: d["odds_ratio"])
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.6), gridspec_kw={"width_ratios": [1.35, 1]})
    fig.subplots_adjust(top=0.80, wspace=0.35)
    _add_header(
        fig,
        "Debit Card, USA/UK & Regular Tier Drive Bad Feedback; Pure Rate Dominates Mix-Shift",
        "Left: Logistic Regression Odds Ratios (HC3 Robust 95% CI, Max VIF=2.13) | Right: Kitagawa Decomposition (Regular vs. Premium)",
    )
    f_labels = [
        d["feature"]
        .replace("customer_segment_", "Segment: ")
        .replace("payment_method_", "Payment: ")
        .replace("product_category_", "Category: ")
        .replace("country_", "Country: ")
        .replace("order_status_", "Status: ")
        for d in drivers_sorted
    ]
    ors = [d["odds_ratio"] for d in drivers_sorted]
    ci_l = [d["odds_ratio"] - np.exp(d["log_odds"] - 1.96 * d["robust_se"]) for d in drivers_sorted]
    ci_h = [np.exp(d["log_odds"] + 1.96 * d["robust_se"]) - d["odds_ratio"] for d in drivers_sorted]
    d_colors = [PALETTE["vermilion"] if o > 1.0 else PALETTE["teal"] for o in ors]
    y_d = np.arange(len(f_labels))
    ax1.axvline(1.0, color=PALETTE["slate"], linestyle="--", linewidth=1.2)
    ax1.errorbar(ors, y_d, xerr=[ci_l, ci_h], fmt="o", color=PALETTE["navy"], ecolor=PALETTE["slate"], capsize=3, elinewidth=1.5)
    ax1.scatter(ors, y_d, color=d_colors, s=55, zorder=4)
    ax1.set_yticks(y_d)
    ax1.set_yticklabels(f_labels, fontsize=8.5)
    ax1.set_xlabel("Odds Ratio for Bad Feedback (1.0 = Neutral)", fontsize=9.5)
    ax1.set_xlim(0.55, 1.56)
    ax1.grid(axis="x", linestyle="--", alpha=0.4)
    for y_i, o, ch in zip(y_d, ors, ci_h, strict=True):
        ax1.text(o + ch + 0.015, y_i, f"{o:.2f}x", va="center", fontsize=8, color=PALETTE["ink"])

    kit = summary["kitagawa_mix_shift"]["premium_vs_regular_by_category"]
    k_cats = ["Premium\nBaseline", "Pure Rate\nEffect", "Category\nMix-Shift", "Regular\nObserved"]
    k_vals = [kit["agg_period_0"] * 100, kit["pure_rate_effect"] * 100, kit["mix_shift_effect"] * 100, kit["agg_period_1"] * 100]
    bottoms = [0.0, kit["agg_period_0"] * 100, (kit["agg_period_0"] + kit["pure_rate_effect"]) * 100, 0.0]
    k_colors = [PALETTE["blue"], PALETTE["vermilion"], PALETTE["muted_gray"], PALETTE["navy"]]
    bars_k = ax2.bar(np.arange(4), k_vals, bottom=bottoms, color=k_colors, width=0.55)
    ax2.set_xticks(np.arange(4))
    ax2.set_xticklabels(k_cats, fontsize=8.5)
    ax2.set_ylabel("Bad Feedback Rate (%)", fontsize=9.5)
    ax2.set_ylim(0, 20)
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    for idx, (b, val, bot) in enumerate(zip(bars_k, k_vals, bottoms, strict=True)):
        top = bot + val
        lbl = f"{val:.2f}%" if idx in (0, 3) else f"+{val:.2f} pp"
        ax2.text(b.get_x() + b.get_width() / 2, top + 0.35, lbl, ha="center", fontsize=8.5, fontweight="bold", color=PALETTE["ink"])
    ax2.text(1.5, 18.2, "99.4% Pure Rate Effect\n(No Simpson's Paradox)", ha="center", fontsize=8.5, bbox=dict(boxstyle="round,pad=0.3", facecolor="#FFF7ED", edgecolor=PALETTE["amber"]))
    p3 = FIGURES_DIR / "03_bad_feedback_drivers_forest_kitagawa.png"
    fig.savefig(p3)
    plt.close(fig)
    saved.append(str(p3))

    # 4. Country & Payment Method Risk Profile (Wilson 95% CI)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 5.0))
    fig.subplots_adjust(top=0.80, wspace=0.30)
    _add_header(
        fig,
        "USA/UK & Debit Card Transactions Lead Dissatisfaction Across Major Markets",
        "Bad Feedback Rate (% with Wilson 95% CI) & Share of Total GOV | Unknowns excluded",
    )
    c_rows = sorted([r for r in summary["breakdowns"]["country"] if r["level"] != "Unknown"], key=lambda r: r["bad_feedback_rate"])
    y_c = np.arange(len(c_rows))
    c_rates = [r["bad_feedback_rate"] * 100 for r in c_rows]
    c_lo = [(r["bad_feedback_rate"] - r["bad_ci_low"]) * 100 for r in c_rows]
    c_hi = [(r["bad_ci_high"] - r["bad_feedback_rate"]) * 100 for r in c_rows]
    c_cols = [PALETTE["vermilion"] if r["level"] in ("USA", "UK") else PALETTE["muted_gray"] for r in c_rows]
    ax1.barh(y_c, c_rates, xerr=[c_lo, c_hi], color=c_cols, height=0.55, capsize=3)
    ax1.set_yticks(y_c)
    ax1.set_yticklabels([f"{r['level']} (${r['gov']/1e6:.0f}M)" for r in c_rows], fontsize=9)
    ax1.set_xlabel("Bad Feedback Rate (%)", fontsize=9.5)
    ax1.set_xlim(0, 20)
    ax1.grid(axis="x", linestyle="--", alpha=0.4)
    for yi, val in zip(y_c, c_rates, strict=True):
        ax1.text(val + 0.45, yi, f"{val:.2f}%", va="center", fontsize=8.5, color=PALETTE["ink"])

    p_rows = sorted([r for r in summary["breakdowns"]["payment_method"] if r["level"] != "Unknown"], key=lambda r: r["bad_feedback_rate"])
    y_p = np.arange(len(p_rows))
    p_rates = [r["bad_feedback_rate"] * 100 for r in p_rows]
    p_lo = [(r["bad_feedback_rate"] - r["bad_ci_low"]) * 100 for r in p_rows]
    p_hi = [(r["bad_ci_high"] - r["bad_feedback_rate"]) * 100 for r in p_rows]
    p_cols = [PALETTE["vermilion"] if r["level"] == "Debit Card" else PALETTE["muted_gray"] for r in p_rows]
    ax2.barh(y_p, p_rates, xerr=[p_lo, p_hi], color=p_cols, height=0.55, capsize=3)
    ax2.set_yticks(y_p)
    ax2.set_yticklabels([f"{r['level']} (${r['gov']/1e6:.0f}M)" for r in p_rows], fontsize=9)
    ax2.set_xlabel("Bad Feedback Rate (%)", fontsize=9.5)
    ax2.set_xlim(0, 20)
    ax2.grid(axis="x", linestyle="--", alpha=0.4)
    for yi, val in zip(y_p, p_rates, strict=True):
        ax2.text(val + 0.45, yi, f"{val:.2f}%", va="center", fontsize=8.5, color=PALETTE["ink"])
    p4 = FIGURES_DIR / "04_country_and_payment_wilson_ci.png"
    fig.savefig(p4)
    plt.close(fig)
    saved.append(str(p4))

    # 5. ABC Pareto Curve & K-Means RFM Clusters (with BG/NBD Holdout Caveat)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 5.2))
    fig.subplots_adjust(top=0.80, wspace=0.28)
    _add_header(
        fig,
        "214 Class-A Products (44%) Generate 79.8% of GOV; Customer IDs Show Flat Holdout Lift",
        "Left: ABC Product Pareto (Gini = 0.514) | Right: K-Means RFM Clusters (k=2, Bootstrap ARI=0.944, BG/NBD Holdout Lift=1.00x)",
    )
    pct_skus = (np.arange(1, len(pareto_df) + 1) / len(pareto_df)) * 100
    pct_rev = pareto_df["cum_rev_share"].to_numpy() * 100
    ax1.plot(pct_skus, pct_rev, color=PALETTE["navy"], linewidth=2.5, label="Cumulative GOV %")
    ax1.plot([0, 100], [0, 100], color=PALETTE["muted_gray"], linestyle="--", linewidth=1.2, label="Equality Line")
    ax1.axhline(80, color=PALETTE["amber"], linestyle=":", linewidth=1.3)
    ax1.axvline(44.0, color=PALETTE["amber"], linestyle=":", linewidth=1.3)
    ax1.scatter([44.0], [79.84], color=PALETTE["vermilion"], s=65, zorder=5)
    ax1.annotate("Class A: 214 SKUs (44.0%)\n= $329.8M (79.8% GOV)", xy=(44.0, 79.84), xytext=(50, 58), arrowprops=dict(arrowstyle="->", color=PALETTE["vermilion"]), fontsize=8.5, fontweight="bold", color=PALETTE["vermilion"])
    ax1.set_xlabel("Cumulative % of Product-Category SKUs (n = 486)", fontsize=9.5)
    ax1.set_ylabel("Cumulative % of GOV", fontsize=9.5)
    ax1.set_xlim(0, 100)
    ax1.set_ylim(0, 103)
    ax1.grid(True, linestyle="--", alpha=0.35)
    ax1.legend(loc="lower right", frameon=False, fontsize=8.5)

    cl_rows = summary["clustering_and_regression"]["cluster_summary"]
    cl_labels = [f"{r['rfm_cluster_label']}\n({r['customers']:,} accts)" for r in cl_rows]
    cl_gov = [r["total_gov"] / 1e6 for r in cl_rows]
    cl_cols = [PALETTE["blue"], PALETTE["slate"]]
    bars_cl = ax2.bar(np.arange(len(cl_rows)), cl_gov, color=cl_cols, width=0.5)
    ax2.set_xticks(np.arange(len(cl_rows)))
    ax2.set_xticklabels(cl_labels, fontsize=9)
    ax2.set_ylabel("Historical Lifetime GOV ($M)", fontsize=9.5)
    ax2.set_ylim(0, 435)
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    for b, r in zip(bars_cl, cl_rows, strict=True):
        ax2.text(b.get_x() + b.get_width() / 2, b.get_height() + 10, f"${r['total_gov']/1e6:.1f}M\nMed LTV: ${r['median_ltv']:,.0f}", ha="center", fontsize=8.5, fontweight="bold", color=PALETTE["ink"])
    ax2.text(1.0, 260, "Out-of-Time BG/NBD Validation:\nDecile Lift = 1.00x (r = 0.001)\n-> Stationary Poisson IDs;\navoid ID-level churn promos", ha="center", fontsize=8.2, bbox=dict(boxstyle="round,pad=0.35", facecolor="#FEF2F2", edgecolor=PALETTE["vermilion"]))
    p5 = FIGURES_DIR / "05_abc_pareto_and_rfm_clusters.png"
    fig.savefig(p5)
    plt.close(fig)
    saved.append(str(p5))

    # 6. Cohort Retention Heatmap & Kaplan-Meier Survival Curve
    piv = cohort_df.pivot(index="cohort_ym", columns="month_index", values="retention_rate") * 100
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.0, 5.4), gridspec_kw={"width_ratios": [1.35, 1]})
    fig.subplots_adjust(top=0.80, wspace=0.38)
    _add_header(
        fig,
        "Monthly Repeat Retention Stabilizes at 23–26%; Repeat Timing Is Segment-Invariant",
        "Left: Monthly Active Cohort Retention (%) | Right: Kaplan-Meier Time-to-2nd-Order Survival (Log-Rank p = 0.106)",
    )
    mat = piv.to_numpy()
    im = ax1.imshow(mat, cmap="Blues", aspect="auto", vmin=0, vmax=100)
    ax1.set_xticks(np.arange(len(piv.columns)))
    ax1.set_xticklabels([f"M{int(c)}" for c in piv.columns], fontsize=8)
    ax1.set_yticks(np.arange(len(piv.index)))
    ax1.set_yticklabels(piv.index, fontsize=8)
    ax1.set_xlabel("Months Since First Purchase", fontsize=9)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            val = mat[i, j]
            if not np.isnan(val):
                txt_col = "white" if val > 55 else PALETTE["ink"]
                ax1.text(j, i, f"{val:.0f}", ha="center", va="center", fontsize=7, color=txt_col)
    fig.colorbar(im, ax=ax1, fraction=0.035, pad=0.02, label="Retention %")

    km_data = summary["survival_and_clv"]["km_curves"]
    km_cols = {"Regular": PALETTE["vermilion"], "New": PALETTE["amber"], "Premium": PALETTE["blue"]}
    for seg, curve in km_data.items():
        ax2.step(curve["time_days"], np.array(curve["survival_prob"]) * 100, where="post", label=seg, color=km_cols[seg], linewidth=2.0)
    ax2.set_xlabel("Days Since 1st Purchase", fontsize=9.5)
    ax2.set_ylabel("% Customers Not Yet Repeated", fontsize=9.5)
    ax2.set_xlim(0, 365)
    ax2.set_ylim(0, 103)
    ax2.grid(True, linestyle="--", alpha=0.35)
    ax2.legend(loc="upper right", frameon=False, fontsize=9)
    ax2.text(180, 72, "Log-Rank (Regular vs Premium):\nchi2 = 2.61, p = 0.106\n(No timing divergence)", ha="center", fontsize=8.5, bbox=dict(boxstyle="round,pad=0.3", facecolor="#F8FAFC", edgecolor=PALETTE["slate"]))
    p6 = FIGURES_DIR / "06_cohort_retention_and_km_survival.png"
    fig.savefig(p6)
    plt.close(fig)
    saved.append(str(p6))

    return saved


if __name__ == "__main__":
    paths = generate_all_charts()
    print("Generated charts:", paths)
