"""Contract tests verifying frozen v1 schema compatibility vs 827199c, checksums, and holdouts."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from src import holdout_exclusion as HX

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = REPO_ROOT / "like_you" / "export" / "v1"
DATA_DIR = REPO_ROOT / "like_you" / "data"
SEED_COMMIT = "827199c"

# Exact _collect_keys() snapshot from commit 827199c:like_you/export/v1/*.json
# so shallow CI clones (fetch-depth: 1) still enforce the frozen v1 schema.
FROZEN_SEED_KEYS: dict[str, frozenset[str]] = {
    "trials.json": frozenset({
        "acronym", "cohort_role", "completion_date", "completion_date_type",
        "conditions", "countries", "enrollment_type", "has_results",
        "heart_failure_is_main_condition", "heart_failure_main_reason",
        "in_posted_results_cohort", "last_update_post_date", "lead_sponsor_class",
        "lead_sponsor_name", "n_listed_sites", "name", "nct_id", "official_title",
        "people_enrolled", "phases", "primary_completion_date",
        "primary_completion_date_type", "raw_http_sha256", "registry_url",
        "results_first_post_date", "site_scope", "start_date", "start_date_type",
        "status", "structured_healthy_volunteers", "structured_max_age",
        "structured_min_age", "structured_sex", "structured_std_ages",
        "study_type", "us_only",
    }),
    "rules.json": frozenset({
        "checked by a person", "checked_by_a_person", "cohort_label", "comparison",
        "condition_note", "date_read", "end_char", "is_conditional_or_alternative",
        "limit", "limit_high", "measure", "nct_id", "quote", "reader", "section",
        "side", "start_char", "text_value", "time_window", "unit",
    }),
    "took_part.json": frozenset({
        "age", "age.age_report_status", "age.baseline_total", "age.brackets",
        "age.brackets_tile_cleanly", "age.categorical_measure_title",
        "age.continuous_only_note", "age.full_range_max", "age.full_range_min",
        "age.has_categorical_groups", "age.has_continuous_summary",
        "age.mean_years", "age.median_years", "age.n_classified", "age.n_unknown",
        "age.sd_years", "age.table_total", "age.uninformative_reason",
        "baseline_absent_reason", "baseline_participants", "combinations_found",
        "ethnicity", "ethnicity.baseline_total", "ethnicity.flags",
        "ethnicity.groups", "ethnicity.groups.hispanic_latino",
        "ethnicity.groups.hispanic_latino.count",
        "ethnicity.groups.hispanic_latino.state",
        "ethnicity.groups.not_hispanic_latino",
        "ethnicity.groups.not_hispanic_latino.count",
        "ethnicity.groups.not_hispanic_latino.state",
        "ethnicity.groups.unknown_not_reported",
        "ethnicity.groups.unknown_not_reported.count",
        "ethnicity.groups.unknown_not_reported.state",
        "ethnicity.known_total", "ethnicity.reported", "ethnicity.table_total",
        "ethnicity.unknown_explicit", "ethnicity.unknown_inferred_by_extractor",
        "has_results", "nct_id", "race", "race.baseline_total", "race.flags",
        "race.groups", "race.groups.american_indian_alaska_native",
        "race.groups.american_indian_alaska_native.count",
        "race.groups.american_indian_alaska_native.state", "race.groups.asian",
        "race.groups.asian.count", "race.groups.asian.state",
        "race.groups.black_african_american",
        "race.groups.black_african_american.count",
        "race.groups.black_african_american.state",
        "race.groups.more_than_one_race",
        "race.groups.more_than_one_race.count",
        "race.groups.more_than_one_race.state",
        "race.groups.native_hawaiian_pacific_islander",
        "race.groups.native_hawaiian_pacific_islander.count",
        "race.groups.native_hawaiian_pacific_islander.state", "race.groups.other",
        "race.groups.other.count", "race.groups.other.state",
        "race.groups.unknown_not_reported",
        "race.groups.unknown_not_reported.count",
        "race.groups.unknown_not_reported.state", "race.groups.white",
        "race.groups.white.count", "race.groups.white.state",
        "race.has_joint_sex_counts", "race.known_total", "race.reported",
        "race.table_total", "race.unknown_explicit",
        "race.unknown_inferred_by_extractor", "race.unknown_row_count",
        "reports_any_combination", "sex", "sex.baseline_total",
        "sex.enrollment_minus_parsed", "sex.female", "sex.female.count",
        "sex.female.state", "sex.is_participant_count", "sex.known_total",
        "sex.male", "sex.male.count", "sex.male.state",
        "sex.parser_rules_version", "sex.reported", "sex.sex_report_status",
        "sex.unknown_explicit",
    }),
    "turned_away.json": frozenset({
        "describes_turned_away_people", "flow_status", "has_pre_assignment_note",
        "has_results", "mentions_rescreening", "nct_id", "people_not_enrolled",
        "people_screened", "period1_completed", "period1_drop_withdraw_reasons",
        "period1_started", "pre_assignment_details", "reading_label",
        "reading_status", "reasons", "recruitment_details", "registry_caveat",
        "rescreening_quote", "turned_away_description_fields",
        "turned_away_description_quote",
    }),
    "rule_reach.json": frozenset({
        "by_age", "by_race_ethnicity", "by_sex", "caveats",
        "hf_demographic_shares", "overall", "overlap_note",
        "published_validation", "schema_version",
        "sensitivity_2011_2020_mec_only", "source", "status", "thresholds",
    }),
    "example.json": frozenset({
        "description", "queries", "queries.characteristic", "queries.label",
        "queries.value", "schema_version", "trials", "turned_away_gap",
        "turned_away_gap.note", "turned_away_gap.posted_results_trials_in_export",
        "turned_away_gap.status",
        "turned_away_gap.trials_describing_turned_away_people",
        "turned_away_gap.trials_with_any_pre_assignment_note",
    }),
    "run.json": frozenset({
        "counts", "counts.n_posted_results_cohort",
        "counts.n_recruiting_seed_only", "counts.n_rules",
        "counts.n_took_part_rows", "counts.n_trials",
        "counts.n_turned_away_rows", "export_mode", "files", "generated_at_utc",
        "holdout_exclusion", "holdout_exclusion.excluded_from_universe",
        "holdout_exclusion.holdouts_in_index", "holdout_exclusion.index_sha256",
        "holdout_exclusion.rules_version", "raw_archive_sha256", "raw_fetch_date",
        "reader_version", "rule_error_rates", "schema_version",
        "source_engine_commit", "source_site_commit", "source_site_extracted_at",
    }),
}


def _collect_keys(obj: Any, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            # Skip NCT-ID-keyed and dynamic free-text/subgroup maps where value sets expand from seed-4 to 833.
            if prefix in (
                "trials",
                "overall",
                "by_age",
                "by_sex",
                "by_race_ethnicity",
                "hf_demographic_shares",
                "sensitivity_2011_2020_mec_only",
                "files",
                "period1_drop_withdraw_reasons",
            ):
                continue
            path = f"{prefix}.{k}" if prefix else k
            keys.add(path)
            if isinstance(v, (dict, list)) and k not in (
                "overall",
                "by_age",
                "by_sex",
                "by_race_ethnicity",
                "hf_demographic_shares",
                "sensitivity_2011_2020_mec_only",
                "overlap_note",
                "published_validation",
                "rule_error_rates",
                "period1_drop_withdraw_reasons",
            ):
                keys |= _collect_keys(v, path)
    elif isinstance(obj, list):
        for item in obj:
            keys |= _collect_keys(item, prefix)
    return keys


def test_v1_schema_preserves_all_seed_commit_keys() -> None:
    has_seed_commit = (
        subprocess.run(
            ["git", "cat-file", "-e", f"{SEED_COMMIT}^{{commit}}"],
            cwd=REPO_ROOT,
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )
    for fname, frozen_keys in FROZEN_SEED_KEYS.items():
        if has_seed_commit:
            old_raw = subprocess.run(
                ["git", "show", f"{SEED_COMMIT}:like_you/export/v1/{fname}"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            old_keys = _collect_keys(json.loads(old_raw))
            assert old_keys == frozen_keys, f"FROZEN_SEED_KEYS[{fname!r}] drifted from {SEED_COMMIT}"
        new_obj = json.loads((EXPORT_DIR / fname).read_text(encoding="utf-8"))
        new_keys = _collect_keys(new_obj)
        missing = sorted(frozen_keys - new_keys)
        assert not missing, f"{fname} dropped/renamed keys from {SEED_COMMIT}: {missing}"


def test_run_json_checksums_and_counts_match_files() -> None:
    run = json.loads((EXPORT_DIR / "run.json").read_text(encoding="utf-8"))
    assert run["export_mode"] == "full_833"
    assert run["counts"]["n_trials"] == 833
    assert run["counts"]["n_posted_results_cohort"] == 830
    assert run["counts"]["n_recruiting_seed_only"] == 3
    for fname, meta in run["files"].items():
        raw = (EXPORT_DIR / fname).read_bytes()
        assert len(raw) == meta["bytes"], f"{fname} byte size mismatch"
        assert hashlib.sha256(raw).hexdigest() == meta["sha256"], f"{fname} sha256 mismatch"


def test_no_holdout_ids_in_like_you_outputs() -> None:
    idx_path = Path("/tmp/plan_part0_check/outcomes_index.json")
    if not idx_path.is_file():
        return
    h_index = HX.load_holdout_index(idx_path)
    HX.refuse_holdout_mentions(EXPORT_DIR, h_index)
    HX.refuse_holdout_mentions(DATA_DIR, h_index)


def test_shipped_audit_matches_frozen_reader_and_is_disjoint() -> None:
    import random

    audit_path = DATA_DIR / "rule_audit_60_shipped.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    reader_sha = hashlib.sha256((REPO_ROOT / "like_you" / "rules_reader.py").read_bytes()).hexdigest()
    assert audit["reader_file_sha256"] == reader_sha
    assert audit["reader_version_scored"] == "like_you_rules_reader/1.3.0"
    assert audit["reading_label"] == "read by AI, not checked by a person"
    assert audit["n_trials"] == 60
    assert audit["time_window"]["status"] == "not reliable, don't use"

    trials = json.loads((EXPORT_DIR / "trials.json").read_text(encoding="utf-8"))
    posted = sorted(t["nct_id"] for t in trials if t["in_posted_results_cohort"])
    assert len(posted) == 830
    used_120 = set(random.Random(20261226).sample(posted, 120))
    rem_710 = [n for n in posted if n not in used_120]
    used_60 = set(random.Random(20261227).sample(rem_710, 60))
    shipped_60 = set(audit["sampled_nct_ids"])
    assert len(shipped_60) == 60
    assert not (used_120 & used_60)
    assert not (used_120 & shipped_60)
    assert not (used_60 & shipped_60)
    assert len(used_120 | used_60 | shipped_60) == 240
    assert shipped_60 <= set(posted)

    schema_text = (EXPORT_DIR / "SCHEMA.md").read_text(encoding="utf-8")
    assert "not reliable, don't use" in schema_text
    assert "check the quote first" in schema_text
    for lim_tok, all_tok in (
        ("9/20", "9/60"),
        ("2/6", "2/60"),
        ("4/10", "4/60"),
        ("4/24", "5/60"),
        ("7/40", "8/60"),
    ):
        assert schema_text.index(lim_tok) < schema_text.index(all_tok), (lim_tok, all_tok)
    run = json.loads((EXPORT_DIR / "run.json").read_text(encoding="utf-8"))
    assert run["measure_reliability"] == {
        "age": "check the quote first",
        "dbp": "not reliable, don't use",
        "language": "not reliable, don't use",
        "lvef": "check the quote first",
        "sbp": "not reliable, don't use",
        "time_window": "not reliable, don't use",
    }
    notes = run["measure_reliability_notes"]
    expected_pairs = {
        "sbp": ("9/20", "9/60"),
        "dbp": ("2/6", "2/60"),
        "language": ("4/10", "4/60"),
        "lvef": ("4/24", "5/60"),
        "age": ("7/40", "8/60"),
    }
    for m_key, (lim_tok, all_tok) in expected_pairs.items():
        entry = notes[m_key]
        assert entry["errors_with_limit"] == lim_tok
        assert entry["errors_all_studies"] == all_tok
        assert entry["status"] == run["measure_reliability"][m_key]
        assert entry["summary"].index(lim_tok) < entry["summary"].index(all_tok)
    assert notes["time_window"]["status"] == "not reliable, don't use"
    assert notes["time_window"]["errors_with_limit"] is None
    assert notes["time_window"]["errors_all_studies"] == "21/60"
    assert "shipped_validation_60" in run["rule_error_rates"]
    assert run["rule_error_rates"]["shipped_validation_60"]["egfr"]["all_60_trials"]["trial_error"]["k"] == 1


def test_quote_plain_rebuilds_from_every_rule_quote() -> None:
    from like_you.quote_plain import make_quote_plain, split_leading_list_marker

    rules = json.loads((EXPORT_DIR / "rules.json").read_text(encoding="utf-8"))
    assert len(rules) == 4622
    for r in rules:
        q = r["quote"]
        qp = r["quote_plain"]
        pref, body = split_leading_list_marker(q)
        assert pref + body == q, f"Prefix split changed quote for {r['nct_id']}"
        assert body.replace("\\", "") == qp, f"quote_plain altered text for {r['nct_id']}"
        assert make_quote_plain(q) == qp
        assert "\\" not in qp
        if r["unit_in_quote"] is not None:
            assert r["unit_in_quote"] in q

    # Edge cases: preserve numeric quantities, prose starting with A/a, strip list markers and backslashes only.
    assert make_quote_plain("18 years of age or older") == "18 years of age or older"
    assert make_quote_plain("30 </= eGFR </= 60") == "30 </= eGFR </= 60"
    assert make_quote_plain("6 months prior") == "6 months prior"
    assert make_quote_plain("12-lead ECG") == "12-lead ECG"
    assert make_quote_plain("A Heart Failure diagnosis") == "A Heart Failure diagnosis"
    assert make_quote_plain("* 1\\) eGFR \\< 30 mL/min") == "eGFR < 30 mL/min"
    assert make_quote_plain("1 eGFR \\< 30 mL/min") == "eGFR < 30 mL/min"
    assert make_quote_plain("iii. - Age \\> 18") == "Age > 18"
    assert make_quote_plain("(\\*\\*)e.g., MOLST") == "e.g., MOLST"
    assert make_quote_plain("●Healthy normal") == "Healthy normal"

    schema_text = (EXPORT_DIR / "SCHEMA.md").read_text(encoding="utf-8")
    for field in ("`rules.json[].quote_plain`", "`rules.json[].unit_in_quote`", "`rules.json[].is_alternative_pathway`"):
        assert field in schema_text


def test_papers_screening_100_contract() -> None:
    import re

    p = DATA_DIR / "papers_screening_100.json"
    raw = p.read_text(encoding="utf-8")
    assert "\u2014" not in raw
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", raw)
    data = json.loads(raw)
    assert data["reading_label"] == "read by AI, not checked by a person"
    assert data["seed"] == 20261230
    assert data["sampling_frame_n"] == 700
    assert data["sample_n"] == 100
    assert len(data["trials"]) == 100
    oc = data["outcome_counts"]
    assert oc["no_main_results_paper_found"] + oc["paper_found_no_free_pmc_full_text"] + oc["pmc_full_text_read"] == 100
    assert oc["pmc_full_text_read"] == 25
    assert data["findings_among_pmc_readable"]["describes_not_enrolled_age_sex_or_race_direct"]["n"] == 25
    assert data["findings_among_pmc_readable"]["describes_not_enrolled_age_sex_or_race_direct"]["k"] == 0
    assert data["page_wording_rule"]["triggered_change_to_often"] is False
    for row in data["trials"]:
        if row["outcome_group"] == "pmc_full_text_read":
            assert row["pmc_xml_sha256"] and len(row["pmc_xml_sha256"]) == 64
            assert row["reading"] is not None
        else:
            assert row["reading"] is None


def test_human_check_csv_contract() -> None:
    import csv

    p = REPO_ROOT / "like_you" / "human_check.csv"
    with p.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == [
            "study_number",
            "link",
            "exact_quote",
            "what_the_reader_took",
            "right_or_wrong",
            "the_correct_value",
            "who_checked",
            "date",
        ]
        rows = list(reader)
    assert len(rows) == 60
    kidney_n = sum(1 for r in rows[:25] if ("eGFR" in r["what_the_reader_took"] or "creatinine clearance" in r["what_the_reader_took"]))
    lvef_n = sum(1 for r in rows[25:40] if "left ventricular ejection fraction" in r["what_the_reader_took"])
    k_n = sum(1 for r in rows[40:50] if "blood potassium" in r["what_the_reader_took"])
    bp_n = sum(1 for r in rows[50:60] if "blood pressure" in r["what_the_reader_took"])
    assert (kidney_n, lvef_n, k_n, bp_n) == (25, 15, 10, 10)
    for r in rows:
        assert r["link"] == f"https://clinicaltrials.gov/study/{r['study_number']}"
        assert r["right_or_wrong"] == ""
        assert r["the_correct_value"] == ""
        assert r["who_checked"] == ""
        assert r["date"] == ""
        assert "\u2014" not in r["what_the_reader_took"]
        if "1.73" in r["what_the_reader_took"]:
            assert "1.73" in r["exact_quote"], f"Assumed 1.73 in human_check.csv for {r['study_number']}"
