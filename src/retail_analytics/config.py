"""Central configuration, paths, and visual design tokens.

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_CSV_PATH = PROJECT_ROOT / "retail_data.csv" / "retail_data.csv"

DATA_DIR = PROJECT_ROOT / "data"
BRONZE_DIR = DATA_DIR / "bronze"
SILVER_DIR = DATA_DIR / "silver"
GOLD_DIR = DATA_DIR / "gold"
DUCKDB_PATH = DATA_DIR / "retail_warehouse.duckdb"

REPORTS_DIR = PROJECT_ROOT / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"
OUTPUTS_DIR = REPORTS_DIR / "outputs"
DOCS_DIR = PROJECT_ROOT / "docs"
BI_DIR = PROJECT_ROOT / "bi"

REPORTING_CURRENCY = "USD"
AUTHOR_NAME = "Bùi Nhất Phong"
AUTHOR_HANDLE = "bnphongdata"

# Okabe-Ito + Executive Navy/Slate/Amber/Crimson palette (WCAG AA compliant)
PALETTE = {
    "navy": "#1B365D",
    "blue": "#0072B2",
    "sky": "#56B4E9",
    "teal": "#009E73",
    "amber": "#E69F00",
    "vermilion": "#D55E00",
    "purple": "#CC79A7",
    "slate": "#64748B",
    "muted_gray": "#94A3B8",
    "light_gray": "#E2E8F0",
    "bg_canvas": "#F8FAFC",
    "ink": "#0F172A",
}

BRAND_TYPO_MAP = {
    "Whirepool": "Whirlpool",
    "Mitsubhisi": "Mitsubishi",
    "BlueStar": "Blue Star",
}
