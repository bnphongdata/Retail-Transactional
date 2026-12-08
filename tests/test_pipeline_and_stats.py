"""Automated data quality, statistical helper, and financial reconciliation tests.

Author: Bùi Nhất Phong (bnphongdata)
"""

from __future__ import annotations

import json

import duckdb
import numpy as np
import pytest

from retail_analytics.config import DUCKDB_PATH, OUTPUTS_DIR
from retail_analytics.stats_helpers import (
    benjamini_hochberg_fdr,
    gini_coefficient,
    kitagawa_mix_shift,
    mann_whitney_with_effect,
    robust_summary,
    wilson_ci,
)


def test_robust_summary_and_skewness() -> None:
    """Verify robust summary handles skewed distributions accurately."""
    vals = np.array([10.0, 20.0, 30.0, 40.0, 500.0])
    res = robust_summary(vals)
    assert res["n"] == 5.0
    assert res["median"] == 30.0
    assert res["mean"] > res["median"]
    assert res["skewness"] > 1.0


def test_gini_and_wilson_ci() -> None:
    """Verify Gini bounds and Wilson 95% CI boundaries."""
    assert gini_coefficient([100.0, 100.0, 100.0]) == pytest.approx(0.0, abs=1e-9)
    assert 0.5 < gini_coefficient([1.0, 1.0, 1.0, 1000.0]) < 1.0

    rate, lo, hi = wilson_ci(15, 100)
    assert rate == pytest.approx(0.15)
    assert 0.0 <= lo < rate < hi <= 1.0


def test_kitagawa_identity() -> None:
    """Verify Pure Rate + Mix-Shift equals Total Change identically."""
    res = kitagawa_mix_shift([0.5, 0.5], [0.10, 0.20], [0.2, 0.8], [0.12, 0.25])
    assert res["pure_rate_effect"] + res["mix_shift_effect"] == pytest.approx(
        res["total_change"], abs=1e-12
    )


def test_bh_fdr_and_mann_whitney() -> None:
    """Verify BH-FDR monotonicity and Cliff's Delta sign."""
    q_vals, rejected = benjamini_hochberg_fdr([0.001, 0.04, 0.50], alpha=0.05)
    assert len(q_vals) == 3
    assert bool(rejected[0]) is True
    assert bool(rejected[2]) is False

    mw = mann_whitney_with_effect([10, 11, 12, 13], [1, 2, 3, 4])
    assert mw["cliffs_delta"] == pytest.approx(1.0)
    assert mw["effect_magnitude"] == "large"


def test_warehouse_dq_gates_and_reconciliation() -> None:
    """Verify Gold Star Schema integrity, 0 orphan FKs, and Silver==Gold GOV."""
    if not DUCKDB_PATH.exists():
        pytest.skip("DuckDB warehouse not built yet.")

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        for tbl, pk in [
            ("dim_date", "date_sk"),
            ("dim_customer", "customer_sk"),
            ("dim_product", "product_sk"),
            ("dim_geography", "geography_sk"),
            ("dim_channel_ops", "channel_ops_sk"),
            ("fact_transactions", "tx_row_sk"),
        ]:
            total, uniq = con.execute(
                f"SELECT COUNT(*), COUNT(DISTINCT {pk}) FROM {tbl};"
            ).fetchone()
            assert total == uniq, f"Duplicate PK in {tbl}.{pk}"

        for dim_tbl, fk in [
            ("dim_date", "date_sk"),
            ("dim_customer", "customer_sk"),
            ("dim_product", "product_sk"),
            ("dim_geography", "geography_sk"),
            ("dim_channel_ops", "channel_ops_sk"),
        ]:
            orphans = con.execute(
                f"""
                SELECT COUNT(*) FROM fact_transactions f
                LEFT JOIN {dim_tbl} d ON f.{fk} = d.{fk}
                WHERE d.{fk} IS NULL;
                """
            ).fetchone()[0]
            assert orphans == 0, f"Orphan FK {fk}"

        silver_gov, gold_gov = con.execute(
            "SELECT (SELECT SUM(total_amount) FROM stg_silver), (SELECT SUM(total_amount) FROM fact_transactions);"
        ).fetchone()
        assert abs(float(silver_gov) - float(gold_gov)) < 1e-2
    finally:
        con.close()


def test_audit_json_reconciliation() -> None:
    """Verify data_quality_audit.json matches Bronze -> Silver row accounting."""
    audit_path = OUTPUTS_DIR / "data_quality_audit.json"
    if not audit_path.exists():
        pytest.skip("Audit JSON not built yet.")
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    expected = (
        audit["bronze_rows"]
        - audit["exact_duplicate_rows_removed"]
        - audit["quarantined_unrecoverable_rows"]
    )
    assert audit["silver_valid_rows"] == expected
