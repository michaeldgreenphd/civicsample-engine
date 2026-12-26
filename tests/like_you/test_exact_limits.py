"""Boundary and state-separation tests for like_you/ exact limits and zeros."""
from __future__ import annotations

from like_you.classifier import _rule_excludes, place_trial


def _make_bundle(
    *,
    nct_id: str = "NCT99999999",
    rules: list[dict] | None = None,
    us_only: bool = True,
    has_results: bool = True,
    qual_renal: bool = False,
    race_groups: dict | None = None,
    race_reported: bool = False,
    race_total: int | None = None,
) -> dict:
    return {
        "trial": {
            "nct_id": nct_id,
            "us_only": us_only,
            "has_results": has_results,
            "structured_sex": "ALL",
            "structured_min_age": "18 Years",
            "structured_max_age": None,
        },
        "rules": rules or [],
        "took_part": {
            "sex": {"reported": False, "sex_report_status": "not_reported"},
            "race": {
                "reported": race_reported,
                "groups": race_groups or {},
                "table_total": race_total,
            },
            "ethnicity": {"reported": False, "groups": {}, "table_total": None},
            "age": {"has_categorical_groups": False, "age_report_status": "not_reported"},
        },
        "has_qualitative_renal_exclusion": qual_renal,
    }


def test_strict_below_25_does_not_exclude_25() -> None:
    rule = {
        "measure": "egfr",
        "side": "must_not_have",
        "comparison": "<",
        "limit": 25.0,
        "limit_high": None,
        "unit": "mL/min/1.73m2",
        "section": "exclusion",
        "is_conditional_or_alternative": False,
        "quote": "eGFR < 25 mL/min/1.73m2",
    }
    assert _rule_excludes(rule, 24.9) is True
    assert _rule_excludes(rule, 25.0) is False
    assert _rule_excludes(rule, 25.1) is False


def test_inclusive_at_or_below_25_excludes_25() -> None:
    rule = {
        "measure": "egfr",
        "side": "must_not_have",
        "comparison": "<=",
        "limit": 25.0,
        "limit_high": None,
        "unit": "mL/min/1.73m2",
        "section": "exclusion",
        "is_conditional_or_alternative": False,
        "quote": "eGFR <= 25 mL/min/1.73m2",
    }
    assert _rule_excludes(rule, 24.9) is True
    assert _rule_excludes(rule, 25.0) is True
    assert _rule_excludes(rule, 25.1) is False


def test_must_have_strict_vs_inclusive_boundary() -> None:
    strict_gt = {"side": "must_have", "comparison": ">", "limit": 40.0, "is_conditional_or_alternative": False}
    incl_ge = {"side": "must_have", "comparison": ">=", "limit": 40.0, "is_conditional_or_alternative": False}
    assert _rule_excludes(strict_gt, 40.0) is True
    assert _rule_excludes(incl_ge, 40.0) is False


def test_egfr_query_does_not_apply_crcl_rule() -> None:
    bundle = _make_bundle(
        rules=[
            {
                "measure": "creatinine_clearance",
                "side": "must_not_have",
                "comparison": "<",
                "limit": 30.0,
                "limit_high": None,
                "unit": "mL/min",
                "section": "exclusion",
                "is_conditional_or_alternative": False,
                "quote": "CrCl < 30 mL/min",
            }
        ]
    )
    res = place_trial(bundle, "kidney", 23)
    assert res["state"] == "CAN'T TELL"
    assert res["rule_measure"] == "creatinine_clearance"


def test_posted_zero_distinct_from_not_listed_and_not_reported() -> None:
    bench_nhanes = {
        "hf_demographic_shares": {
            "race_ethnicity": {
                "non_hispanic_black": {"estimate": 0.15, "ci_low": 0.12, "ci_high": 0.18, "suppressed": False}
            }
        }
    }
    bundle_zero = _make_bundle(
        us_only=True,
        race_reported=True,
        race_total=100,
        race_groups={
            "black_african_american": {"count": 0, "state": "posted_zero"},
            "other": {"count": None, "state": "category_not_listed"},
        },
    )
    r_zero = place_trial(bundle_zero, "race", "black_african_american", nhanes=bench_nhanes)
    r_absent = place_trial(bundle_zero, "race", "other", nhanes=bench_nhanes)
    assert r_zero["state"] == "FEW"
    assert r_zero["count"] == 0
    assert r_absent["state"] == "NOT REPORTED"
    assert r_absent["count"] is None

    bundle_non_us_zero = _make_bundle(
        us_only=False,
        race_reported=True,
        race_total=100,
        race_groups={"black_african_american": {"count": 0, "state": "posted_zero"}},
    )
    r_non_us = place_trial(bundle_non_us_zero, "race", "black_african_american", nhanes=bench_nhanes)
    assert r_non_us["state"] == "CAN'T TELL"
    assert r_non_us["count"] == 0
