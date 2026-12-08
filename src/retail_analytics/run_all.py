"""Single-command end-to-end pipeline orchestrator.

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

from retail_analytics.analytics import run_analytics
from retail_analytics.charts import generate_all_charts
from retail_analytics.etl_pipeline import run_etl
from retail_analytics.generate_docs_and_reports import generate_reports


def main() -> None:
    """Execute Bronze-Silver-Gold ETL, statistical analytics, charts, and docs."""
    print("[1/4] Running Bronze -> Silver -> Gold Medallion ETL...")
    audit, gates = run_etl()
    print(f"      Silver valid rows: {audit['silver_valid_rows']:,} | Reconciliation diff: {gates['reconciliation_diff']:.6f}")

    print("[2/4] Running veteran statistical, survival, CLV & clustering engine...")
    summary = run_analytics()
    print(f"      Total GOV: ${summary['executive_kpis']['total_gov']:,.2f}")

    print("[3/4] Generating 200-DPI executive PNG figures...")
    charts = generate_all_charts()
    print(f"      Generated {len(charts)} figures.")

    print("[4/4] Generating lineage, data dictionary, and bilingual EN/VI DOCX reports...")
    docs = generate_reports()
    print(f"      Deliverables written: {list(docs.values())}")


if __name__ == "__main__":
    main()
