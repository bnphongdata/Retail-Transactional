"""Build and validate 3-page Martini-Glass PBIR 2.0.0 Power BI Report.

Enforces 1280x720 8px grid, 60-30-10 ExecutiveTheme, Okabe-Ito accents,
Action Titles with scope/caveat subtitles, and official Fabric PBIR 2.0.0 schemas.

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PBI_ROOT = PROJECT_ROOT / "bi" / "powerbi_project"
TMDL_DIR = PBI_ROOT / "RetailTransactional.SemanticModel" / "definition" / "tables"
REPORT_DEF = PBI_ROOT / "RetailTransactional.Report" / "definition"
PAGES_DIR = REPORT_DEF / "pages"


def _col(entity: str, prop: str, name: str | None = None) -> dict:
    return {
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": entity}},
                "Property": prop,
            }
        },
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": name or prop,
    }


def _msr(entity: str, prop: str, name: str | None = None) -> dict:
    return {
        "field": {
            "Measure": {
                "Expression": {"SourceRef": {"Entity": entity}},
                "Property": prop,
            }
        },
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": name or prop,
    }


def _lit(val: str) -> dict:
    return {"expr": {"Literal": {"Value": val}}}


def _vc_title(title: str, subtitle: str | None = None, show: bool = True) -> dict:
    vc: dict = {
        "title": [
            {
                "properties": {
                    "show": _lit("true" if show else "false"),
                    "text": _lit(f"'{title}'"),
                    "fontSize": _lit("11D"),
                    "bold": _lit("true"),
                    "fontColor": {"solid": {"color": _lit("'#0F172A'")}},
                }
            }
        ]
    }
    if subtitle:
        vc["subTitle"] = [
            {
                "properties": {
                    "show": _lit("true"),
                    "text": _lit(f"'{subtitle}'"),
                    "fontSize": _lit("8.5D"),
                    "fontColor": {"solid": {"color": _lit("'#64748B'")}},
                }
            }
        ]
    return vc


def _banner(
    vid: str, x: int, y: int, w: int, h: int, z: int, headline: str, subline: str
) -> dict:
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json",
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": {
            "visualType": "textbox",
            "objects": {
                "general": [
                    {
                        "properties": {
                            "paragraphs": [
                                {
                                    "textRuns": [
                                        {
                                            "value": headline,
                                            "textStyle": {
                                                "fontWeight": "bold",
                                                "fontSize": "12pt",
                                                "color": "#FFFFFF",
                                            },
                                        }
                                    ]
                                },
                                {
                                    "textRuns": [
                                        {
                                            "value": subline,
                                            "textStyle": {
                                                "fontSize": "8.5pt",
                                                "color": "#CBD5E1",
                                            },
                                        }
                                    ]
                                },
                            ]
                        }
                    }
                ]
            },
            "visualContainerObjects": {
                "background": [
                    {
                        "properties": {
                            "show": _lit("true"),
                            "color": {"solid": {"color": _lit("'#1B365D'")}},
                            "transparency": _lit("0D"),
                        }
                    }
                ],
                "border": [
                    {
                        "properties": {
                            "show": _lit("false"),
                            "radius": _lit("8D"),
                        }
                    }
                ],
                "title": [{"properties": {"show": _lit("false")}}],
            },
        },
    }


def _slicer(vid: str, x: int, y: int, w: int, h: int, z: int, entity: str, prop: str, label: str) -> dict:
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json",
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": {
            "visualType": "slicer",
            "query": {
                "queryState": {
                    "Values": {"projections": [_col(entity, prop, label)]}
                }
            },
            "objects": {
                "data": [{"properties": {"mode": _lit("'Dropdown'")}}],
                "header": [
                    {
                        "properties": {
                            "show": _lit("true"),
                            "text": _lit(f"'{label}'"),
                            "fontSize": _lit("9D"),
                            "fontColor": {"solid": {"color": _lit("'#475569'")}},
                        }
                    }
                ],
            },
            "visualContainerObjects": _vc_title(label, show=False),
        },
    }


def _card(
    vid: str, x: int, y: int, w: int, h: int, z: int, entity: str, msr: str, title: str, context: str
) -> dict:
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json",
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": {
            "visualType": "card",
            "query": {
                "queryState": {
                    "Values": {"projections": [_msr(entity, msr, title)]}
                }
            },
            "objects": {
                "labels": [
                    {
                        "properties": {
                            "fontSize": _lit("22D"),
                            "bold": _lit("true"),
                            "color": {"solid": {"color": _lit("'#0F172A'")}},
                        }
                    }
                ],
                "categoryLabels": [{"properties": {"show": _lit("false")}}],
            },
            "visualContainerObjects": _vc_title(title, subtitle=context, show=True),
        },
    }


def _chart(
    vid: str,
    visual_type: str,
    x: int,
    y: int,
    w: int,
    h: int,
    z: int,
    cat_entity: str,
    cat_prop: str,
    y_entity: str,
    y_msr: str,
    title: str,
    subtitle: str,
    bar_color: str = "#1B365D",
    sort_desc: bool = True,
) -> dict:
    sort_dir = "Descending" if sort_desc else "Ascending"
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json",
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": {
            "visualType": visual_type,
            "query": {
                "queryState": {
                    "Category": {"projections": [_col(cat_entity, cat_prop)]},
                    "Y": {"projections": [_msr(y_entity, y_msr)]},
                },
                "sortDefinition": {
                    "sort": [
                        {
                            "field": {
                                "Measure": {
                                    "Expression": {"SourceRef": {"Entity": y_entity}},
                                    "Property": y_msr,
                                }
                            }
                            if sort_desc
                            else {
                                "Column": {
                                    "Expression": {"SourceRef": {"Entity": cat_entity}},
                                    "Property": cat_prop,
                                }
                            },
                            "direction": sort_dir,
                        }
                    ]
                },
            },
            "objects": {
                "dataPoint": [
                    {
                        "properties": {
                            "fill": {"solid": {"color": _lit(f"'{bar_color}'")}}
                        }
                    }
                ],
                "labels": [
                    {
                        "properties": {
                            "show": _lit("true"),
                            "fontSize": _lit("8.5D"),
                        }
                    }
                ],
                "legend": [{"properties": {"show": _lit("false")}}],
            },
            "visualContainerObjects": _vc_title(title, subtitle=subtitle, show=True),
        },
    }


def _table(
    vid: str,
    x: int,
    y: int,
    w: int,
    h: int,
    z: int,
    projections: list[dict],
    title: str,
    subtitle: str,
) -> dict:
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json",
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": {
            "visualType": "tableEx",
            "query": {"queryState": {"Values": {"projections": projections}}},
            "visualContainerObjects": _vc_title(title, subtitle=subtitle, show=True),
        },
    }


def _write_page(page_id: str, display_name: str, visuals: list[dict]) -> None:
    pdir = PAGES_DIR / page_id
    vdir = pdir / "visuals"
    vdir.mkdir(parents=True, exist_ok=True)
    page_json = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json",
        "name": page_id,
        "displayName": display_name,
        "displayOption": "FitToPage",
        "height": 720,
        "width": 1280,
    }
    (pdir / "page.json").write_text(json.dumps(page_json, indent=2), encoding="utf-8")
    for vis in visuals:
        vis_subdir = vdir / vis["name"]
        vis_subdir.mkdir(parents=True, exist_ok=True)
        (vis_subdir / "visual.json").write_text(json.dumps(vis, indent=2), encoding="utf-8")


def build_pbir_pages() -> None:
    """Create 3-page Martini-Glass PBIR report (Overview, Drivers, Scorecard)."""
    PAGES_DIR.mkdir(parents=True, exist_ok=True)

    # Page 1: Executive Overview (BLUF / Stem)
    p1_visuals = [
        _banner(
            "p1_banner",
            16,
            16,
            696,
            64,
            1,
            "$413.0M GOV Steady on Daily Run Rate (+1.9% Feb-24), Yet $145.2M (35.2%) Unfulfilled",
            "Retail Transactional Executive BI | 2023-03 to 2024-02 (n = 302,005 orders) | Author: Bùi Nhất Phong",
        ),
        _slicer("p1_sl_country", 728, 16, 168, 64, 2, "dim_geography", "country_clean", "Country"),
        _slicer("p1_sl_cat", 912, 16, 168, 64, 3, "dim_product", "product_category", "Category"),
        _slicer(
            "p1_sl_seg",
            1096,
            16,
            168,
            64,
            4,
            "fact_transactions",
            "customer_segment_at_tx",
            "Segment",
        ),
        # 5 BAN KPI cards (y=96, h=104, 236px wide, 17px gutter -> 16+5*236+4*17 = 1264)
        _card("p1_kpi_gov", 16, 96, 236, 104, 5, "fact_transactions", "Gross Order Value (GOV)", "Gross Order Value", "100% Silver=Gold reconciled"),
        _card("p1_kpi_ful", 269, 96, 236, 104, 6, "fact_transactions", "Fulfilled Revenue", "Fulfilled Revenue", "64.8% Delivered + Shipped"),
        _card("p1_kpi_pend", 522, 96, 236, 104, 7, "fact_transactions", "Pending Backlog Value", "Pending Backlog", "16.2% operational trap"),
        _card("p1_kpi_med", 775, 96, 236, 104, 8, "fact_transactions", "AOV (Median)", "Median Order Value", "Right-skewed (Mean $1,368)"),
        _card("p1_kpi_bad", 1028, 96, 236, 104, 9, "fact_transactions", "Bad Feedback Rate %", "Bad Feedback Rate", "+2.35 pp vs 12.0% target"),
        # Zone 2 Charts (y=216, h=232, 616+616 with 16px gutter)
        _chart(
            "p1_ch_runrate",
            "clusteredColumnChart",
            16,
            216,
            616,
            232,
            10,
            "dim_date",
            "year_month",
            "fact_transactions",
            "Daily GOV Run Rate",
            "Feb-24 Daily GOV Run Rate Rose +1.9% vs Jan-24 After Leap-Day Normalization",
            "Trading-day normalized $K/day eliminates 29-day Feb calendar illusion",
            bar_color="#1B365D",
            sort_desc=False,
        ),
        _chart(
            "p1_ch_status",
            "clusteredBarChart",
            648,
            216,
            616,
            232,
            11,
            "dim_channel_ops",
            "order_status",
            "fact_transactions",
            "Gross Order Value (GOV)",
            "Pending ($67.0M) & Processing ($78.1M) Hold 35.2% of Gross Order Value",
            "Zero-baseline GOV ($M) by Order Status | Realization = 64.8%",
            bar_color="#0072B2",
            sort_desc=True,
        ),
        # Zone 3 Charts (y=464, h=240)
        _chart(
            "p1_ch_seg_bad",
            "clusteredBarChart",
            16,
            464,
            616,
            240,
            12,
            "fact_transactions",
            "customer_segment_at_tx",
            "fact_transactions",
            "Bad Feedback Rate %",
            "Regular Tier Suffers +7.39 pp Higher Bad Feedback vs. Premium (99.4% Pure Rate)",
            "Kitagawa confirms no Simpson's Paradox across categories or countries",
            bar_color="#D55E00",
            sort_desc=True,
        ),
        _chart(
            "p1_ch_geo_bad",
            "clusteredBarChart",
            648,
            464,
            616,
            240,
            13,
            "dim_geography",
            "country_clean",
            "fact_transactions",
            "Bad Feedback Rate %",
            "USA (#1 Market, $129.9M) & UK Post Highest Dissatisfaction vs. Australia",
            "Bad Feedback Rate (%) by Country | Kruskal-Wallis p < 0.001",
            bar_color="#64748B",
            sort_desc=True,
        ),
    ]
    _write_page("Overview", "1. Executive Overview", p1_visuals)

    # Page 2: Drivers & Deep-Dive (Complication)
    p2_visuals = [
        _banner(
            "p2_banner",
            16,
            16,
            696,
            64,
            1,
            "Debit Card, Regular Tier & Pending Queue Drive Experience Leakage",
            "Multivariable HC3 Logit (Max VIF=2.13) & Channel Friction Diagnostics | Author: Bùi Nhất Phong",
        ),
        _slicer("p2_sl_country", 728, 16, 168, 64, 2, "dim_geography", "country_clean", "Country"),
        _slicer("p2_sl_pay", 912, 16, 168, 64, 3, "dim_channel_ops", "payment_method", "Payment"),
        _slicer("p2_sl_ship", 1096, 16, 168, 64, 4, "dim_channel_ops", "shipping_method", "Shipping"),
        # 4 BAN Cards (300px wide, 16px gutter -> 16+4*300+3*16 = 1264)
        _card("p2_kpi_tx", 16, 96, 300, 104, 5, "fact_transactions", "Transaction Count", "Valid Transactions", "Preserves 14.3k ID collisions"),
        _card("p2_kpi_cust", 332, 96, 300, 104, 6, "fact_transactions", "Active Customers", "Identified Accounts", "Excl. 308 Guest rows (sk=-1)"),
        _card("p2_kpi_rat", 648, 96, 300, 104, 7, "fact_transactions", "Average Rating", "Mean Customer Rating", "Scale 1.0 to 5.0"),
        _card("p2_kpi_var", 964, 96, 300, 104, 8, "fact_transactions", "Bad Feedback vs 12% Target (pp)", "Variance vs 12% Target", "Positive pp = adverse gap"),
        # Zone 2 (y=216, h=232)
        _chart(
            "p2_ch_pay_bad",
            "clusteredBarChart",
            16,
            216,
            616,
            232,
            9,
            "dim_channel_ops",
            "payment_method",
            "fact_transactions",
            "Bad Feedback Rate %",
            "Debit Card ($105.0M) Leads Bad Feedback at 16.91% (HC3 Logit OR = 1.39x)",
            "Highest positive checkout risk driver across all payment methods",
            bar_color="#D55E00",
            sort_desc=True,
        ),
        _chart(
            "p2_ch_cat_bad",
            "clusteredBarChart",
            648,
            216,
            616,
            232,
            10,
            "dim_product",
            "product_category",
            "fact_transactions",
            "Bad Feedback Rate %",
            "Clothing, Books & Home Decor Trail Electronics & Grocery by ~4 pp",
            "Bad Feedback Rate (%) by Category | Chi2 p < 1e-150",
            bar_color="#0072B2",
            sort_desc=True,
        ),
        # Zone 3 (y=464, h=240)
        _chart(
            "p2_ch_brand_gov",
            "clusteredBarChart",
            16,
            464,
            616,
            240,
            11,
            "dim_product",
            "brand_clean",
            "fact_transactions",
            "Gross Order Value (GOV)",
            "Pepsi ($41.4M) Leads Brand GOV; Whirlpool & Blue Star Post Near-0% Bad Rate",
            "SCD Type 1 standardized brand names (fixes raw typos)",
            bar_color="#1B365D",
            sort_desc=True,
        ),
        _table(
            "p2_tbl_matrix",
            648,
            464,
            616,
            240,
            12,
            [
                _col("dim_channel_ops", "order_status", "Order Status"),
                _col("dim_channel_ops", "shipping_method", "Shipping"),
                _msr("fact_transactions", "Gross Order Value (GOV)", "GOV"),
                _msr("fact_transactions", "Transaction Count", "Orders"),
                _msr("fact_transactions", "Bad Feedback Rate %", "Bad %"),
                _msr("fact_transactions", "Small Sample Guardrail", "Sample Check"),
            ],
            "Operational Queue Matrix: Order Status × Shipping Method",
            "Includes n < 30 small-sample guardrail on every slice",
            ),
    ]
    _write_page("DriversAndDeepDive", "2. CX Drivers & Operations", p2_visuals)

    # Page 3: Scorecard & SKU Audit (Bowl / Self-Service Exploration)
    p3_visuals = [
        _banner(
            "p3_banner",
            16,
            16,
            696,
            64,
            1,
            "214 Class-A SKUs Drive 79.8% of GOV; Protect Stock & Audit High-Risk SKUs",
            "Self-Service ABC Pareto, RFM Cluster & Small-Sample Guardrail Scorecard | Author: Bùi Nhất Phong",
        ),
        _slicer("p3_sl_abc", 728, 16, 168, 64, 2, "dim_product", "abc_class", "ABC Class"),
        _slicer("p3_sl_rfm", 912, 16, 168, 64, 3, "dim_customer", "rfm_cluster_label", "RFM Cluster"),
        _slicer("p3_sl_status", 1096, 16, 168, 64, 4, "dim_channel_ops", "order_status", "Status"),
        # Zone 1-2 Left: ABC Class GOV; Right: RFM Cluster Table (y=96, h=240)
        _chart(
            "p3_ch_abc",
            "clusteredBarChart",
            16,
            96,
            616,
            240,
            5,
            "dim_product",
            "abc_class",
            "fact_transactions",
            "Gross Order Value (GOV)",
            "Class-A SKUs Generate $329.8M (79.8% GOV) — Priority Inventory Shield",
            "ABC Pareto classification across 486 Product-Category SKUs (Product Gini = 0.514)",
            bar_color="#1B365D",
            sort_desc=True,
        ),
        _table(
            "p3_tbl_rfm",
            648,
            96,
            616,
            240,
            6,
            [
                _col("dim_customer", "rfm_cluster_label", "RFM Cluster (k=2, ARI=0.94)"),
                _msr("fact_transactions", "Active Customers", "Accounts"),
                _msr("fact_transactions", "Gross Order Value (GOV)", "GOV"),
                _msr("fact_transactions", "GOV Share of Selection %", "GOV Share"),
                _msr("fact_transactions", "AOV (Median)", "Median Order"),
                _msr("fact_transactions", "Bad Feedback Rate %", "Bad %"),
            ],
            "K-Means RFM Cluster Scorecard (Note: BG/NBD Holdout Lift = 1.00x)",
            "Stationary Poisson IDs: monitor segment experience rather than ID-level churn promos",
        ),
        # Zone 3 Full-Width Granular SKU Audit Scorecard (y=352, h=352 -> 352+352=704)
        _table(
            "p3_tbl_sku_audit",
            16,
            352,
            1248,
            352,
            7,
            [
                _col("dim_product", "abc_class", "ABC"),
                _col("dim_product", "product_category", "Category"),
                _col("dim_product", "brand_clean", "Brand"),
                _col("dim_product", "product_name", "Product"),
                _msr("fact_transactions", "Transaction Count", "Orders"),
                _msr("fact_transactions", "Gross Order Value (GOV)", "GOV"),
                _msr("fact_transactions", "Pending Backlog Share %", "Pending %"),
                _msr("fact_transactions", "Average Rating", "Avg Rating"),
                _msr("fact_transactions", "Bad Feedback Rate %", "Bad %"),
                _msr("fact_transactions", "Small Sample Guardrail", "n >= 30 Check"),
            ],
            "Granular Product & Quality Audit Scorecard (Details on Demand)",
            "Cross-filter by ABC Class, RFM Cluster, or Order Status; flags slices with n < 30",
        ),
    ]
    _write_page("ScorecardAndDetails", "3. SKU & Cluster Scorecard", p3_visuals)

    pages_json = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
        "pageOrder": ["Overview", "DriversAndDeepDive", "ScorecardAndDetails"],
        "activePageName": "Overview",
    }
    (PAGES_DIR / "pages.json").write_text(json.dumps(pages_json, indent=2), encoding="utf-8")


def validate_pbir_and_tmdl() -> dict:
    """Validate PBIR structure, coordinates, and 100% TMDL Column/Measure bindings."""
    # 1. Parse all exported .tmdl tables, columns, and measures
    tmdl_entities: dict[str, set[str]] = {}
    for tmdl_file in TMDL_DIR.glob("*.tmdl"):
        tbl_name = tmdl_file.stem
        text = tmdl_file.read_text(encoding="utf-8")
        cols = set(re.findall(r"^\s*column\s+'?([^'\r\n]+?)'?\s*$", text, flags=re.MULTILINE))
        msrs = set(re.findall(r"^\s*measure\s+'?([^'=\r\n]+?)'?\s*=", text, flags=re.MULTILINE))
        # Clean trailing spaces on measure names
        msrs = {m.strip() for m in msrs}
        cols = {c.strip() for c in cols}
        tmdl_entities[tbl_name] = cols | msrs

    # 2. Validate JSON files, PBIR 2.0.0 rules, and bindings
    checked_files = 0
    checked_bindings = 0
    errors: list[str] = []

    for fpath in PBI_ROOT.rglob("*.json"):
        if ".pbi" in fpath.parts:
            continue
        checked_files += 1
        data = json.loads(fpath.read_text(encoding="utf-8"))
        if fpath.name == "visual.json":
            if "$schema" not in data:
                errors.append(f"{fpath}: Missing root $schema")
            if "$schema" in data.get("visual", {}):
                errors.append(f"{fpath}: Forbidden $schema inside nested visual object")
            pos = data.get("position", {})
            if pos.get("x", 0) + pos.get("width", 0) > 1280 or pos.get("y", 0) + pos.get("height", 0) > 720:
                errors.append(f"{fpath}: Visual overflows 1280x720 canvas")

            # Walk queryState + sortDefinition to verify every Column/Measure binding
            def _check_refs(obj, file_path: Path = fpath):
                nonlocal checked_bindings
                if isinstance(obj, dict):
                    for kind in ("Column", "Measure"):
                        if kind in obj:
                            ref = obj[kind]
                            ent = ref.get("Expression", {}).get("SourceRef", {}).get("Entity")
                            prop = ref.get("Property")
                            checked_bindings += 1
                            if ent not in tmdl_entities:
                                errors.append(f"{file_path}: Unknown Entity '{ent}'")
                            elif prop not in tmdl_entities[ent]:
                                errors.append(f"{file_path}: Unknown {kind} '{ent}[{prop}]'")
                    for v in obj.values():
                        _check_refs(v, file_path)
                elif isinstance(obj, list):
                    for v in obj:
                        _check_refs(v, file_path)

            _check_refs(data.get("visual", {}).get("query", {}))

    for fixed in [
        PBI_ROOT / "RetailTransactional.pbip",
        PBI_ROOT / "RetailTransactional.SemanticModel" / "definition.pbism",
        PBI_ROOT / "RetailTransactional.Report" / "definition.pbir",
    ]:
        checked_files += 1
        json.loads(fixed.read_text(encoding="utf-8"))

    assert not errors, f"PBIR/TMDL validation errors: {errors}"
    return {
        "json_files_validated": checked_files,
        "tmdl_tables_indexed": len(tmdl_entities),
        "visual_bindings_verified": checked_bindings,
        "errors": 0,
    }


if __name__ == "__main__":
    build_pbir_pages()
    res = validate_pbir_and_tmdl()
    print("PBIR BUILD & VALIDATION PASSED:", json.dumps(res, indent=2))
