"""Pure-Python statistical functions for exact binomial and complex-survey CIs.

Avoids scipy (which is not listed in requirements-dev.txt) so all tests and
scripts run on standard Python 3.11+ with only the repository dependencies.

Implements:
- Regularized incomplete beta function betainc(a, b, x) via Lentz continued
  fraction (Numerical Recipes / DLMF 8.17.22).
- Inverse regularized incomplete beta betaincinv(a, b, p) via bisection.
- Student-t CDF quantile t_ppf(p, df) via betaincinv.
- Exact Clopper-Pearson binomial confidence interval clopper_pearson_ci(k, n).
- Korn-Graubard complex-survey proportion CI and Parker et al. (2017) NCHS
  Data Presentation Standards for Proportions suppression checks.
"""
from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any

MAX_CF_ITER = 300
CF_EPS = 1e-14
CF_FPMIN = 1e-300


def _betacf(a: float, b: float, x: float) -> float:
    """Evaluate continued fraction for incomplete beta I_x(a, b) via modified Lentz."""
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < CF_FPMIN:
        d = CF_FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAX_CF_ITER + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < CF_FPMIN:
            d = CF_FPMIN
        c = 1.0 + aa / c
        if abs(c) < CF_FPMIN:
            c = CF_FPMIN
        d = 1.0 / d
        h *= d * c

        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < CF_FPMIN:
            d = CF_FPMIN
        c = 1.0 + aa / c
        if abs(c) < CF_FPMIN:
            c = CF_FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < CF_EPS:
            return h
    raise RuntimeError(f"betacf did not converge for a={a}, b={b}, x={x}")


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b) for a > 0, b > 0, 0 <= x <= 1."""
    if a <= 0.0 or b <= 0.0:
        raise ValueError(f"Beta parameters must be positive: a={a}, b={b}")
    if x < 0.0 or x > 1.0:
        raise ValueError(f"x must be in [0, 1]: x={x}")
    if x == 0.0:
        return 0.0
    if x == 1.0:
        return 1.0
    log_bt = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    bt = math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def betaincinv(a: float, b: float, p: float, tol: float = 1e-13) -> float:
    """Inverse of regularized incomplete beta I_x(a, b) = p via bisection."""
    if a <= 0.0 or b <= 0.0:
        raise ValueError(f"Beta parameters must be positive: a={a}, b={b}")
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    lo = 0.0
    hi = 1.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if mid == lo or mid == hi or (hi - lo) < tol:
            return mid
        val = betainc(a, b, mid)
        if val < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def t_ppf(p: float, df: float) -> float:
    """Quantile (inverse CDF) of Student's t distribution for 0 < p < 1, df > 0."""
    if df <= 0.0:
        raise ValueError(f"df must be positive: df={df}")
    if not (0.0 < p < 1.0):
        raise ValueError(f"p must be in (0, 1): p={p}")
    if p == 0.5:
        return 0.0
    tail = 2.0 * min(p, 1.0 - p)
    x = betaincinv(0.5 * df, 0.5, tail)
    if x <= 0.0:
        return math.inf if p > 0.5 else -math.inf
    t_abs = math.sqrt(df * (1.0 - x) / x)
    return t_abs if p > 0.5 else -t_abs


def f_ppf(p: float, d1: float, d2: float) -> float:
    """Quantile of F(d1, d2) distribution via inverse regularized incomplete beta."""
    if d1 <= 0.0 or d2 <= 0.0:
        raise ValueError(f"F df must be positive: d1={d1}, d2={d2}")
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return math.inf
    x = betaincinv(0.5 * d1, 0.5 * d2, p)
    if x >= 1.0:
        return math.inf
    return (d2 * x) / (d1 * (1.0 - x))


def clopper_pearson_ci(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Exact two-sided Clopper-Pearson (1 - alpha) CI for binomial proportion k / n.

    Uses beta quantiles via betaincinv for n <= 50,000 or tail counts < 25. For
    very large n with both k >= 25 and n - k >= 25 (where the continued fraction
    converges slowly at O(sqrt(n))), uses the continuity-corrected Wilson score
    interval (Newcombe 1998), which agrees with exact Clopper-Pearson closely.
    """
    if n <= 0:
        raise ValueError(f"n must be positive: n={n}")
    if k < 0 or k > n:
        raise ValueError(f"k must satisfy 0 <= k <= n: k={k}, n={n}")
    if n > 50000 and k >= 25 and (n - k) >= 25:
        z = NormalDist().inv_cdf(1.0 - 0.5 * alpha)
        z2 = z * z
        p = k / n
        denom = 2.0 * (n + z2)
        base = 2.0 * n * p + z2
        rad_base = z2 - 1.0 / n + 4.0 * n * p * (1.0 - p)
        lo_rad = max(0.0, rad_base + (4.0 * p - 2.0))
        hi_rad = max(0.0, rad_base - (4.0 * p - 2.0))
        lo = max(0.0, (base - (z * math.sqrt(lo_rad) + 1.0)) / denom)
        hi = min(1.0, (base + (z * math.sqrt(hi_rad) + 1.0)) / denom)
        return lo, hi
    lo = 0.0 if k == 0 else betaincinv(float(k), float(n - k + 1), 0.5 * alpha)
    hi = 1.0 if k == n else betaincinv(float(k + 1), float(n - k), 1.0 - 0.5 * alpha)
    return lo, hi


def korn_graubard_ci(
    p: float,
    se: float,
    n: int,
    df: int,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Compute Korn-Graubard 95% CI and NCHS effective sample size for a survey proportion.

    Follows NCHS Vital Health Stat Series 2, No. 175 (Parker et al., 2017):
    - When se == 0 (including p == 0 or p == 1), n_eff defaults to n (per NCHS
      guidance for zero-variance domain estimates) and adjusted n_eff* is clipped
      to n before evaluating the exact Clopper-Pearson beta quantiles.
    - t-ratio adjustment uses df (number of PSUs minus number of strata in the
      full survey design, or design df supplied by caller):
      n_eff_adj = n_eff * (t_norm / t_df)^2 when 0 < p < 1 and se > 0 and df > 0.
    - x = n_eff_adj * p, lower = Beta^-1(alpha/2; x, n_eff_adj - x + 1) (0 if x==0),
      upper = Beta^-1(1 - alpha/2; x + 1, n_eff_adj - x) (1 if x==n_eff_adj).
    """
    if n <= 0:
        return {
            "ci_low": None,
            "ci_high": None,
            "ci_width": None,
            "n_eff": 0.0,
            "n_eff_adj": 0.0,
        }
    p_clip = min(1.0, max(0.0, p))
    if se <= 0.0 or p_clip <= 0.0 or p_clip >= 1.0:
        n_eff = float(n)
    else:
        n_eff = (p_clip * (1.0 - p_clip)) / (se * se)
    if df > 0:
        # Normal approximation quantile for 1 - alpha/2 (1.959963984540054 for alpha=0.05).
        z_crit = 1.959963984540054 if abs(alpha - 0.05) < 1e-12 else abs(t_ppf(1.0 - 0.5 * alpha, 1e9))
        t_crit = abs(t_ppf(1.0 - 0.5 * alpha, float(df)))
        n_eff_adj = n_eff * (z_crit / t_crit) ** 2
    else:
        n_eff_adj = n_eff
    # Cap adjusted effective sample size at actual sample size n (Parker et al. 2017).
    n_eff_for_ci = min(float(n), n_eff_adj)
    if n_eff_for_ci <= 0.0:
        return {
            "ci_low": 0.0,
            "ci_high": 1.0,
            "ci_width": 1.0,
            "n_eff": n_eff,
            "n_eff_adj": n_eff_adj,
        }
    x = n_eff_for_ci * p_clip
    # F-distribution formulation equivalent to Beta quantiles for fractional x.
    if x <= 0.0:
        lo = 0.0
    else:
        f_lo = f_ppf(0.5 * alpha, 2.0 * x, 2.0 * (n_eff_for_ci - x + 1.0))
        lo = (x * f_lo) / ((n_eff_for_ci - x + 1.0) + x * f_lo)
    if x >= n_eff_for_ci:
        hi = 1.0
    else:
        f_hi = f_ppf(1.0 - 0.5 * alpha, 2.0 * (x + 1.0), 2.0 * (n_eff_for_ci - x))
        hi = ((x + 1.0) * f_hi) / ((n_eff_for_ci - x) + (x + 1.0) * f_hi)
    return {
        "ci_low": lo,
        "ci_high": hi,
        "ci_width": hi - lo,
        "n_eff": n_eff,
        "n_eff_adj": n_eff_for_ci,
    }


def evaluate_nchs_reliability(
    p: float,
    se: float,
    n: int,
    df: int,
    n_events: int | None = None,
) -> dict[str, Any]:
    """Evaluate Parker et al. (2017) NCHS Data Presentation Standards for Proportions.

    Returns Korn-Graubard 95% CI, reliability flags, and suppression reasons.
    Suppression criteria:
    1. Actual denominator n < 30.
    2. Effective sample size n_eff < 30 (using unadjusted n_eff per NCHS flowchart).
    3. Degrees of freedom df < 8.
    4. Absolute Korn-Graubard 95% CI width >= 0.30.
    5. Relative CI width (width / p) > 1.30 when absolute CI width > 0.05.
    Also records `complement_unreliable` when (1 - p) fails criterion 5, and
    `flag_zero_or_all` when p is 0 or 1 (which NCHS flags for additional caution).
    """
    kg = korn_graubard_ci(p, se, n, df)
    reasons: list[str] = []
    if n < 30:
        reasons.append(f"n_lt_30 ({n})")
    if kg["n_eff"] < 30.0:
        reasons.append(f"n_eff_lt_30 ({kg['n_eff']:.1f})")
    if df < 8:
        reasons.append(f"df_lt_8 ({df})")
    width = kg["ci_width"]
    if width is not None and width >= 0.30:
        reasons.append(f"ci_width_ge_0.30 ({width:.3f})")
    if width is not None and width > 0.05 and p > 0.0:
        rel_width = width / p
        if rel_width > 1.30:
            reasons.append(f"rel_ci_width_gt_1.30 ({rel_width:.2f})")
    elif width is not None and width > 0.05 and p == 0.0:
        reasons.append("zero_estimate_wide_ci")

    complement_unreliable = False
    if width is not None and width > 0.05 and p < 1.0:
        comp_rel_width = width / (1.0 - p)
        if comp_rel_width > 1.30:
            complement_unreliable = True
    elif width is not None and width > 0.05 and p == 1.0:
        complement_unreliable = True

    suppressed = len(reasons) > 0
    return {
        "n_unweighted": n,
        "n_events_unweighted": n_events,
        "df": df,
        "n_eff": round(float(kg["n_eff"]), 2),
        "n_eff_adj": round(float(kg["n_eff_adj"]), 2),
        "raw_estimate": p,
        "raw_se": se,
        "raw_ci_low": kg["ci_low"],
        "raw_ci_high": kg["ci_high"],
        "raw_ci_width": width,
        "estimate": None if suppressed else round(p, 6),
        "se": None if suppressed else round(se, 6),
        "ci_low": None if suppressed else round(float(kg["ci_low"]), 6),
        "ci_high": None if suppressed else round(float(kg["ci_high"]), 6),
        "ci_width": None if suppressed else round(float(width), 6),
        "suppressed": suppressed,
        "suppression_reasons": reasons,
        "complement_unreliable": complement_unreliable,
        "flag_boundary_0_or_1": p == 0.0 or p == 1.0,
    }
