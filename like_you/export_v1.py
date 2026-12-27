"""Part 8: Build like_you/export/v1/ contract files (seed-4 early commit or full 833 set)."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from like_you.classifier import build_example_payload, load_nhanes_results
from like_you.cohort import (
    DEFAULT_HOLDOUT_PATH,
    build_trial_row,
    load_saved_manifest,
    load_saved_studies,
)
from like_you.quote_plain import make_quote_plain
from like_you.rules_reader import DEFAULT_DATE_READ, READER_VERSION, extract_rules_for_study
from like_you.took_part import extract_took_part
from like_you.turned_away import extract_turned_away, load_ai_readings
from src import holdout_exclusion as HX

SEED_4_IDS: tuple[str, ...] = ("NCT04435626", "NCT06033950", "NCT06008197", "NCT06024746")
EXPORT_DIR = REPO_ROOT / "like_you" / "export" / "v1"
DATA_DIR = REPO_ROOT / "like_you" / "data"

SCHEMA_MD = """# Export Schema: `like_you/export/v1/`

Plain-English contract between `civicsample-engine` (producer) and the consumer app.
Once committed with the four seed trials, no field may be renamed or removed in `v1`;
optional fields may be added. Breaking changes require `v2`.

All JSON files use UTF-8 encoding. Missing or unreported values are `null`, never `0`.
A value of `0` means the source explicitly posted zero.

## Files

1. `trials.json` (array of trial objects)
   - `nct_id`: ClinicalTrials.gov identifier (`NCT` + 8 digits).
   - `acronym`: short study name if posted, else `null`.
   - `name`: brief study title.
   - `official_title`: full official title if posted.
   - `status`: registry overall status (for example `COMPLETED`, `TERMINATED`, `RECRUITING`).
   - `study_type`: `INTERVENTIONAL` or `OBSERVATIONAL`.
   - `phases`: list of phase strings.
   - `has_results`: boolean (`true` if posted results exist on ClinicalTrials.gov).
   - `in_posted_results_cohort`: boolean (`true` for the 830 trials from pinned site commit `e132699`, `false` for the 3 recruiting seed trials fetched separately).
   - `cohort_role`: `"posted_results_hf"` or `"recruiting_seed_only"`.
   - `start_date`, `primary_completion_date`, `completion_date`, `results_first_post_date`, `last_update_post_date`: registry date strings or `null`.
   - `start_date_type`, `primary_completion_date_type`, `completion_date_type`: `ACTUAL`, `ESTIMATED`, or `null`.
   - `conditions`: list of condition strings.
   - `heart_failure_is_main_condition`: `"yes"` or `"no"` per `PLAN.md`.
   - `heart_failure_main_reason`: reason code for the main-condition flag.
   - `lead_sponsor_name`, `lead_sponsor_class`: registry lead sponsor metadata.
   - `countries`: sorted unique country names of listed facilities.
   - `n_listed_sites`: count of listed facility entries.
   - `site_scope`: `"us_only"`, `"multinational_including_us"`, `"non_us_only"`, or `"no_sites_listed"`.
   - `us_only`: boolean (`true` only when every listed site is in the United States).
   - `people_enrolled`: registered enrollment count (people), or `null`.
   - `enrollment_type`: `ACTUAL`, `ESTIMATED`, or `null`.
   - `structured_sex`, `structured_min_age`, `structured_max_age`, `structured_std_ages`, `structured_healthy_volunteers`: registry structured eligibility fields.
   - `registry_url`: link to the ClinicalTrials.gov study page.
   - `raw_http_sha256`: SHA-256 of the raw HTTP study JSON before contact redaction.

2. `rules.json` (array of rule objects)
   - `nct_id`: study identifier.
   - `quote`: exact verbatim substring from `eligibilityCriteria`.
   - `start_char`, `end_char`: character offsets satisfying `raw_text[start_char:end_char] == quote`.
   - `section`: `"inclusion"`, `"exclusion"`, or `"unheaded"`.
   - `cohort_label`: cohort header if multi-cohort, else `null`.
   - `measure`: `"egfr"`, `"creatinine_clearance"`, `"potassium"`, `"lvef"`, `"age"`, `"sbp"`, `"dbp"`, `"language"`, or `"time_window"`. Shipped `v1.3.0` 60-study blind audit reliability labels (rate among studies with a limit first, then all 60 studies):
     - **not reliable, don't use:** `sbp` (`9/20` with a limit; `9/60` studies), `dbp` (`2/6` with a limit; `2/60` studies), `language` (`4/10` with a limit; `4/60` studies), `time_window` (`21/60` studies in prior validation; excluded from `place_trial` and the shipped `v1.3.0` audit).
     - **check the quote first:** `lvef` (`4/24` with a limit; `5/60` studies), `age` (`7/40` with a limit; `8/60` studies).
     - **Other audited measures:** `potassium` (`0/7` with a limit; `0/60` studies), `egfr` (`1/17` with a limit, conditionality only; `1/60` studies), `creatinine_clearance` (`1/1` with a limit, conditionality only; `1/60` studies).
   - `comparison`: `"<"`, `"<="`, `">"`, `">="`, `"="`, `"between"`, `"within"`, `"at_least"`, or `"text_rule"`.
   - `limit`: lower or single numeric bound, or `null`.
   - `limit_high`: upper bound for `"between"` ranges, or `null`.
   - `text_value`: text summary for language or time-window rows, or `null`.
   - `unit`: `"mL/min/1.73m2"`, `"mL/min"`, `"mmol/L"`, `"mEq/L"`, `"%"`, `"years"`, `"mmHg"`, `"days"`, `"weeks"`, `"months"`, `"years"`, `"hours"`, or `null`.
   - `side`: `"must_have"` or `"must_not_have"`.
   - `is_conditional_or_alternative`: boolean (true when conditional on medication, prior history, or subgroup).
   - `condition_note`: short text describing the condition if true, else `null`.
   - `time_window`: attached time-window phrase if present, else `null`. **Note on `measure == "time_window"` rows:** not reliable, don't use (`21/60` studies, `35.0%`, 95% CI `23.1%` to `48.4%`, in the prior 60-trial validation; excluded from `place_trial` and the shipped `v1.3.0` audit).
   - `reader`: software reader version string.
   - `date_read`: ISO date read.
   - `"checked by a person"`: always `false` in this export.
   - `checked_by_a_person`: snake_case mirror of `"checked by a person"`, always `false`.

3. `took_part.json` (array of per-trial participation objects)
   - `nct_id`, `has_results`, `baseline_participants`, `baseline_absent_reason`.
   - `sex`: `reported`, `sex_report_status`, `is_participant_count`, `female` (`{count, state}`), `male` (`{count, state}`), `unknown_explicit`, `known_total`, `baseline_total`, `enrollment_minus_parsed`, `parser_rules_version`.
   - `race`: `reported`, `groups` (each OMB category `{count, state}` where `state` is `"reported_value"`, `"posted_zero"`, `"category_not_listed"`, or `"not_reported"`), `table_total`, `known_total`, `baseline_total`, `unknown_explicit`, `unknown_inferred_by_extractor`, `unknown_row_count`, `has_joint_sex_counts`, `flags`.
   - `ethnicity`: same structure as `race` for `hispanic_latino`, `not_hispanic_latino`, `unknown_not_reported`.
   - `age`: `age_report_status`, `has_categorical_groups`, `categorical_measure_title`, `brackets` (`label`, `lo_years`, `hi_years`, `hi_open`, `width_years`, `count`, `count_min`, `count_max`, `state`), `brackets_tile_cleanly`, `n_classified`, `n_unknown`, `table_total`, `baseline_total`, `continuous_only_note`, `has_continuous_summary`, continuous summary fields, `uninformative_reason`.
   - `reports_any_combination`: boolean (`true` if any baseline measure crosses two or more demographic characteristics).
   - `combinations_found`: list of detected cross-tabulated baseline measures.

4. `turned_away.json` (array of per-trial participant flow objects)
   - `nct_id`, `has_results`, `flow_status`, `has_pre_assignment_note`.
   - `pre_assignment_details`, `recruitment_details`: verbatim registry strings or `null`.
   - `period1_started`, `period1_completed`, `period1_drop_withdraw_reasons`: post-assignment Period 1 flow from `feasibility/`.
   - `people_screened`, `people_not_enrolled`: integer counts when stated in pre-assignment notes, else `null`.
   - `reasons`: list of `{category, quote}` using the fixed 7 categories (`a_test_result`, `another_illness`, `a_medicine`, `chose_not_to_join`, `couldnt_get_there_or_cost`, `other`, `not_stated`).
   - `mentions_rescreening`, `rescreening_quote`.
   - `describes_turned_away_people`, `turned_away_description_fields`, `turned_away_description_quote`.
   - `reading_status`: `"read_by_ai"`, `"no_note_posted"`, `"no_posted_results"`, or `"note_pending_reading"`.
   - `reading_label`: `"read by AI, not checked by a person"` when AI-read, else `null`.
   - `registry_caveat`: explicit reminder that registry silence does not mean site logs or papers lack data.

5. `rule_reach.json` (object)
   - `status`: `"pending_part_6"` in the early four-trial seed export, `"complete"` in the full export.
   - `source`: CDC NHANES cycles, survey years, equation (`CKD-EPI 2021` race-free creatinine equation), and suppression standard (NCHS Vital Health Stat 2(175)).
   - `caveats`: explicit notes on self-reported heart failure, single creatinine lab, age top-coding at 80, and exclusion of nursing home residents.
   - `thresholds`: `[20, 25, 30, 45, 60]` (mL/min/1.73 m2).
   - `overall`: estimates for each cutoff with 95% Korn-Graubard CIs and suppression flags (`estimate`, `ci_low`, `ci_high` are `null` whenever `suppressed` is `true`).
   - `by_age`, `by_sex`, `by_race_ethnicity`: stratified estimates with the same schema.
   - `hf_demographic_shares`: US adult heart failure shares used for US-only `FEW` comparisons.
   - `overlap_note`: plain statement on whether subgroup confidence intervals overlap too much to claim differences.
   - `published_validation`: comparison against Walther et al. (2022) on NHANES 2011 to 2018.

6. `example.json` (object)
   - Worked single-characteristic checks (`sex=female`, `age=78`, `lvef=32`, `kidney=23`, `kidney=29`, `potassium=4.6`, `potassium=4.7`) keyed by `nct_id`, with `turned_away_gap` beside them.

7. `run.json` (object)
   - Export metadata: `schema_version`, `export_mode`, `generated_at_utc`, `source_site_commit`, `source_engine_commit`, `raw_fetch_date`, `raw_archive_sha256`, `reader_version`, `holdout_exclusion`, `rule_error_rates`, `counts`, `files` (byte sizes and SHA-256 checksums of every file in this folder).
"""


def _write_json(path: Path, data: Any) -> tuple[str, int]:
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    raw = text.encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest(), len(raw)


def _load_rule_error_rates() -> dict[str, Any]:
    rates: dict[str, Any] = {}
    p120 = DATA_DIR / "rule_audit_120_results.json"
    p60 = DATA_DIR / "rule_audit_60_validation.json"
    pshipped = DATA_DIR / "rule_audit_60_shipped.json"
    if p120.is_file():
        rates["audit_120"] = json.loads(p120.read_text(encoding="utf-8")).get("summary")
    if p60.is_file():
        rates["validation_60"] = json.loads(p60.read_text(encoding="utf-8")).get("summary")
    if pshipped.is_file():
        rates["shipped_validation_60"] = json.loads(pshipped.read_text(encoding="utf-8")).get("summary")
    return rates


def build_export(*, seed_4_only: bool) -> dict[str, Any]:
    """Generate all files under like_you/export/v1/."""
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    raw_manifest = load_saved_manifest()
    target_ids = set(SEED_4_IDS) if seed_4_only else None
    studies = load_saved_studies(nct_ids=target_ids, verify_checksum=True)
    if seed_4_only and len(studies) != 4:
        raise RuntimeError(f"Expected 4 seed studies, got {len(studies)}")

    ai_readings = load_ai_readings()
    nhanes = load_nhanes_results() if not seed_4_only else None

    trials_rows: list[dict[str, Any]] = []
    rules_rows: list[dict[str, Any]] = []
    took_part_rows: list[dict[str, Any]] = []
    turned_away_rows: list[dict[str, Any]] = []
    bundles_by_id: dict[str, dict[str, Any]] = {}

    for study in studies:
        tr = build_trial_row(study)
        ru, elig_summary = extract_rules_for_study(study, date_read=DEFAULT_DATE_READ)
        for row in ru:
            row["quote_plain"] = make_quote_plain(row["quote"])
        tr["has_qualitative_renal_exclusion"] = bool(elig_summary.get("has_qualitative_renal_exclusion"))
        tp = extract_took_part(study, snapshot_date=raw_manifest.get("fetch_date", DEFAULT_DATE_READ))
        ta = extract_turned_away(study, ai_readings=ai_readings)
        trials_rows.append(tr)
        rules_rows.extend(ru)
        took_part_rows.append(tp)
        turned_away_rows.append(ta)
        bundles_by_id[tr["nct_id"]] = {
            "trial": tr,
            "rules": ru,
            "took_part": tp,
            "has_qualitative_renal_exclusion": tr["has_qualitative_renal_exclusion"],
        }

    # Build rule_reach.json payload matching fixed v1 schema whether pending or complete.
    if nhanes is not None:
        rule_reach_payload = {
            "schema_version": "like_you_rule_reach/1.0",
            "status": "complete",
            "source": nhanes.get("source"),
            "caveats": nhanes.get("caveats"),
            "thresholds": nhanes.get("thresholds", [20, 25, 30, 45, 60]),
            "overall": nhanes.get("egfr_exclusion_overall"),
            "by_age": nhanes.get("egfr_exclusion_by_age"),
            "by_sex": nhanes.get("egfr_exclusion_by_sex"),
            "by_race_ethnicity": nhanes.get("egfr_exclusion_by_race_ethnicity"),
            "hf_demographic_shares": nhanes.get("hf_demographic_shares"),
            "sensitivity_2011_2020_mec_only": nhanes.get("sensitivity_2011_2020_mec_only"),
            "overlap_note": nhanes.get("overlap_note"),
            "published_validation": nhanes.get("published_validation"),
        }
    else:
        rule_reach_payload = {
            "schema_version": "like_you_rule_reach/1.0",
            "status": "pending_part_6",
            "source": "CDC NHANES 2011-2023 (pending full Part 6 run)",
            "caveats": [
                "Heart failure is self-reported (MCQ160B).",
                "NHANES excludes people in nursing homes and other institutions.",
                "Single creatinine measurement rather than chronic 3-month confirmation.",
                "Age is top-coded at 80 years in public NHANES files.",
            ],
            "thresholds": [20, 25, 30, 45, 60],
            "overall": {},
            "by_age": {},
            "by_sex": {},
            "by_race_ethnicity": {},
            "hf_demographic_shares": {},
            "sensitivity_2011_2020_mec_only": {},
            "overlap_note": "Pending Part 6 calculation.",
            "published_validation": None,
        }

    # Cohort-wide turned-away gap summary attached to example.json.
    posted_ta = [r for r in turned_away_rows if r["has_results"]]
    n_desc_ta = sum(1 for r in posted_ta if r.get("describes_turned_away_people") is True)
    deducible_sex_ids = ["NCT01375673"] if any(r["nct_id"] == "NCT01375673" for r in posted_ta) else []
    turned_away_gap = {
        "posted_results_trials_in_export": len(posted_ta),
        "trials_with_any_pre_assignment_note": sum(1 for r in posted_ta if r.get("has_pre_assignment_note")),
        "trials_describing_turned_away_people": n_desc_ta,
        "screened_pool_sex_deducible_trials": deducible_sex_ids,
        "status": "seed_subset_only" if seed_4_only else "full_cohort",
        "note": (
            "Public registry records rarely describe who was turned away before enrollment; "
            "site screening logs or published papers may contain more detail. "
            "In NCT01375673, recruitmentDetails reports 15 of 98 screened patients were female "
            "and baseline Sex reports 0 Female and 14 Male enrolled, allowing deduction that all "
            "15 screened women were not enrolled."
        ),
    }

    example_targets = list(SEED_4_IDS)
    example_payload = build_example_payload(
        bundles_by_id,
        nhanes=nhanes,
        turned_away_gap=turned_away_gap,
        target_nct_ids=example_targets,
    )

    files_meta: dict[str, dict[str, Any]] = {}
    for fname, payload in (
        ("trials.json", trials_rows),
        ("rules.json", rules_rows),
        ("took_part.json", took_part_rows),
        ("turned_away.json", turned_away_rows),
        ("rule_reach.json", rule_reach_payload),
        ("example.json", example_payload),
    ):
        sha, size = _write_json(EXPORT_DIR / fname, payload)
        files_meta[fname] = {"sha256": sha, "bytes": size}

    schema_text = SCHEMA_MD.strip() + (
        "\n\n## Optional Additive Fields (v1-compatible)\n\n"
        "- `rules.json[].unit_in_quote`: exact unit substring written inside `quote` (preserving source spellings such as `mL/min` without `1.73`, or `mEq/dL`), or `null` when no unit appears in `quote`. Consumers should display `unit_in_quote` rather than assuming `mL/min/1.73m2`.\n"
        "- `rules.json[].quote_plain`: plain display copy of `quote` built by `like_you/quote_plain.py` by removing only leading list markers (bullets, numbered/lettered/roman markers, footnote markers) and backslash escapes (`\\`), changing nothing else (`prefix + body == quote` and `body.replace('\\\\', '') == quote_plain`).\n"
        "- `rules.json[].is_alternative_pathway`: boolean indicating an `OR` alternative inclusion branch (distinct from `is_conditional_or_alternative`).\n"
        "- `run.json.measure_reliability`: reliability status map flagging `sbp` (`9/20` with a limit; `9/60` studies), `dbp` (`2/6` with a limit; `2/60` studies), `language` (`4/10` with a limit; `4/60` studies), and `time_window` (`21/60` studies in prior validation) as `\"not reliable, don't use\"`, and flagging `lvef` (`4/24` with a limit; `5/60` studies) and `age` (`7/40` with a limit; `8/60` studies) as `\"check the quote first\"`.\n"
        "- `run.json.measure_reliability_notes`: per-measure status and error rates showing the rate among studies with a limit first and all 60 studies second.\n"
        "- `run.json.papers_screening_100`: summary of the 100-study PubMed and free PMC full-text check (`seed = 20261230`, 3 mutually exclusive outcome groups, readable findings).\n"
        "- `run.json.human_check_csv`: seed, row count, byte size, and SHA-256 of `like_you/human_check.csv` (human review columns strictly blank).\n"
        "- `trials.json[].has_qualitative_renal_exclusion`: boolean indicating qualitative kidney/renal exclusion text without a numeric eGFR limit (used by `place_trial` to return `CAN'T TELL`).\n"
        "- `example.json.turned_away_gap.screened_pool_sex_deducible_trials`: list of trials where flow notes report sex of the screened pool and baseline reports 0 of that sex enrolled (`[\"NCT01375673\"]`).\n"
        "- `run.json.turned_away_audit_100`: blind 100-trial flow-note re-read agreement summary (`seed = 20261228`).\n"
        "- `run.json.main_condition_summary`: side-by-side counts for all 830 posted-results heart failure trials vs the subset where `heart_failure_is_main_condition == \"yes\"`."
    )
    schema_bytes = (schema_text + "\n").encode("utf-8")
    (EXPORT_DIR / "SCHEMA.md").write_bytes(schema_bytes)
    files_meta["SCHEMA.md"] = {
        "sha256": hashlib.sha256(schema_bytes).hexdigest(),
        "bytes": len(schema_bytes),
    }

    p_ta_audit = DATA_DIR / "turned_away_audit_100.json"
    ta_audit_summary = None
    if not seed_4_only and p_ta_audit.is_file():
        ta_audit = json.loads(p_ta_audit.read_text(encoding="utf-8"))
        ta_audit_summary = {
            "seed": ta_audit.get("seed"),
            "n_trials": ta_audit.get("n_trials"),
            "n_with_notes": ta_audit.get("n_with_notes"),
            "agreement_all_100": ta_audit.get("agreement_all_100"),
            "agreement_non_empty_notes": ta_audit.get("agreement_non_empty_notes"),
            "reading_label": ta_audit.get("reading_label"),
        }

    def _subset_counts(subset_trials: list[dict[str, Any]]) -> dict[str, int]:
        ids = {t["nct_id"] for t in subset_trials}
        tp_sub = [r for r in took_part_rows if r["nct_id"] in ids]
        ta_sub = [r for r in turned_away_rows if r["nct_id"] in ids]
        egfr_ids = {r["nct_id"] for r in rules_rows if r["nct_id"] in ids and r["measure"] == "egfr" and not r["is_conditional_or_alternative"]}
        return {
            "n_trials": len(subset_trials),
            "n_us_only": sum(1 for t in subset_trials if t["us_only"]),
            "n_unconditional_egfr_rule": len(egfr_ids),
            "n_sex_reported": sum(1 for r in tp_sub if r["sex"]["reported"]),
            "n_race_reported": sum(1 for r in tp_sub if r["race"]["reported"]),
            "n_ethnicity_reported": sum(1 for r in tp_sub if r["ethnicity"]["reported"]),
            "n_age_categorical": sum(1 for r in tp_sub if r["age"]["has_categorical_groups"]),
            "n_age_continuous_only": sum(1 for r in tp_sub if r["age"]["age_report_status"] == "reported_continuous_only"),
            "n_reports_any_combination": sum(1 for r in tp_sub if r["reports_any_combination"]),
            "n_describes_turned_away_directly": sum(1 for r in ta_sub if r.get("describes_turned_away_people") is True),
        }

    posted_trials = [t for t in trials_rows if t["in_posted_results_cohort"]]
    main_hf_trials = [t for t in posted_trials if t["heart_failure_is_main_condition"] == "yes"]

    p_papers = DATA_DIR / "papers_screening_100.json"
    papers_summary = None
    if not seed_4_only and p_papers.is_file():
        ps_data = json.loads(p_papers.read_text(encoding="utf-8"))
        papers_summary = {
            "seed": ps_data.get("seed"),
            "sample_n": ps_data.get("sample_n"),
            "outcome_counts": ps_data.get("outcome_counts"),
            "findings_among_pmc_readable": ps_data.get("findings_among_pmc_readable"),
            "reading_label": ps_data.get("reading_label"),
        }

    p_hc = REPO_ROOT / "like_you" / "human_check.csv"
    hc_meta = None
    if not seed_4_only and p_hc.is_file():
        hc_bytes = p_hc.read_bytes()
        hc_meta = {
            "path": "like_you/human_check.csv",
            "seed": 20261231,
            "rows": 60,
            "bytes": len(hc_bytes),
            "sha256": hashlib.sha256(hc_bytes).hexdigest(),
            "human_columns_blank": True,
        }

    run_payload = {
        "schema_version": "like_you_export_run/1.0",
        "export_mode": "seed_4_schema_commit" if seed_4_only else "full_833",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_site_commit": raw_manifest["source_site_commit"],
        "source_site_extracted_at": raw_manifest["source_site_extracted_at"],
        "source_engine_commit": raw_manifest["source_engine_commit"],
        "raw_fetch_date": raw_manifest["fetch_date"],
        "raw_archive_sha256": raw_manifest["files"]["raw_studies.jsonl.gz"]["sha256"],
        "reader_version": READER_VERSION,
        "holdout_exclusion": raw_manifest["holdout_exclusion"],
        "rule_error_rates": {} if seed_4_only else _load_rule_error_rates(),
        "measure_reliability": {
            "age": "check the quote first",
            "dbp": "not reliable, don't use",
            "language": "not reliable, don't use",
            "lvef": "check the quote first",
            "sbp": "not reliable, don't use",
            "time_window": "not reliable, don't use",
        },
        "measure_reliability_notes": {
            "age": {
                "status": "check the quote first",
                "errors_with_limit": "7/40",
                "errors_all_studies": "8/60",
                "summary": "check the quote first (7/40 with a limit; 8/60 studies)",
            },
            "dbp": {
                "status": "not reliable, don't use",
                "errors_with_limit": "2/6",
                "errors_all_studies": "2/60",
                "summary": "not reliable, don't use (2/6 with a limit; 2/60 studies)",
            },
            "language": {
                "status": "not reliable, don't use",
                "errors_with_limit": "4/10",
                "errors_all_studies": "4/60",
                "summary": "not reliable, don't use (4/10 with a limit; 4/60 studies)",
            },
            "lvef": {
                "status": "check the quote first",
                "errors_with_limit": "4/24",
                "errors_all_studies": "5/60",
                "summary": "check the quote first (4/24 with a limit; 5/60 studies)",
            },
            "sbp": {
                "status": "not reliable, don't use",
                "errors_with_limit": "9/20",
                "errors_all_studies": "9/60",
                "summary": "not reliable, don't use (9/20 with a limit; 9/60 studies)",
            },
            "time_window": {
                "status": "not reliable, don't use",
                "errors_with_limit": None,
                "errors_all_studies": "21/60",
                "summary": "not reliable, don't use (21/60 studies in prior validation; not re-scored in shipped v1.3.0 audit)",
            },
        },
        "turned_away_audit_100": ta_audit_summary,
        "papers_screening_100": papers_summary,
        "human_check_csv": hc_meta,
        "main_condition_summary": None if seed_4_only else {
            "all_posted_hf": _subset_counts(posted_trials),
            "main_hf_yes": _subset_counts(main_hf_trials),
        },
        "counts": {
            "n_trials": len(trials_rows),
            "n_posted_results_cohort": sum(1 for r in trials_rows if r["in_posted_results_cohort"]),
            "n_recruiting_seed_only": sum(1 for r in trials_rows if not r["in_posted_results_cohort"]),
            "n_rules": len(rules_rows),
            "n_took_part_rows": len(took_part_rows),
            "n_turned_away_rows": len(turned_away_rows),
        },
        "files": files_meta,
    }
    _write_json(EXPORT_DIR / "run.json", run_payload)

    if DEFAULT_HOLDOUT_PATH.is_file():
        h_index = HX.load_holdout_index(DEFAULT_HOLDOUT_PATH)
        HX.refuse_holdout_mentions(EXPORT_DIR, h_index)

    print(
        f"Exported v1 ({run_payload['export_mode']}): "
        f"{len(trials_rows)} trials, {len(rules_rows)} rules, "
        f"{len(took_part_rows)} took_part, {len(turned_away_rows)} turned_away"
    )
    return run_payload


def main() -> None:
    """CLI entrypoint for building export/v1/."""
    parser = argparse.ArgumentParser(description="Build like_you/export/v1/ data files.")
    parser.add_argument("--seed-4-only", action="store_true", help="Emit only the 4 seed trials.")
    args = parser.parse_args()
    build_export(seed_4_only=args.seed_4_only)


if __name__ == "__main__":
    main()
