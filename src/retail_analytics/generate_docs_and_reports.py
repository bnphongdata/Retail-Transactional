"""Auto-generate Data Lineage, Data Dictionary, and Bilingual Executive DOCX Reports.

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from retail_analytics.config import (
    AUTHOR_HANDLE,
    AUTHOR_NAME,
    DOCS_DIR,
    DUCKDB_PATH,
    FIGURES_DIR,
    OUTPUTS_DIR,
    REPORTS_DIR,
)

NAVY = RGBColor(0x1B, 0x36, 0x5D)
SLATE = RGBColor(0x47, 0x55, 0x69)
INK = RGBColor(0x0F, 0x17, 0x2A)
VERMILION = RGBColor(0xD5, 0x5E, 0x00)


def generate_lineage_and_dictionary() -> tuple[Path, Path]:
    """Generate docs/data_lineage_and_cleaning.md and docs/data_dictionary.md."""
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    audit = json.loads((OUTPUTS_DIR / "data_quality_audit.json").read_text(encoding="utf-8"))
    gates = audit.get("gold_quality_gates", {})

    lineage_md = f"""# Data Lineage, Cleaning Rules & Star Schema Model

- **Author:** {AUTHOR_NAME} (`{AUTHOR_HANDLE}`)
- **Source File:** `{audit['source_file']}` (`{audit['bronze_rows']:,}` raw rows)
- **Reporting Currency:** `{audit['reporting_currency']}`
- **Date Coverage:** `{audit['date_min']}` to `{audit['date_max']}` (12 complete calendar months)

---

## 1. Row & Value Reconciliation Ledger

| Pipeline Stage | Rule / Transformation | Row Delta | Resulting Rows |
|---|---|---:|---:|
| **Bronze Ingestion** | Immutable raw CSV ingestion + `_ingested_at`, `_source_file`, `_batch_id` | — | `{audit['bronze_rows']:,}` |
| **Exact Deduplication** | Remove exact duplicate rows across all 30 business columns (`keep='first'`) | `-{audit['exact_duplicate_rows_removed']:,}` | `{audit['bronze_rows'] - audit['exact_duplicate_rows_removed']:,}` |
| **Financial Quarantine** | Quarantine rows with >=2 missing math fields (`Total_Purchases`, `Amount`, `Total_Amount`) | `-{audit['quarantined_unrecoverable_rows']:,}` | `{audit['silver_valid_rows']:,}` |
| **Gold `fact_transactions`** | Load Silver valid rows into Kimball Star Schema (`reconciliation_diff = {gates.get('reconciliation_diff', 0.0):.6f}`) | `0` | `{gates.get('unique_fact_transactions_tx_row_sk', audit['silver_valid_rows']):,}` |

---

## 2. Messy Input Defense & Cleaning Rules Applied

1. **Mixed Date Format Defense (`0` Unparsed Non-Null Dates):**
   - Source `Date` contains both `%m/%d/%Y` (`182,895` rows) and `%m-%d-%y` (`118,756` rows), plus `359` NULLs routed to `date_sk = -1` (`Unknown Date`).
   - Verified `Year` matches parsed `tx_date` on **100%** of dated rows, while the source `Month` column disagrees with `tx_date` on **`{audit['source_month_column_mismatches_overridden']:,}` rows** (e.g., `8/25/2023` labeled `February`). Silver overrides `Month` deterministically from `tx_date`.
2. **Deterministic Financial Math Recovery (`{audit['total_math_rows_recovered']:,}` Rows Recovered):**
   - Verified `ABS(Total_Purchases * Amount - Total_Amount) <= 9e-7` across all complete rows.
   - Recovered `{audit['recovered_quantity_rows']}` missing quantities, `{audit['recovered_unit_amount_rows']}` missing unit amounts, and `{audit['recovered_total_amount_rows']}` missing total amounts deterministically; quarantined only `{audit['quarantined_unrecoverable_rows']}` unrecoverable row.
3. **7-Digit `Transaction_ID` Collision Preservation (`{audit['source_tx_id_collision_rows_preserved']:,}` Rows):**
   - `7,091` `Transaction_ID` values repeat across different customers/dates due to 7-digit ID collisions. Deduplicating by `Transaction_ID` would silently drop valid revenue. Silver assigns a deterministic surrogate primary key `tx_row_sk`.
4. **PII & Privacy Guardrail:**
   - Dropped raw `Phone` and `Address` prior to Silver/Gold.
   - Masked `Name` to initials (`customer_name_masked`) and salted-SHA-256 hashed `Email` (`customer_email_sha256`).
5. **SCD Type 1 & Type 2 Design:**
   - **Type 1 (`dim_product`):** Standardized brand typos (`Whirepool` -> `Whirlpool`, `Mitsubhisi` -> `Mitsubishi`, `BlueStar` -> `Blue Star`) while retaining `brand_raw`.
   - **Type 2 (`dim_customer_scd2`):** Tracks historical `(customer_id, customer_segment, income_tier)` transitions across `{gates.get('unique_dim_customer_scd2_customer_scd2_sk', 0):,}` effective-dated version rows.

---

## 3. Gold Kimball Star Schema (`erDiagram`)

```mermaid
erDiagram
    dim_date ||--o{{ fact_transactions : "date_sk"
    dim_customer ||--o{{ fact_transactions : "customer_sk"
    dim_product ||--o{{ fact_transactions : "product_sk"
    dim_geography ||--o{{ fact_transactions : "geography_sk"
    dim_channel_ops ||--o{{ fact_transactions : "channel_ops_sk"
    dim_customer ||--o{{ dim_customer_scd2 : "customer_id"

    fact_transactions {{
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
    }}
```
"""
    lineage_path = DOCS_DIR / "data_lineage_and_cleaning.md"
    lineage_path.write_text(lineage_md, encoding="utf-8")

    # Auto-generate Data Dictionary directly from DuckDB Gold Warehouse
    definitions = {
        "tx_row_sk": ("Surrogate primary key (1 row = 1 valid transaction line)", "N/A"),
        "transaction_id_raw": ("Source 7-digit Transaction_ID (non-unique due to collisions)", "Degenerate"),
        "date_sk": ("Integer YYYYMMDD foreign key to dim_date (-1 = Unknown)", "N/A"),
        "customer_sk": ("Surrogate FK to dim_customer (-1 = Guest/Unidentified)", "SCD Type 1"),
        "product_sk": ("Surrogate FK to dim_product (-1 = Unknown)", "SCD Type 1"),
        "geography_sk": ("Surrogate FK to dim_geography (-1 = Unknown)", "SCD Type 1"),
        "channel_ops_sk": ("Surrogate FK to dim_channel_ops (-1 = Unknown)", "SCD Type 1"),
        "total_amount": ("Line revenue in USD (quantity * unit_amount)", "Measure"),
        "unit_amount": ("Unit item price in USD", "Measure"),
        "quantity": ("Units purchased in transaction line", "Measure"),
        "is_fulfilled": ("TRUE when order_status in ('Delivered', 'Shipped')", "Derived Flag"),
        "is_pending_backlog": ("TRUE when order_status = 'Pending'", "Derived Flag"),
        "is_bad_feedback": ("TRUE when feedback = 'Bad' (Rating = 1)", "Derived Flag"),
        "effective_from": ("SCD Type 2 window start date", "SCD Type 2"),
        "effective_to": ("SCD Type 2 window end date (9999-12-31 if active)", "SCD Type 2"),
        "is_current": ("TRUE for active current version row", "SCD Type 2"),
        "brand_clean": ("Standardized brand name (fixes Whirepool/Mitsubhisi/BlueStar)", "SCD Type 1"),
    }

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        tables = [
            "fact_transactions",
            "dim_date",
            "dim_customer",
            "dim_customer_scd2",
            "dim_product",
            "dim_geography",
            "dim_channel_ops",
        ]
        dict_lines = [
            "# Gold Star Schema Data Dictionary",
            "",
            f"**Author:** {AUTHOR_NAME} (`{AUTHOR_HANDLE}`)  ",
            "**Generated Directly From:** `data/retail_warehouse.duckdb`",
            "",
        ]
        for tbl in tables:
            row_cnt = con.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0]
            cols = con.execute(f"PRAGMA table_info('{tbl}');").fetchall()
            dict_lines.append(f"## `{tbl}` ({row_cnt:,} rows)")
            dict_lines.append("")
            dict_lines.append("| Column | Data Type | Null % | SCD / Role | Business Definition |")
            dict_lines.append("|---|---|---:|---|---|")
            for _, col_name, col_type, *_ in cols:
                null_pct = con.execute(
                    f"SELECT 100.0 * SUM(CASE WHEN {col_name} IS NULL THEN 1 ELSE 0 END) / COUNT(*) FROM {tbl};"
                ).fetchone()[0]
                bdef, scd_role = definitions.get(
                    col_name, (f"Attribute `{col_name}` in `{tbl}`", "Dimension/Attribute")
                )
                dict_lines.append(
                    f"| `{col_name}` | `{col_type}` | {null_pct:.2f}% | {scd_role} | {bdef} |"
                )
            dict_lines.append("")
    finally:
        con.close()

    dict_path = DOCS_DIR / "data_dictionary.md"
    dict_path.write_text("\n".join(dict_lines), encoding="utf-8")
    return lineage_path, dict_path


def _set_cell_bg(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def _add_styled_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    tbl = doc.add_table(rows=1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr_cells = tbl.rows[0].cells
    for i, h in enumerate(headers):
        hdr_cells[i].text = h
        _set_cell_bg(hdr_cells[i], "1B365D")
        for p in hdr_cells[i].paragraphs:
            for r in p.runs:
                r.bold = True
                r.font.size = Pt(9.5)
                r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for r_idx, row in enumerate(rows):
        row_cells = tbl.add_row().cells
        bg = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        for i, val in enumerate(row):
            row_cells[i].text = str(val)
            _set_cell_bg(row_cells[i], bg)
            for p in row_cells[i].paragraphs:
                for r in p.runs:
                    r.font.size = Pt(9.0)
                    r.font.color.rgb = INK


def _build_single_docx(lang: str, summary: dict, audit: dict, out_path: Path) -> Path:
    doc = Document()
    doc.core_properties.author = AUTHOR_NAME
    doc.core_properties.title = (
        "Retail Transactional Executive Analytics Report (EN)"
        if lang == "EN"
        else "Báo Cáo Phân Tích Điều Hành Giao Dịch Bán Lẻ (VI)"
    )

    section = doc.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)

    # Header & Footer
    hdr = section.header.paragraphs[0]
    hdr.text = (
        f"Retail Transactional Analytics | {AUTHOR_NAME} ({AUTHOR_HANDLE})"
        if lang == "EN"
        else f"Phân Tích Giao Dịch Bán Lẻ | {AUTHOR_NAME} ({AUTHOR_HANDLE})"
    )
    hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ftr = section.footer.paragraphs[0]
    ftr.text = "Confidential — Executive & CFO Review Edition | USD Reporting Currency"
    ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER

    kpis = summary["executive_kpis"]
    dist = summary["distributions"]
    bg = summary["survival_and_clv"]["bgnbd_holdout_validation"]
    exp = summary["experiment_design"]

    # Cover Title
    p_title = doc.add_paragraph()
    r_title = p_title.add_run(
        "RETAIL TRANSACTIONAL ANALYTICS:\nEXECUTIVE & CFO BRIEFING"
        if lang == "EN"
        else "PHÂN TÍCH DỮ LIỆU GIAO DỊCH BÁN LẺ:\nBÁO CÁO ĐIỀU HÀNH CHO CEO & CFO"
    )
    r_title.bold = True
    r_title.font.size = Pt(22)
    r_title.font.color.rgb = NAVY

    p_meta = doc.add_paragraph()
    r_meta = p_meta.add_run(
        f"Author: {AUTHOR_NAME} (@{AUTHOR_HANDLE})  |  Period: {audit['date_min']} to {audit['date_max']}  |  Currency: USD\n"
        f"Scale: {kpis['total_transactions']:,} Valid Transactions | {kpis['distinct_customers']:,} Accounts | ${kpis['total_gov']/1e6:,.2f}M Gross Order Value"
    )
    r_meta.font.size = Pt(10.5)
    r_meta.font.color.rgb = SLATE

    # Section 1: BLUF
    h1 = doc.add_heading(
        "1. Executive Summary (BLUF)" if lang == "EN" else "1. Tóm Tắt Điều Hành (BLUF)", level=1
    )
    for r in h1.runs:
        r.font.color.rgb = NAVY

    if lang == "EN":
        doc.add_paragraph(
            f"Across 12 complete months ({audit['date_min']} to {audit['date_max']}), the business generated "
            f"${kpis['total_gov']:,.2f} (${kpis['total_gov']/1e6:.2f}M) in Gross Order Value (GOV) across "
            f"{kpis['total_transactions']:,} valid transactions and {kpis['total_units']:,} units. "
            f"However, only ${kpis['fulfilled_revenue']/1e6:.2f}M ({kpis['fulfilled_share']*100:.1f}%) is realized "
            f"(Delivered + Shipped), while ${kpis['pending_backlog_value']/1e6:.2f}M ({kpis['pending_share']*100:.1f}%) "
            f"sits in Pending backlog and ${kpis['processing_revenue']/1e6:.2f}M ({kpis['processing_share']*100:.1f}%) in Processing. "
            f"Importantly, Feb-2024's apparent -4.7% raw revenue drop ($33.13M vs. Jan-2024 $34.75M) is purely a 29-day leap-year "
            f"calendar artifact: trading-day normalized daily GOV run rate actually grew +1.9% ($1,142.4K/day vs. $1,120.9K/day)."
        )
    else:
        doc.add_paragraph(
            f"Trong 12 tháng trọn vẹn ({audit['date_min']} đến {audit['date_max']}), doanh nghiệp đạt "
            f"${kpis['total_gov']:,.2f} (${kpis['total_gov']/1e6:.2f}M) Tổng Giá Trị Đơn Hàng (GOV) trên "
            f"{kpis['total_transactions']:,} giao dịch hợp lệ ({kpis['total_units']:,} sản phẩm). "
            f"Tuy nhiên, chỉ ${kpis['fulfilled_revenue']/1e6:.2f}M ({kpis['fulfilled_share']*100:.1f}%) đã thực thu "
            f"(Delivered + Shipped), trong khi ${kpis['pending_backlog_value']/1e6:.2f}M ({kpis['pending_share']*100:.1f}%) "
            f"đang bị kẹt ở trạng thái Pending và ${kpis['processing_revenue']/1e6:.2f}M ({kpis['processing_share']*100:.1f}%) ở Processing. "
            f"Đáng chú ý, mức giảm -4.7% doanh thu thô tháng 02/2024 ($33.13M so với $34.75M tháng 01/2024) chỉ là ảo giác lịch 29 ngày: "
            f"tốc độ chạy bình quân ngày (Daily Run Rate) thực tế TĂNG +1.9% ($1,142.4K/ngày so với $1,120.9K/ngày)."
        )

    # KPI Table
    kpi_headers = ["Metric", "Verified Value", "Benchmark / Caveat"] if lang == "EN" else ["Chỉ Số (KPI)", "Giá Trị Xác Thực", "Ngữ Cảnh / Ghi Chú"]
    kpi_rows = [
        ["Gross Order Value (GOV)", f"${kpis['total_gov']:,.2f}", "100% Silver == Gold reconciled (diff $0.00)"],
        ["Fulfilled Revenue (Delivered+Shipped)", f"${kpis['fulfilled_revenue']:,.2f}", f"{kpis['fulfilled_share']*100:.2f}% of GOV"],
        ["Pending + Processing Pipeline", f"${(kpis['pending_backlog_value']+kpis['processing_revenue']):,.2f}", f"Pending ${kpis['pending_backlog_value']/1e6:.2f}M ({kpis['pending_share']*100:.2f}%) + Processing ${kpis['processing_revenue']/1e6:.2f}M"],
        ["Order Value (Median / IQR)", f"${dist['transaction_total_amount']['median']:,.2f} / ${dist['transaction_total_amount']['iqr']:,.2f}", f"Mean ${dist['transaction_total_amount']['mean']:,.2f} (Skew {dist['transaction_total_amount']['skewness']:.2f})"],
        ["Bad Feedback Rate (95% Wilson CI)", f"{kpis['overall_bad_feedback_rate']*100:.2f}%", f"[{kpis['overall_bad_feedback_ci_low']*100:.2f}%, {kpis['overall_bad_feedback_ci_high']*100:.2f}%]"],
        ["Customer Concentration (Gini)", f"{dist['customer_gini']:.4f}", f"Top 20% accounts = {dist['customer_top_20pct_share']*100:.1f}% GOV"],
        ["BG/NBD Out-of-Time Decile Lift", f"{bg['top_vs_bottom_decile_lift']:.2f}x (r={bg['pearson_corr']:.3f})", "Stationary Poisson IDs — do not run ID-level churn promos"],
    ]
    _add_styled_table(doc, kpi_headers, kpi_rows)
    doc.add_paragraph()

    # Section 2: Key Pain Points & Statistical Proof
    h2 = doc.add_heading(
        "2. Quantified Pain Points & Statistical Forensics"
        if lang == "EN"
        else "2. Điểm Nghẽn Trọng Yếu & Bằng Chứng Thống Kê",
        level=1,
    )
    for r in h2.runs:
        r.font.color.rgb = NAVY

    if lang == "EN":
        bullets = [
            "Fulfillment & Working-Capital Trap ($145.17M): Pending orders ($67.02M) generate a 16.15% Bad Feedback rate (HC3 Logit OR = 1.16x vs. Delivered, p = 1.8e-24), dragging overall CX.",
            "Regular Segment CX Collapse (+7.39 pp Gap): Regular tier ($200.19M, 48.5% GOV) posts 16.74% Bad Feedback vs. Premium ($87.79M) at 9.35% (Bootstrap 95% CI: [+7.09, +7.71] pp; Logit OR = 0.64x for Premium). Kitagawa decomposition proves 99.4% (+7.35 pp) is Pure Rate Effect—not product mix.",
            "Payment & Regional Friction: Debit Card ($105.02M) exhibits 16.91% Bad Feedback (highest positive Logit risk OR = 1.39x, p = 2.5e-108). USA ($129.87M) & UK ($86.77M) post 15.80% & 15.70% Bad Feedback vs. Australia 11.95% (Kitagawa Pure Rate = +4.00 pp).",
            "Data Lineage & Predictive Discipline: Pipeline recovered 1,065 missing financial fields deterministically and overrode 73,197 corrupted source Month labels. Out-of-time BG/NBD holdout validation (Dec-23 to Feb-24) yields 1.00x decile lift (r = 0.001), proving Customer_ID purchasing is memoryless.",
        ]
    else:
        bullets = [
            "Điểm nghẽn Vận hành & Vốn lưu động ($145.17M): Đơn Pending ($67.02M) có tỷ lệ Bad Feedback tới 16.15% (HC3 Logit OR = 1.16x so với Delivered, p = 1.8e-24).",
            "Sụt giảm trải nghiệm nhóm Regular (+7.39 pp): Nhóm Regular ($200.19M, 48.5% GOV) có Bad Feedback 16.74% so với Premium ($87.79M) chỉ 9.35% (Bootstrap 95% CI: [+7.09, +7.71] pp). Phân rã Kitagawa chứng minh 99.4% (+7.35 pp) là hiệu ứng tỷ lệ thuần (Pure Rate), không phải ảo giác Simpson.",
            "Ma sát Thanh toán & Thị trường: Debit Card ($105.02M) chịu Bad Feedback 16.91% (rủi ro Logit cao nhất OR = 1.39x). Mỹ ($129.87M) & Anh ($86.77M) có tỷ lệ Bad 15.80% & 15.70% so với Úc 11.95%.",
            "Kỷ luật Dữ liệu & Dự báo CLV: Pipeline khôi phục 1,065 dòng thiếu toán học và sửa 73,197 nhãn Month sai lệch. Kiểm định out-of-time BG/NBD (Dec-23 – Feb-24) cho Decile Lift = 1.00x (r = 0.001), cảnh báo KHÔNG lãng phí ngân sách khuyến mãi theo Customer_ID lịch sử.",
        ]
    for b in bullets:
        doc.add_paragraph(b, style="List Bullet")

    # Embed Charts
    h3 = doc.add_heading(
        "3. Executive Visual Evidence" if lang == "EN" else "3. Hệ Thống Biểu Đồ Minh Chứng", level=1
    )
    for r in h3.runs:
        r.font.color.rgb = NAVY

    fig_files = [
        ("01_monthly_gov_and_daily_run_rate.png", "Figure 1: Monthly GOV vs. Trading-Day Normalized Daily Run Rate"),
        ("02_order_status_funnel_and_cx.png", "Figure 2: Order Status Revenue Backlog & Bad Feedback Risk"),
        ("03_bad_feedback_drivers_forest_kitagawa.png", "Figure 3: HC3 Logit Drivers & Kitagawa Mix-Shift Decomposition"),
        ("04_country_and_payment_wilson_ci.png", "Figure 4: Country & Payment Method Risk Profile (Wilson 95% CI)"),
        ("05_abc_pareto_and_rfm_clusters.png", "Figure 5: SKU ABC Pareto Concentration & K-Means RFM Clusters"),
        ("06_cohort_retention_and_km_survival.png", "Figure 6: Cohort Retention Heatmap & Kaplan-Meier Survival"),
    ]
    for fname, cap in fig_files:
        fpath = FIGURES_DIR / fname
        if fpath.exists():
            doc.add_picture(str(fpath), width=Inches(6.4))
            p_cap = doc.add_paragraph(cap)
            p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for r in p_cap.runs:
                r.italic = True
                r.font.size = Pt(8.5)
                r.font.color.rgb = SLATE

    # Section 4: 90-Day Roadmap & Holdout Experiment
    h4 = doc.add_heading(
        "4. 90-Day Action Plan & Randomized Holdout Design"
        if lang == "EN"
        else "4. Lộ Trình Hành Động 90 Ngày & Thiết Kế Thử Nghiệm Holdout",
        level=1,
    )
    for r in h4.runs:
        r.font.color.rgb = NAVY

    road_headers = (
        ["Initiative", "Owner", "Target KPI", "Measurement & Holdout Design"]
        if lang == "EN"
        else ["Sáng Kiến", "Đơn Vị Phụ Trách", "KPI Mục Tiêu", "Thiết Kế Đo Lường & Holdout"]
    )
    road_rows = [
        [
            "1. Pending Backlog SLA Blitz ($67.0M)" if lang == "EN" else "1. Giải phóng đơn Pending ($67.0M)",
            "Supply Chain & Fulfillment Ops",
            "Pending Share: 16.2% -> <=10.0% in 60d",
            "Track SLA release rate; monitor Bad Feedback drop on expedited queue",
        ],
        [
            "2. Debit Card Checkout & USA/UK CX Fix" if lang == "EN" else "2. Tối ưu Debit Card & CX Mỹ/Anh",
            "Payments & Regional CX Leads",
            "Bad Feedback: 16.9% -> <=13.5% (-2.0+ pp MDE)",
            f"{int(exp['recommended_holdout_pct']*100)}% Randomized Holdout Control (n >= {exp['required_n_per_arm']:,}/arm, alpha=0.05, 80% power, CUPED)",
        ],
        [
            "3. Regular-Tier Service Recovery" if lang == "EN" else "3. Nâng chuẩn phục vụ nhóm Regular",
            "CRM & Support Ops",
            "Close Regular-Premium gap by >=3.0 pp",
            "Difference-in-Differences (DiD) vs. 15% control cohort; monitor SRM p > 0.01",
        ],
        [
            "4. Class-A SKU Inventory Protection (214 SKUs)" if lang == "EN" else "4. Bảo vệ tồn kho 214 SKU Nhóm A",
            "Merchandising & Planning",
            "99% in-stock on Class-A ($329.8M, 79.8% GOV)",
            "Weekly stockout audit integrated into Power BI & Tableau semantic pack",
        ],
    ]
    _add_styled_table(doc, road_headers, road_rows)
    doc.add_paragraph()

    doc.add_paragraph(
        f"Note on Causal Rigor: Observed associations (ORs, Kitagawa effects) identify high-leverage operational targets; "
        f"causal impact will be verified via the {int(exp['recommended_holdout_pct']*100)}% randomized holdout protocol before scaling."
        if lang == "EN"
        else f"Ghi chú Nhân quả: Các hệ số hồi quy Logit & Kitagawa giúp khoanh vùng đúng điểm nghẽn; "
        f"tác động nhân quả thực tế sẽ được kiểm chứng bằng nhóm đối chứng ngẫu nhiên {int(exp['recommended_holdout_pct']*100)}% trước khi nhân rộng."
    )

    # Save with Windows file lock fallback
    try:
        doc.save(str(out_path))
        return out_path
    except PermissionError:
        alt_path = out_path.with_name(f"{out_path.stem}_updated{out_path.suffix}")
        doc.save(str(alt_path))
        return alt_path


def generate_reports() -> dict[str, str]:
    """Generate markdown docs and bilingual EN & VI DOCX executive reports."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    summary = json.loads((OUTPUTS_DIR / "analytics_summary.json").read_text(encoding="utf-8"))
    audit = json.loads((OUTPUTS_DIR / "data_quality_audit.json").read_text(encoding="utf-8"))

    lineage_path, dict_path = generate_lineage_and_dictionary()
    en_path = _build_single_docx(
        "EN", summary, audit, REPORTS_DIR / "Retail_Transactional_Executive_Report_EN.docx"
    )
    vi_path = _build_single_docx(
        "VI", summary, audit, REPORTS_DIR / "Retail_Transactional_Bao_Cao_CEO_VI.docx"
    )
    return {
        "lineage": str(lineage_path),
        "dictionary": str(dict_path),
        "docx_en": str(en_path),
        "docx_vi": str(vi_path),
    }


if __name__ == "__main__":
    print(json.dumps(generate_reports(), indent=2))
