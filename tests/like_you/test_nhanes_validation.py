"""Validation tests for Part 6 NHANES CKD-EPI math, Walther 2022 check, and NCHS suppression."""
from __future__ import annotations

import json
from pathlib import Path

from like_you.nhanes import ckdepicr_2021_race_free
from like_you.stats_math import evaluate_nchs_reliability

REPO_ROOT = Path(__file__).resolve().parents[2]
NHANES_JSON = REPO_ROOT / "like_you" / "data" / "nhanes_results.json"


def test_ckd_epi_2021_race_free_reference_values() -> None:
    # Known reference checks for 2021 CKD-EPI creatinine equation (no race multiplier).
    f_val = ckdepicr_2021_race_free(1.0, 60.0, is_female=True)
    m_val = ckdepicr_2021_race_free(1.0, 60.0, is_female=False)
    assert 60.0 < f_val < 70.0
    assert 80.0 < m_val < 92.0


def test_nchs_suppression_hides_small_and_low_df_cells() -> None:
    # n < 30 triggers suppression.
    assert evaluate_nchs_reliability(p=0.15, se=0.0714, n=25, df=20)["suppressed"] is True
    # df < 8 triggers suppression.
    assert evaluate_nchs_reliability(p=0.15, se=0.0565, n=50, df=6)["suppressed"] is True
    # Korn-Graubard CI width >= 0.30 triggers suppression (large SE).
    assert evaluate_nchs_reliability(p=0.50, se=0.10, n=100, df=20)["suppressed"] is True
    # Stable estimate passes all NCHS criteria.
    ok = evaluate_nchs_reliability(p=0.14, se=0.025, n=200, df=30)
    assert ok["suppressed"] is False
    assert ok["estimate"] is not None


def test_nhanes_results_match_walther_2022_and_hide_suppressed_estimates() -> None:
    data = json.loads(NHANES_JSON.read_text(encoding="utf-8"))
    val = data["published_validation"]
    assert val["sample_size_2011_2018"] == 39156
    assert val["sample_size_exact_match"] is True
    assert val["black_delta_pp"] > 0
    assert val["non_black_delta_pp"] < 0
    assert abs(val["black_egfr_lt_60_2021"] - val["published_black_2021"]) < 1.5
    assert abs(val["non_black_egfr_lt_60_2021"] - val["published_non_black_2021"]) < 1.5

    for section in ("egfr_exclusion_overall", "egfr_exclusion_by_age", "egfr_exclusion_by_sex", "egfr_exclusion_by_race_ethnicity"):
        block = data[section]
        for key, cell in block.items():
            items = [cell] if "suppressed" in cell else list(cell.values())
            for item in items:
                if item.get("suppressed"):
                    assert item["estimate"] is None
                    assert item["ci_low"] is None
                    assert item["ci_high"] is None
