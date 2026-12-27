"""Tests for like_you/classifier.py single-characteristic placement and FINEARTS-HF example."""
from __future__ import annotations

import json
from pathlib import Path

from like_you.classifier import load_nhanes_results, place_trial

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = REPO_ROOT / "like_you" / "export" / "v1"


def test_finearts_hf_worked_example_contract() -> None:
    example = json.loads((EXPORT_DIR / "example.json").read_text(encoding="utf-8"))
    fa = example["trials"]["NCT04435626"]
    assert fa["lvef_32"]["state"] == "RULE"
    assert fa["kidney_23"]["state"] == "RULE"
    assert fa["kidney_29"]["state"] == "NOT REPORTED"
    assert fa["kidney_29"]["detail_label"] == "allowed, number not reported"
    assert fa["sex_female"]["state"] == "TOOK PART"
    assert fa["sex_female"]["count"] == 2732
    assert fa["sex_female"]["total"] == 6001
    assert "no fair comparison here" in fa["sex_female"]["detail_label"]
    assert fa["age_78"]["state"] == "NOT REPORTED"
    assert "average age only" in fa["age_78"]["detail_label"]
    assert fa["potassium_4_6"]["state"] == "NOT REPORTED"
    assert fa["potassium_4_7"]["state"] == "NOT REPORTED"


def test_us_only_few_vs_non_us_no_fair_comparison() -> None:
    nhanes = {
        "hf_demographic_shares": {
            "sex": {
                "female": {"estimate": 0.484, "ci_low": 0.451, "ci_high": 0.518, "suppressed": False},
            }
        }
    }
    base_tp = {
        "sex": {
            "reported": True,
            "sex_report_status": "reported",
            "female": {"count": 10, "state": "reported_value"},
            "male": {"count": 90, "state": "reported_value"},
            "known_total": 100,
        },
        "race": {"reported": False, "groups": {}},
        "ethnicity": {"reported": False, "groups": {}},
        "age": {"has_categorical_groups": False, "age_report_status": "not_reported"},
    }
    us_bundle = {
        "trial": {"nct_id": "NCT1", "us_only": True, "has_results": True, "structured_sex": "ALL"},
        "rules": [],
        "took_part": base_tp,
    }
    global_bundle = {
        "trial": {"nct_id": "NCT2", "us_only": False, "has_results": True, "structured_sex": "ALL"},
        "rules": [],
        "took_part": base_tp,
    }
    r_us = place_trial(us_bundle, "sex", "female", nhanes=nhanes)
    r_gl = place_trial(global_bundle, "sex", "female", nhanes=nhanes)
    assert r_us["state"] == "FEW"
    assert r_gl["state"] == "TOOK PART"
    assert "no fair comparison here" in r_gl["detail_label"]


def test_age_unit_conversion_days_not_treated_as_years() -> None:
    bundle = {
        "trial": {"nct_id": "NCTDAYS", "us_only": False, "has_results": True},
        "rules": [
            {
                "nct_id": "NCTDAYS",
                "measure": "age",
                "comparison": "<=",
                "limit": 45.0,
                "limit_high": None,
                "unit": "days",
                "side": "must_have",
                "section": "inclusion",
                "start_char": 0,
                "is_conditional_or_alternative": False,
                "quote": "Less than or equal to 45 days of age",
            }
        ],
        "took_part": {
            "sex": {"reported": False},
            "race": {"reported": False, "groups": {}},
            "ethnicity": {"reported": False, "groups": {}},
            "age": {"has_categorical_groups": False, "age_report_status": "not_reported"},
        },
    }
    res_1y = place_trial(bundle, "age", 1.0)
    assert res_1y["state"] == "RULE"
    assert res_1y["rule_unit"] == "days"


def test_multi_cohort_or_must_have_pathways() -> None:
    bundle = {
        "trial": {"nct_id": "NCTOR", "us_only": False, "has_results": True},
        "rules": [
            {"nct_id": "NCTOR", "measure": "potassium", "comparison": "between", "limit": 5.1, "limit_high": 5.9, "unit": "mmol/L", "side": "must_have", "section": "inclusion", "start_char": 10, "is_conditional_or_alternative": False, "is_alternative_pathway": True, "quote": "Cohort 1: K 5.1-5.9"},
            {"nct_id": "NCTOR", "measure": "potassium", "comparison": "between", "limit": 3.5, "limit_high": 5.0, "unit": "mmol/L", "side": "must_have", "section": "inclusion", "start_char": 40, "is_conditional_or_alternative": False, "is_alternative_pathway": True, "quote": "Cohort 2: K 3.5-5.0"},
            {"nct_id": "NCTOR", "measure": "lvef", "comparison": "<=", "limit": 40.0, "limit_high": None, "unit": "%", "side": "must_have", "section": "inclusion", "start_char": 80, "is_conditional_or_alternative": False, "is_alternative_pathway": True, "quote": "HFrEF <= 40%"},
            {"nct_id": "NCTOR", "measure": "lvef", "comparison": ">=", "limit": 50.0, "limit_high": None, "unit": "%", "side": "must_have", "section": "inclusion", "start_char": 110, "is_conditional_or_alternative": False, "is_alternative_pathway": True, "quote": "HFpEF >= 50%"},
        ],
        "took_part": {
            "sex": {"reported": False},
            "race": {"reported": False, "groups": {}},
            "ethnicity": {"reported": False, "groups": {}},
            "age": {"has_categorical_groups": False, "age_report_status": "not_reported"},
        },
    }
    assert place_trial(bundle, "potassium", 4.6)["state"] == "NOT REPORTED"
    assert place_trial(bundle, "potassium", 4.7)["state"] == "NOT REPORTED"
    assert place_trial(bundle, "potassium", 5.5)["state"] == "NOT REPORTED"
    assert place_trial(bundle, "potassium", 6.2)["state"] == "RULE"
    assert place_trial(bundle, "lvef", 32.0)["state"] == "NOT REPORTED"
    assert place_trial(bundle, "lvef", 55.0)["state"] == "NOT REPORTED"
    assert place_trial(bundle, "lvef", 45.0)["state"] == "RULE"


def test_mandatory_clauses_are_conjunctions_and_codex_part1b_cases() -> None:
    trials = {t["nct_id"]: t for t in json.loads((EXPORT_DIR / "trials.json").read_text(encoding="utf-8"))}
    rules_by_id: dict[str, list[dict]] = {}
    for r in json.loads((EXPORT_DIR / "rules.json").read_text(encoding="utf-8")):
        rules_by_id.setdefault(r["nct_id"], []).append(r)
    tp_by_id = {r["nct_id"]: r for r in json.loads((EXPORT_DIR / "took_part.json").read_text(encoding="utf-8"))}

    def _bundle(nct: str) -> dict:
        return {
            "trial": trials[nct],
            "rules": rules_by_id.get(nct, []),
            "took_part": tp_by_id[nct],
            "has_qualitative_renal_exclusion": trials[nct].get("has_qualitative_renal_exclusion", False),
        }

    # Codex #1: mandatory LVEF 25-45% is NOT bypassed by a separate clause.
    assert place_trial(_bundle("NCT01381172"), "lvef", 20.0)["state"] == "RULE"
    assert place_trial(_bundle("NCT01381172"), "lvef", 32.0)["state"] == "NOT REPORTED"

    # Codex #2: RVEF < 15% does NOT exclude LVEF = 10%.
    assert place_trial(_bundle("NCT00751972"), "lvef", 10.0)["state"] == "NOT REPORTED"
    assert place_trial(_bundle("NCT01966458"), "lvef", 10.0)["state"] == "NOT REPORTED"
    assert place_trial(_bundle("NCT01966458"), "lvef", 30.0)["state"] == "RULE"

    # Codex #3: compound AND exclusions return CAN'T TELL, not RULE.
    assert place_trial(_bundle("NCT03300427"), "potassium", 5.3)["state"] == "CAN'T TELL"
    assert place_trial(_bundle("NCT04153136"), "kidney", 23.0)["state"] == "CAN'T TELL"

    # Part 1b: all five diuretic non-responsive / dialysis trials return CAN'T TELL at kidney=23.
    for nct in ("NCT00531661", "NCT02279888", "NCT02954341", "NCT03237858", "NCT03387813"):
        res = place_trial(_bundle(nct), "kidney", 23.0)
        assert res["state"] == "CAN'T TELL", f"{nct} returned {res['state']}"
        assert res["rule_unit"] is not None and "1.73" not in str(res["rule_unit"])



def test_combined_table_ethnicity_populates_not_hispanic_and_no_double_unknown() -> None:
    tp_by_id = {r["nct_id"]: r for r in json.loads((EXPORT_DIR / "took_part.json").read_text(encoding="utf-8"))}
    fa = tp_by_id["NCT00004562"]["ethnicity"]
    assert fa["groups"]["not_hispanic_latino"]["count"] == 1924
    assert fa["groups"]["not_hispanic_latino"]["state"] == "reported_value"
    assert fa["groups"]["hispanic_latino"]["count"] == 277
    assert fa["table_total"] == 2201
    nct = tp_by_id["NCT03133793"]["ethnicity"]
    assert nct["table_total"] == 153
    assert nct["table_total"] == nct["baseline_total"]
    assert nct["groups"]["unknown_not_reported"]["count"] == 1


def test_zero_unsatisfiable_trial_characteristic_pairs_in_cohort() -> None:
    trials = [t for t in json.loads((EXPORT_DIR / "trials.json").read_text(encoding="utf-8")) if t["in_posted_results_cohort"]]
    rules = json.loads((EXPORT_DIR / "rules.json").read_text(encoding="utf-8"))
    tp_by_id = {r["nct_id"]: r for r in json.loads((EXPORT_DIR / "took_part.json").read_text(encoding="utf-8"))}
    rules_by_id: dict[str, list[dict]] = {}
    for r in rules:
        rules_by_id.setdefault(r["nct_id"], []).append(r)

    grids: dict[str, list[float]] = {
        "kidney": [1.0, 10.0, 15.0, 20.0, 25.0, 30.0, 45.0, 60.0, 90.0, 120.0, 150.0],
        "creatinine_clearance": [1.0, 10.0, 20.0, 30.0, 45.0, 60.0, 90.0, 120.0, 150.0],
        "potassium": [2.0, 3.0, 3.5, 4.0, 4.6, 4.7, 5.0, 5.5, 6.0, 7.0],
        "lvef": [10.0, 20.0, 25.0, 32.0, 35.0, 40.0, 45.0, 50.0, 55.0, 65.0, 75.0],
        "sbp": [60.0, 80.0, 95.0, 105.0, 120.0, 140.0, 160.0, 180.0, 210.0],
        "dbp": [35.0, 50.0, 65.0, 80.0, 95.0, 110.0, 130.0],
        "age": [0.05, 0.5, 2.0, 10.0, 18.0, 25.0, 40.0, 55.0, 65.0, 78.0, 85.0],
    }
    unsat: list[tuple[str, str]] = []
    for t in trials:
        nct = t["nct_id"]
        bundle = {"trial": t, "rules": rules_by_id.get(nct, []), "took_part": tp_by_id[nct]}
        for ch, vals in grids.items():
            if all(place_trial(bundle, ch, v)["state"] == "RULE" for v in vals):
                unsat.append((nct, ch))
    assert not unsat, f"Unsatisfiable (trial, characteristic) pairs remain: {unsat}"


def test_incompatible_lab_units_return_cant_tell() -> None:
    trials = {t["nct_id"]: t for t in json.loads((EXPORT_DIR / "trials.json").read_text(encoding="utf-8"))}
    rules_by_id: dict[str, list[dict]] = {}
    for r in json.loads((EXPORT_DIR / "rules.json").read_text(encoding="utf-8")):
        rules_by_id.setdefault(r["nct_id"], []).append(r)
    tp_by_id = {r["nct_id"]: r for r in json.loads((EXPORT_DIR / "took_part.json").read_text(encoding="utf-8"))}

    def _bundle(nct: str) -> dict:
        return {
            "trial": trials[nct],
            "rules": rules_by_id.get(nct, []),
            "took_part": tp_by_id[nct],
            "has_qualitative_renal_exclusion": trials[nct].get("has_qualitative_renal_exclusion", False),
        }

    for nct, ch, val in (
        ("NCT02173548", "kidney", 23.0),
        ("NCT02256345", "kidney", 23.0),
        ("NCT02769351", "kidney", 10.0),
        ("NCT00387621", "potassium", 4.6),
        ("NCT00387621", "potassium", 5.3),
    ):
        res = place_trial(_bundle(nct), ch, val)
        assert res["state"] == "CAN'T TELL", f"{nct} {ch}={val} returned {res['state']}"
        assert res["detail_label"] == "rule unit is incompatible or ambiguous"

    # Explicit eGFR mL/min shorthand without 1.73 remains comparable (displays unit_in_quote as written).
    res_ok = place_trial(_bundle("NCT03334188"), "kidney", 10.0)
    assert res_ok["state"] == "RULE"
    assert res_ok["rule_unit"] == "mL/min"

    # Conditional-only CrCl rule still triggers the kidney ambiguity fallback instead of returning NOT REPORTED.
    for val in (10.0, 23.0):
        res_crcl = place_trial(_bundle("NCT02827500"), "kidney", val)
        assert res_crcl["state"] == "CAN'T TELL", f"NCT02827500 kidney={val} returned {res_crcl['state']}"
        assert res_crcl["detail_label"] == "rule uses creatinine clearance, not eGFR"


def test_partial_combined_table_preserves_participant_denominator() -> None:
    trials = {t["nct_id"]: t for t in json.loads((EXPORT_DIR / "trials.json").read_text(encoding="utf-8"))}
    tp_by_id = {r["nct_id"]: r for r in json.loads((EXPORT_DIR / "took_part.json").read_text(encoding="utf-8"))}
    eth = tp_by_id["NCT04584645"]["ethnicity"]
    assert eth["groups"]["hispanic_latino"]["count"] == 694
    assert eth["groups"]["not_hispanic_latino"]["count"] is None
    assert eth["groups"]["not_hispanic_latino"]["state"] == "category_not_listed"
    assert eth["known_total"] == 694
    assert eth["table_total"] == 11237
    assert eth["unknown_inferred_by_extractor"] == 10543

    bundle_4645 = {
        "trial": trials["NCT04584645"],
        "rules": [],
        "took_part": tp_by_id["NCT04584645"],
    }
    res = place_trial(bundle_4645, "ethnicity", "hispanic_latino", nhanes=load_nhanes_results())
    assert res["state"] == "FEW"
    assert res["count"] == 694
    assert res["total"] == 11237
