# Export Schema: `like_you/export/v1/`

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

## Optional Additive Fields (v1-compatible)

- `rules.json[].unit_in_quote`: exact unit substring written inside `quote` (preserving source spellings such as `mL/min` without `1.73`, or `mEq/dL`), or `null` when no unit appears in `quote`. Consumers should display `unit_in_quote` rather than assuming `mL/min/1.73m2`.
- `rules.json[].quote_plain`: plain display copy of `quote` built by `like_you/quote_plain.py` by removing only leading list markers (bullets, numbered/lettered/roman markers, footnote markers) and backslash escapes (`\`), changing nothing else (`prefix + body == quote` and `body.replace('\\', '') == quote_plain`).
- `rules.json[].is_alternative_pathway`: boolean indicating an `OR` alternative inclusion branch (distinct from `is_conditional_or_alternative`).
- `run.json.measure_reliability`: reliability status map flagging `sbp` (`9/20` with a limit; `9/60` studies), `dbp` (`2/6` with a limit; `2/60` studies), `language` (`4/10` with a limit; `4/60` studies), and `time_window` (`21/60` studies in prior validation) as `"not reliable, don't use"`, and flagging `lvef` (`4/24` with a limit; `5/60` studies) and `age` (`7/40` with a limit; `8/60` studies) as `"check the quote first"`.
- `run.json.measure_reliability_notes`: per-measure status and error rates showing the rate among studies with a limit first and all 60 studies second.
- `run.json.papers_screening_100`: summary of the 100-study PubMed and free PMC full-text check (`seed = 20261230`, 3 mutually exclusive outcome groups, readable findings).
- `run.json.human_check_csv`: seed, row count, byte size, and SHA-256 of `like_you/human_check.csv` (human review columns strictly blank).
- `trials.json[].has_qualitative_renal_exclusion`: boolean indicating qualitative kidney/renal exclusion text without a numeric eGFR limit (used by `place_trial` to return `CAN'T TELL`).
- `example.json.turned_away_gap.screened_pool_sex_deducible_trials`: list of trials where flow notes report sex of the screened pool and baseline reports 0 of that sex enrolled (`["NCT01375673"]`).
- `run.json.turned_away_audit_100`: blind 100-trial flow-note re-read agreement summary (`seed = 20261228`).
- `run.json.main_condition_summary`: side-by-side counts for all 830 posted-results heart failure trials vs the subset where `heart_failure_is_main_condition == "yes"`.
