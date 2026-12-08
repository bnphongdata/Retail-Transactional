"""Veteran-grade statistical helper functions for commercial & behavioral analytics.

Author: Bùi Nhất Phong
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from math import sqrt

import numpy as np
from scipy import stats


def robust_summary(values: Sequence[float] | np.ndarray) -> dict[str, float]:
    """Compute parametric and non-parametric distribution diagnostics."""
    arr = np.asarray(values, dtype=float)
    arr = arr[~np.isnan(arr)]
    if arr.size == 0:
        raise ValueError("Input array contains no non-NaN values.")

    q25, median, q75, p90, p99 = np.percentile(arr, [25, 50, 75, 90, 99])
    winsorized = stats.mstats.winsorize(arr, limits=(0.05, 0.05))
    return {
        "n": float(arr.size),
        "mean": float(np.mean(arr)),
        "std": float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0,
        "median": float(median),
        "p25": float(q25),
        "p75": float(q75),
        "iqr": float(q75 - q25),
        "p90": float(p90),
        "p99": float(p99),
        "skewness": float(stats.skew(arr, bias=False)) if arr.size > 2 else 0.0,
        "winsorized_mean_5pct": float(np.mean(winsorized)),
    }


def mad_modified_zscore(
    values: Sequence[float] | np.ndarray, threshold: float = 3.5
) -> tuple[np.ndarray, np.ndarray]:
    """Return (modified_z_scores, is_outlier_mask) using Median Absolute Deviation."""
    arr = np.asarray(values, dtype=float)
    med = np.nanmedian(arr)
    mad = np.nanmedian(np.abs(arr - med))
    if mad == 0:
        z = np.zeros_like(arr, dtype=float)
        return z, np.zeros_like(arr, dtype=bool)
    mod_z = 0.6745 * (arr - med) / mad
    return mod_z, np.abs(mod_z) > threshold


def gini_coefficient(values: Sequence[float] | np.ndarray) -> float:
    """Compute Gini concentration index (0 = equality, 1 = total concentration)."""
    arr = np.asarray(values, dtype=float)
    arr = arr[~np.isnan(arr)]
    if arr.size == 0 or np.all(arr == 0):
        return 0.0
    if np.any(arr < 0):
        arr = arr - np.min(arr)
    arr = np.sort(arr)
    n = arr.size
    index = np.arange(1, n + 1, dtype=float)
    return float((2.0 * np.sum(index * arr)) / (n * np.sum(arr)) - (n + 1.0) / n)


def cliffs_delta(x: Sequence[float] | np.ndarray, y: Sequence[float] | np.ndarray) -> float:
    """Compute Cliff's Delta non-parametric effect size in [-1, 1] using rank U-stat."""
    a = np.asarray(x, dtype=float)
    b = np.asarray(y, dtype=float)
    a = a[~np.isnan(a)]
    b = b[~np.isnan(b)]
    if a.size == 0 or b.size == 0:
        raise ValueError("Both samples must be non-empty.")
    u_stat, _ = stats.mannwhitneyu(a, b, alternative="two-sided")
    return float((2.0 * u_stat) / (a.size * b.size) - 1.0)


def mann_whitney_with_effect(
    x: Sequence[float] | np.ndarray, y: Sequence[float] | np.ndarray
) -> dict[str, float | str]:
    """Run Mann-Whitney U test paired with Cliff's Delta effect size."""
    a = np.asarray(x, dtype=float)
    b = np.asarray(y, dtype=float)
    a = a[~np.isnan(a)]
    b = b[~np.isnan(b)]
    u_stat, p_val = stats.mannwhitneyu(a, b, alternative="two-sided")
    delta = float((2.0 * u_stat) / (a.size * b.size) - 1.0)
    abs_d = abs(delta)
    if abs_d < 0.147:
        mag = "negligible"
    elif abs_d < 0.33:
        mag = "small"
    elif abs_d < 0.474:
        mag = "medium"
    else:
        mag = "large"
    return {
        "u_statistic": float(u_stat),
        "p_value": float(p_val),
        "cliffs_delta": delta,
        "effect_magnitude": mag,
    }


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float, float]:
    """Compute (rate, lower, upper) Wilson score confidence interval for proportions."""
    if total <= 0:
        return 0.0, 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z**2) / total
    center = (p + (z**2) / (2.0 * total)) / denom
    half_width = (z * sqrt((p * (1.0 - p) + (z**2) / (4.0 * total)) / total)) / denom
    return p, max(0.0, center - half_width), min(1.0, center + half_width)


def benjamini_hochberg_fdr(
    p_values: Sequence[float], alpha: float = 0.05
) -> tuple[np.ndarray, np.ndarray]:
    """Return (adjusted_q_values, rejected_null_mask) via Benjamini-Hochberg FDR."""
    p = np.asarray(p_values, dtype=float)
    m = p.size
    if m == 0:
        return np.array([]), np.array([], dtype=bool)
    order = np.argsort(p)
    ranked_p = p[order]
    ranks = np.arange(1, m + 1, dtype=float)
    q_sorted = np.minimum.accumulate((ranked_p * m / ranks)[::-1])[::-1]
    q_sorted = np.clip(q_sorted, 0.0, 1.0)
    q_vals = np.empty_like(q_sorted)
    q_vals[order] = q_sorted
    return q_vals, q_vals <= alpha


def bootstrap_diff_ci(
    x: Sequence[float] | np.ndarray,
    y: Sequence[float] | np.ndarray,
    stat_fn: Callable[[np.ndarray], float] = np.median,
    n_boot: int = 2000,
    ci: float = 0.95,
    seed: int = 42,
) -> dict[str, float]:
    """Compute bootstrap confidence interval for stat_fn(x) - stat_fn(y)."""
    a = np.asarray(x, dtype=float)
    b = np.asarray(y, dtype=float)
    a = a[~np.isnan(a)]
    b = b[~np.isnan(b)]
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        boot_a = rng.choice(a, size=a.size, replace=True)
        boot_b = rng.choice(b, size=b.size, replace=True)
        diffs[i] = float(stat_fn(boot_a)) - float(stat_fn(boot_b))
    alpha = (1.0 - ci) / 2.0
    low, high = np.percentile(diffs, [100 * alpha, 100 * (1.0 - alpha)])
    observed = float(stat_fn(a)) - float(stat_fn(b))
    return {"observed_diff": observed, "ci_low": float(low), "ci_high": float(high)}


def kitagawa_mix_shift(
    weights_0: Sequence[float] | np.ndarray,
    rates_0: Sequence[float] | np.ndarray,
    weights_1: Sequence[float] | np.ndarray,
    rates_1: Sequence[float] | np.ndarray,
) -> dict[str, float]:
    """Decompose aggregate rate change into Pure Rate Effect vs. Mix-Shift Effect."""
    w0 = np.asarray(weights_0, dtype=float)
    r0 = np.asarray(rates_0, dtype=float)
    w1 = np.asarray(weights_1, dtype=float)
    r1 = np.asarray(rates_1, dtype=float)
    w0 = w0 / np.sum(w0)
    w1 = w1 / np.sum(w1)

    agg_0 = float(np.sum(w0 * r0))
    agg_1 = float(np.sum(w1 * r1))
    rate_effect = float(np.sum(0.5 * (w0 + w1) * (r1 - r0)))
    mix_effect = float(np.sum(0.5 * (r0 + r1) * (w1 - w0)))
    return {
        "agg_period_0": agg_0,
        "agg_period_1": agg_1,
        "total_change": agg_1 - agg_0,
        "pure_rate_effect": rate_effect,
        "mix_shift_effect": mix_effect,
    }
