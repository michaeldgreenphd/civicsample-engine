"""Regression tests for like_you/rules_reader.py extraction invariants."""
from __future__ import annotations

import json
from pathlib import Path

from like_you.rules_reader import extract_rules_for_study

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = REPO_ROOT / "like_you" / "export" / "v1"


def _study(criteria: str, *, nct_id: str = "NCT00000001") -> dict:
    return {
        "protocolSection": {
            "identificationModule": {"nctId": nct_id},
            "eligibilityModule": {"eligibilityCriteria": criteria},
        }
    }


def test_markdown_escaped_comparators_and_quote_slice() -> None:
    text = (
        "Inclusion Criteria:\n"
        "* Left ventricular ejection fraction (LVEF) (40% or higher)\n"
        "Exclusion Criteria:\n"
        "* eGFR \\<25 mL/min/1.73m2 at Visit 1\n"
        "* Serum potassium \\>5.0 mmol/L\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    egfr = [r for r in rows if r["measure"] == "egfr"]
    lvef = [r for r in rows if r["measure"] == "lvef"]
    pot = [r for r in rows if r["measure"] == "potassium"]
    assert any(r["comparison"] == "<" and r["limit"] == 25.0 and r["side"] == "must_not_have" for r in egfr)
    assert any(r["comparison"] == ">=" and r["limit"] == 40.0 and r["side"] == "must_have" for r in lvef)
    assert any(r["comparison"] == ">" and r["limit"] == 5.0 and r["side"] == "must_not_have" for r in pot)
    for r in rows:
        assert text[r["start_char"] : r["end_char"]] == r["quote"]
        assert r["checked by a person"] is False


def test_mdrd_formula_175_is_rejected() -> None:
    text = (
        "Exclusion Criteria:\n"
        "* Estimated glomerular filtration rate (eGFR) \\< 20 by modified MDRD equation "
        "GFR (mL/min/1.73 m2) = 175 x (Scr)-1.154 x (Age)-0.203\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    egfr = [r for r in rows if r["measure"] == "egfr"]
    assert any(r["comparison"] == "<" and r["limit"] == 20.0 for r in egfr)
    assert not any(r["limit"] == 175.0 for r in egfr)


def test_mdrd_worded_creatinine_clearance_maps_to_egfr_only() -> None:
    text = (
        "Exclusion Criteria:\n"
        "* Calculated creatinine clearance \\< 30 mL/min/1.73 m2 as estimated by the Modification of Diet in Renal Disease (MDRD) equation\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    assert any(r["measure"] == "egfr" and r["comparison"] == "<" and r["limit"] == 30.0 for r in rows)
    assert not any(r["measure"] == "creatinine_clearance" for r in rows)


def test_donor_organ_criteria_section_excluded() -> None:
    text = (
        "Inclusion Criteria:\n"
        "* Age 18-65 years\n"
        "Donor Organ Selection Criteria:\n"
        "* Age \\<=55 years\n"
        "* LVEF \\>=50%\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    assert not any(r["measure"] == "lvef" for r in rows)
    assert not any(r["measure"] == "age" and r["limit"] == 55.0 for r in rows)


def test_double_negation_sbp_and_no_hr_bleed() -> None:
    text = (
        "Exclusion Criteria:\n"
        "* Symptomatic systolic blood pressure (SBP) cannot be managed to ensure SBP \\>100 mmHg\n"
        "* Systolic blood pressure \\<100 mmHg, or a resting heart rate \\>100 beats per minute\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    sbp = [r for r in rows if r["measure"] == "sbp"]
    assert any(r["side"] == "must_have" and r["comparison"] == ">" and r["limit"] == 100.0 for r in sbp)
    assert any(r["side"] == "must_not_have" and r["comparison"] == "<" and r["limit"] == 100.0 for r in sbp)
    assert not any(r["comparison"] == ">" and r["side"] == "must_not_have" for r in sbp)


def test_exported_rules_have_valid_quotes_and_no_person_check_flag() -> None:
    rules = json.loads((EXPORT_DIR / "rules.json").read_text(encoding="utf-8"))
    assert len(rules) > 0
    for r in rules:
        assert isinstance(r["quote"], str) and len(r["quote"]) > 0
        assert r["end_char"] > r["start_char"]
        assert r["checked by a person"] is False
        assert r["checked_by_a_person"] is False


def test_hyphenated_exclusion_header_and_not_exceeding() -> None:
    text = (
        "Inclusion Criteria:\n"
        "* Age 18 years\n"
        "* Minimum age 18 years\n"
        "* Blood pressure not exceeding 170/100 mm Hg\n"
        "Exclusion criteria-Specific to HFpEF\n"
        "13. Chronic Kidney Disease with eGFR \\< 30 mL/min/1.73 m2; serum potassium \\> 5.5 mmol/L\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    ages = [r for r in rows if r["measure"] == "age"]
    assert not any(r["comparison"] == "=" for r in ages)
    assert any(r["comparison"] == ">=" and r["limit"] == 18.0 and r["side"] == "must_have" for r in ages)
    assert any(r["measure"] == "sbp" and r["comparison"] == "<=" and r["limit"] == 170.0 and r["side"] == "must_have" for r in rows)
    assert any(r["measure"] == "dbp" and r["comparison"] == "<=" and r["limit"] == 100.0 and r["side"] == "must_have" for r in rows)
    assert any(r["measure"] == "egfr" and r["section"] == "exclusion" and r["side"] == "must_not_have" and r["limit"] == 30.0 for r in rows)
    assert any(r["measure"] == "potassium" and r["section"] == "exclusion" and r["side"] == "must_not_have" and r["limit"] == 5.5 for r in rows)


def test_stopword_pacing_cockcroft_and_time_window_at_most() -> None:
    text = (
        "Inclusion Criteria:\n"
        "* LVEF \\<= 35% with anticipated \\>40% ventricular pacing\n"
        "* Hospitalization for less than 7 days\n"
        "Exclusion Criteria:\n"
        "* Serum potassium \\> 5.2 mmol/l and creatinine \\>1.5 x ULN\n"
        "* Mean sitting systolic blood pressure >=160 mmHg and/or mean sitting diastolic blood pressure >= 100mmHg\n"
        "* Renal insufficiency (eGFR \\< 30 ml/min per the Cockcroft-Gault formula)\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    assert not any(r["measure"] == "lvef" and r["limit"] == 40.0 for r in rows)
    assert any(r["measure"] == "time_window" and r["comparison"] == "at_most" and r["limit"] == 7.0 for r in rows)
    assert not any(r["measure"] == "potassium" and r["limit"] == 1.5 for r in rows)
    assert not any(r["measure"] == "sbp" and r["limit"] == 100.0 for r in rows)
    assert any(r["measure"] == "dbp" and r["limit"] == 100.0 for r in rows)
    assert any(r["measure"] == "creatinine_clearance" and r["limit"] == 30.0 and r["unit"] == "mL/min" for r in rows)
    assert not any(r["measure"] == "egfr" for r in rows)


def test_rvef_excluded_while_lvef_kept() -> None:
    text = (
        "Inclusion Criteria:\n"
        "* Left ventricular ejection fraction \\<= 25%\n"
        "Exclusion Criteria:\n"
        "* Right ventricular ejection fraction (RVEF) \\< 15%\n"
        "* RV ejection fraction \\< 20%\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    lvefs = [r for r in rows if r["measure"] == "lvef"]
    assert len(lvefs) == 1
    assert lvefs[0]["comparison"] == "<="
    assert lvefs[0]["limit"] == 25.0
    assert lvefs[0]["side"] == "must_have"


def test_compound_and_exclusion_both_orderings_are_conditional() -> None:
    text = (
        "Exclusion Criteria:\n"
        "* Serum potassium \\> 5.2 mmol/l and creatinine \\>1.5 x ULN\n"
        "9. Creatinine (Cr)\\>1.5 mg/dL and estimated glomerular filtration rate (eGFR) \\<60 mL/min/1.73m2\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    pot = [r for r in rows if r["measure"] == "potassium"]
    egfr = [r for r in rows if r["measure"] == "egfr"]
    assert len(pot) == 1
    assert pot[0]["is_conditional_or_alternative"] is True
    assert "compound AND" in str(pot[0]["condition_note"])
    assert len(egfr) == 1
    assert egfr[0]["is_conditional_or_alternative"] is True
    assert "compound AND" in str(egfr[0]["condition_note"])


def test_unit_in_quote_and_no_assumed_173_or_mmol() -> None:
    text = (
        "Exclusion Criteria:\n"
        "* eGFR \\< 25 mL/min\n"
        "* eGFR \\< 30\n"
        "* Serum potassium \\> 5.5 mEq/dL\n"
        "* eGFR \\< 20 mL/min/1.73 m2\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    r25 = next(r for r in rows if r["measure"] == "egfr" and r["limit"] == 25.0)
    r30 = next(r for r in rows if r["measure"] == "egfr" and r["limit"] == 30.0)
    r20 = next(r for r in rows if r["measure"] == "egfr" and r["limit"] == 20.0)
    rk = next(r for r in rows if r["measure"] == "potassium")
    assert r25["unit"] == "mL/min" and r25["unit_in_quote"] == "mL/min"
    assert r30["unit"] is None and r30["unit_in_quote"] is None
    assert r20["unit"] == "mL/min/1.73m2" and r20["unit_in_quote"] == "mL/min/1.73 m2"
    assert rk["unit"] == "mEq/dL" and rk["unit_in_quote"] == "mEq/dL"

    exported = json.loads((EXPORT_DIR / "rules.json").read_text(encoding="utf-8"))
    for r in exported:
        uq = r["unit_in_quote"]
        assert uq is None or uq in r["quote"], f"unit_in_quote missing from quote: {r['nct_id']} {uq!r}"
        if r["measure"] == "egfr" and "1.73" not in r["quote"]:
            assert r["unit"] != "mL/min/1.73m2", f"Assumed 1.73 unit on {r['nct_id']}"
        if r["measure"] == "potassium" and "mEq/dL" in r["quote"]:
            assert r["unit"] == "mEq/dL"


def test_diuretic_nonresponsive_and_non_patient_age_fallback_guards() -> None:
    text = (
        "Inclusion Criteria:\n"
        "* Serum NT-proBNP \\>= 800 pg/mL (most recent - less than 3 months old)\n"
        "Exclusion Criteria:\n"
        "* Glomerular Filtration Rate (GFR) \\< 25 ml/min who are non-responsive to diuretic therapy or who are on chronic renal dialysis\n"
        "* Subjects with an active implanted RA or RV lead that is greater than 10 years old\n"
        "* Patients with eGFR \\< 30 mL/min/1.73 m2 (60 days allowed if a proctor is required)\n"
    )
    rows, _ = extract_rules_for_study(_study(text))
    assert not any(r["measure"] == "age" for r in rows)
    e25 = next(r for r in rows if r["measure"] == "egfr" and r["limit"] == 25.0)
    e30 = next(r for r in rows if r["measure"] == "egfr" and r["limit"] == 30.0)
    assert e25["is_conditional_or_alternative"] is True
    assert "diuretic" in str(e25["condition_note"]).lower()
    assert e30["is_conditional_or_alternative"] is False

