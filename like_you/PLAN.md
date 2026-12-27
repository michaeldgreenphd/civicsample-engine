# Plan: "Was anyone like you studied? If not, why not?" (Heart Failure)

All definitions, thresholds, sampling seeds, and exclusion rules in this document are fixed before running full extraction and analysis on the cohort. Any later change must be added only under the Amendment Log at the end with the date and reason.

## 1. Pinned Inputs and Confirmed Baseline Numbers

- Site repository: `clinical-trial-populations` pinned at commit `e132699`.
  - Extraction stamp across `data/demographics.part1.json.gz` through `data/demographics.part8.json.gz`: `2026-12-20T11:54:21.075310+00:00`.
  - Total trials with posted results across `part1` through `part8`: **81,495 trials**.
  - Trials whose `conditions` array contains `"heart failure"` (case-insensitive substring match): **830 trials**.
  - Heart failure trials with a reported race breakdown (`race.reported` is true and `raceBreakdown` is non-empty): **506 trials** (324 trials do not report race).
  - FINEARTS-HF (`NCT04435626`) baseline counts from the pinned site data:
    - `baseline_participants.count`: **6,001 people** (registered `enrollment` is **6,016 people**; 15 randomized people were prospectively excluded for Good Clinical Practice violations).
    - Sex: **2,732 women** (`Female`), **3,269 men** (`Male`).
    - Race: **88 Black or African American**, **4,735 White**, **996 Asian**, **149 American Indian or Alaska Native**, **1 Native Hawaiian or Other Pacific Islander**, **15 More than one race**, **17 Unknown or Not Reported**, **0 Other**.
  - `eligibility` field in `demographics.part*.json.gz`: contains only `schema_version`, `sex`, `gender_based`, `gender_description`, and `present`. It does not contain `eligibilityCriteria` free text, so running `eligibility/` directly on those files returns `empty_or_placeholder` / `not_mentioned`. Full protocol text must be fetched from ClinicalTrials.gov API v2 first.
- Engine repository: `civicsample-engine` pinned at commit `dd512be`.
- Audit holdout index: `clinical-trial-populations` `data/outcomes/index.json` at commit `e132699` (SHA-256 `20aa8b6ea3bcb8b76b63a01251bbb3367b8f9b1b87962f4ae23f0306abc883d2`).
  - Rows in index: **598 trials**.
  - Trials marked `in_audit: true`: **23 trials**.
  - Heart failure trials (among the 830) removed by `src.holdout_exclusion`: **0 trials**.
  - Additional recruiting seed trials (`NCT06033950`, `NCT06008197`, `NCT06024746`) removed by `src.holdout_exclusion`: **0 trials**.
- Seed trials for early v1 schema export:
  - `NCT04435626` (FINEARTS-HF, inside the 830 posted-results trials).
  - `NCT06033950` (FINALITY-HF, recruiting, no posted results, fetched separately and marked outside the 830).
  - `NCT06008197` (REDEFINE-HF, recruiting, no posted results, fetched separately and marked outside the 830).
  - `NCT06024746` (CONFIRMATION-HF, recruiting, no posted results, fetched separately and marked outside the 830).
  - Total unique trials saved in Part 1: **833 trials** (830 posted-results heart failure trials + 3 recruiting seed trials).

## 2. Main Condition Definition (`heart_failure_is_main_condition`)

Define `is_hf_term(text)` as true when case-folded `text` contains any of:
- `"heart failure"`
- `"cardiac failure"`
- `"ventricular failure"`
- whole-word match for `hfref`, `hfpef`, `hfmref`, `chf`, `ahf`, or `adhf`.

Set `heart_failure_is_main_condition` to `"yes"` if at least one of the following holds:
1. Every non-blank entry in `protocolSection.conditionsModule.conditions` satisfies `is_hf_term`.
2. `protocolSection.identificationModule.briefTitle` or `officialTitle` satisfies `is_hf_term`.
3. `conditions[0]` satisfies `is_hf_term` and there are at most 3 non-blank entries in `conditions`.

Otherwise set `heart_failure_is_main_condition` to `"no"`. Key results are reported for all 830 posted-results trials and for the `heart_failure_is_main_condition == "yes"` subset whenever they differ.

## 3. Part 1: Acquisition and Privacy Rules

- Fetch full study JSON records from ClinicalTrials.gov API v2 (`https://clinicaltrials.gov/api/v2/studies`), politely throttled (batches of 20 IDs with 1.0 second delay; individual refetch if baseline categories lack `measurements` when `hasResults` is true; stop immediately on HTTP 429 or 403).
- Before saving to disk, strip personal contact fields (`centralContacts`, `overallOfficials`, location `contacts`, `responsibleParty` investigator name/title/affiliation, `moreInfoModule.pointOfContact`) and scrub any email address pattern anywhere in the JSON while recording `raw_http_sha256` per record.
- Save once deterministically (`mtime=0`) to `like_you/data/raw_studies.jsonl.gz` with checksum and counts in `like_you/data/raw_studies_manifest.json`.
- Keep all 830 posted-results trials (no sampling, no silent exclusions). If a trial cannot answer a specific question, keep it and record the reason.

## 4. Part 2: Entry Rules Extraction and Accuracy Audit

- Measures extracted: `egfr`, `creatinine_clearance`, `potassium`, `lvef`, `age`, `sbp`, `dbp`, `language`, `time_window`.
- Keep `egfr` and `creatinine_clearance` strictly separate. Never convert between them and never merge serum creatinine (`mg/dL` or `x ULN`) into either.
- Keep strict inequalities (`<`, `>`) strictly separate from inclusive inequalities (`<=`, `>=`).
- Store per rule: `nct_id`, exact `quote`, `start_char`, `end_char`, `section`, `cohort_label`, `measure`, `comparison`, `limit`, `limit_high`, `text_value`, `unit`, `side` (`must_have` or `must_not_have`), `is_conditional_or_alternative`, `condition_note`, `time_window`, `reader`, `date_read`, and `"checked by a person": false`.
- Hard invariant: every stored rule row must satisfy `raw_text[start_char:end_char] == quote`.
- Reuse `eligibility/` without modifying it where it covers a measure (`egfr`, `creatinine_clearance`, `lvef`, `age`, `language`); add deterministic readers in `like_you/rules_reader.py` for remaining measures and markdown-escaped comparators (`\<`, `\>`) or phrasings `eligibility/` misses. Log every `eligibility/` discrepancy in `like_you/PARSER_ISSUES.md` with `nct_id`, quote, parser output, and correct value.
- Accuracy audit:
  - Draw **120 trials** uniformly at random from the 830 posted-results heart failure trials with saved seed **`20261226`** before tuning the reader on those trials.
  - Two fresh AI readers read only the raw eligibility text without seeing parser output (`"read by AI, not checked by a person"`).
  - A third fresh AI adjudicator resolves disagreements using only the raw text and the two readings.
  - Report inter-rater agreement, then error rates for both standalone `eligibility/` (where applicable) and `like_you/rules_reader.py`: trial-level error rate, missed-limit rate, and wrong-limit rate, each with exact 95% Clopper-Pearson intervals.
  - If any measure in `like_you/rules_reader.py` exceeds **5%** trial-level error rate on the 120 trials, fix `like_you/rules_reader.py` and re-check on **60 new trials** drawn with seed **`20261227`** from the remaining 710 trials (never reusing the 120 trials).

## 5. Part 3: Who Took Part

- Reuse `src.sex_gender_table`, `src.race_extractor`, `src.ethnicity_extractor`, and `age.table` / `age.parser` (read-only imports).
- Record women and men counts, every OMB race group, ethnicity groups, and posted categorical age groups with exact bracket label, lower/upper bounds in years, bracket width in years, counts, denominators, and `reported` flags.
- Keep `"not reported"` (`null`) strictly distinct from a posted `0` everywhere.
- Never estimate an age-specific count (such as age 78) from a mean, median, or SD. Use posted age groups only and state how wide each bracket is.
- Never multiply marginal percentages to estimate multi-characteristic counts. Scan all baseline measure titles and structures across all 830 trials to count how many trials report any combination of two or more demographic characteristics (such as sex by race or sex by age).

## 6. Part 4: Who Was Turned Away

- Read `resultsSection.participantFlowModule` (`preAssignmentDetails`, `recruitmentDetails`, Period 1 milestones) via `feasibility.metrics.extract_period1_retention` plus direct AI reading of every non-empty `preAssignmentDetails` and `recruitmentDetails` note (`"read by AI, not checked by a person"`).
- Distinguish pre-assignment screening failures (`people_screened`, `people_not_enrolled`) from post-randomization exclusions (for example GCP violations or FAS exclusions).
- Classify stated non-enrollment reasons into the fixed 7-category list with exact verbatim quotes:
  `a_test_result`, `another_illness`, `a_medicine`, `chose_not_to_join`, `couldnt_get_there_or_cost`, `other`, `not_stated`.
- Record `mentions_rescreening` (boolean + exact quote if true) and `describes_turned_away_people` (boolean: true iff any age, sex, or race/ethnicity description of the turned-away people is given + exact quote if true).
- Have a fresh AI reader re-read a random sample of **100 trials** (seed **`20261228`**) independently without seeing the first reading, and report exact agreement.
- Note explicitly that silence on ClinicalTrials.gov does not mean screening logs were never kept in site files or published papers.

## 7. Part 5: Placing Every Trial (`place_trial`)

For one trial and one characteristic at a time (`kidney`, `creatinine_clearance`, `lvef`, `potassium`, `sbp`, `age`, `sex`, `race`, `ethnicity`), return one of five states (never combining multiple characteristics into one score):
- `RULE`
- `TOOK PART`
- `FEW`
- `NOT REPORTED`
- `CAN'T TELL`

Precedence order:
1. **`RULE` first**: if any unconditional entry rule for that exact characteristic excludes the given value (using exact strict vs inclusive bounds), return `RULE` with the verbatim quote. For `kidney` (eGFR), a CrCl-only rule or qualitative-only renal rule does not substitute for eGFR; if no unconditional eGFR rule applies, return `CAN'T TELL` (`"rule uses a different or qualitative kidney measure"`).
2. **Continuous lab/clinical measures allowed by rules** (`kidney`, `creatinine_clearance`, `lvef`, `potassium`, `sbp`): if allowed and no non-straddling categorical participant count table covers the value, return `NOT REPORTED` with `detail_label = "allowed, number not reported"`.
3. **Recruiting trials without posted results**: return `NOT REPORTED` with `detail_label = "study still recruiting, results not yet posted"`.
4. **Demographic characteristics (`sex`, `race`, `ethnicity`, `age`)**:
   - Missing breakdown or continuous-only age -> `NOT REPORTED`.
   - Uninformative, unknown-only, or straddling/catch-all age bracket (for example `18 to 85 years` or `>= 18 years` for age 78) -> `CAN'T TELL` (reporting the posted bracket and width).
   - Valid exact count `(k, total)` with `total > 0`:
     - If `us_only` is true (`countries == ["United States"]` among listed facilities) AND a reliable NCHS-passing NHANES US adult heart failure benchmark `(bench_share, bench_lo, bench_hi)` exists for that group: return `FEW` if `k == 0` OR (`k / total < 0.80 * bench_share` AND the exact 95% Clopper-Pearson upper bound of `k / total` is `< bench_lo`); otherwise return `TOOK PART`.
     - If `us_only` is false OR no reliable US benchmark exists for that group: return `TOOK PART` with `"no fair comparison here"` when `k >= 1`, and `CAN'T TELL` with `"0 enrolled; no fair population comparison here"` (preserving `count = 0`) when `k == 0`.
5. **Turned away**: cannot be assigned to one person from public registry records. Always display the Part 4 cohort-wide gap beside the four answers.
6. Never use race as a proxy for biology and never infer race.

## 8. Part 6: NHANES Kidney Rule Reach and US Heart Failure Benchmarks

- Data source: public CDC NCHS NHANES files across 5 non-overlapping cycles pooling **11.2 survey years**:
  - `2011-2012` (`_G`), `2013-2014` (`_H`), `2015-2016` (`_I`): `DEMO`, `MCQ`, `BIOPRO` (`WTMEC2YR` for eGFR, `WTINT2YR` for interview-based demographic shares).
  - `2017-March 2020` (`P_`): `P_DEMO`, `P_MCQ`, `P_BIOPRO` (`WTMECPRP` for eGFR, `WTINTPRP` for demographic shares).
  - `2021-2023` (`_L`): `DEMO_L`, `MCQ_L`, `BIOPRO_L` (`WTPH2YR` per CDC phlebotomy weight guidance for blood analytes, `WTINT2YR` for demographic shares).
  - Sensitivity check: 9.2-year MEC-only pool (`2011-March 2020`).
  - Published benchmark validation: `2011-2018` (`_G`, `_H`, `_I`, `_J`) compared against Walther et al. (2022), *JAMA Netw Open* 5(2):e220460 (`doi:10.1001/jamanetworkopen.2022.0460`).
- Target domain: US civilian non-institutionalized adults aged `>= 20` (`RIDAGEYR >= 20`) answering Yes to doctor-diagnosed congestive heart failure (`MCQ160B == 1`).
- Kidney function formula: 2021 race-free CKD-EPI creatinine equation (Inker et al. 2021, *N Engl J Med*, `doi:10.1056/NEJMoa2102953`). No race term is used.
- Cutoffs estimated: `< 20`, `< 25`, `< 30`, `< 45`, and `< 60` mL/min/1.73 m2 (plus `<=` comparison check), overall and by age (`20-64`, `65-74`, `75+ [top-coded at 80]`), sex (`Female`, `Male`), and race/ethnicity (`Non-Hispanic White`, `Non-Hispanic Black`, `Hispanic or Latino`, `Non-Hispanic Asian`, `Other or Multiracial`).
- Variance and CIs: full-design Taylor linearization domain variance using cycle-prefixed strata (`SDMVSTRA`) and PSUs (`SDMVPSU`), effective sample size, degrees of freedom, and exact Korn-Graubard 95% confidence intervals.
- Suppression: Parker et al. (2017) NCHS Data Presentation Standards for Proportions (`Vital Health Stat 2(175)`): hide any estimate where denominator `n < 30`, effective sample size `n_eff < 30`, `df < 8`, Korn-Graubard absolute 95% CI width `>= 0.30`, or (when CI width `> 0.05`) relative CI width `> 1.30`. Also check complementary proportion reliability where relevant.
- Explicit caveats displayed beside every estimate: heart failure is self-reported (`MCQ160B`), single creatinine measurement rather than chronic 3-month confirmation, age top-coded at 80, and NHANES excludes nursing home and institutionalized populations.
- If subgroup 95% intervals overlap substantially, report that plainly and do not search for alternative cutpoints.

## Amendment Log

- **2026-12-26 (`rules_reader.py` v1.0.0 -> v1.1.0 -> v1.2.0):** After the blind 120-trial audit (`seed = 20261226`), `rules_reader.py` was refined to v1.1.0 (MDRD `=175` rejection, markdown-escaped operators, decimal LVEF, prefix/dual bounds, potassium aliases, BP slash/value-before-label/double-negation guards, donor-section skip, prognosis/age window guards) and validated blindly on 60 fresh disjoint trials (`seed = 20261227`, saved unchanged in `like_you/data/rule_audit_60_validation.json`). After the independent Adversarial Breaker audit, surgical bug fixes were applied in v1.2.0 (hyphenated and pathway section-header override with reset on `section_index` changes; `not exceeding`, `> or = to`, `or over`; removal of bare `=` age synthesis; `u3` age-context guard; chained-scan stopwords for `creatinine`, seated/supine BP qualifiers, and ventricular pacing; Cockcroft-Gault mapping to `creatinine_clearance` and `egfr`/`creatinine_clearance` same-clause deduplication; language inclusion polarity fix; `time_window` `at_most` comparison and per-clause deduplication). Per the anti-overfitting rule, `rule_audit_60_validation.json` remains frozen as the unbiased benchmark of v1.1.0.
- **2026-12-26 (`classifier.py` and `build_picture.py` rule evaluation):** Added unit conversion for non-year `age` rules (`months`, `weeks`, `days` to `years`) and multi-cohort `must_have` OR-pathway evaluation across disjoint cohorts while pairing compatible lower+upper bounds (`lo < hi`, or `lo == hi` with `>=` and `<=`) as AND. This reduced mathematically unsatisfiable `(trial, characteristic)` pairs across the 830 posted-results trials from 50 to 0.
- **2026-12-26 (`took_part.py` combined race/ethnicity tables):** Populated `groups.not_hispanic_latino` from `not_hispanic_from_race_rows` across the 22 combined race/ethnicity tables (setting `table_total` and `known_total` consistently with `sum(groups)`), set `unknown_explicit` from `present_cats`, and skipped unprefixed race-half `Not Reported` rows when `dimension_wording_stripped` is present (`NCT03133793`, `table_total` corrected from `154` to `153 == baseline_total`).
- **2026-12-26 (Follow-up Part 1, `rules_reader.py` v1.3.0 frozen at `480fa4b`):** Reconciled `62` rows (`60` studies) vs `48` lacking `1.73` in quote; added `unit_in_quote` (exact substring or `null`, never assuming `1.73`) and `is_alternative_pathway`; marked the 5 diuretic/dialysis studies conditional (`CAN'T TELL`); fixed mandatory `must_have` conjunctions, RVEF exclusion, and binary compound `AND` exclusions; logged all `149` changed/added/removed kidney and potassium rows in `like_you/KIDNEY_FIXES.md`. `rules_reader.py` was frozen at SHA-256 `e9600805e105812eb524219676d196fefe033b368f29f578d6cbcbf691ff741c`.
- **2026-12-26 (Follow-up Part 2, shipped `v1.3.0` disjoint blind audit):** Added a third pairwise-disjoint 60-study blind audit (`seed = 20261229`, `like_you/data/rule_audit_60_shipped.json`) reporting missed/wrong apart and error rates among studies with a limit using exact binomial-tail Clopper-Pearson 95% CIs. Marked `time_window` `"not reliable, don't use"` in `SCHEMA.md` and `run.json`. Kept `rules_reader.py` frozen after scoring.
- **2026-12-26 (Follow-up Part 3, `quote_plain`):** Added `like_you/quote_plain.py` and `rules.json[].quote_plain` stripping only leading list markers and backslashes without touching frozen `rules_reader.py`; documented `unit_in_quote`, `quote_plain`, `is_alternative_pathway`, and `measure_reliability` in `SCHEMA.md`.
- **2026-12-26 (Follow-up Part 4, `PAPERS_PLAN.md` and scratch-only XML safeguard):** Pre-registered 100-study PubMed + free PMC full-text check (`seed = 20261230`) before sampling. Staged full scrubbed PMC XML bodies in session scratch only (storing per-article `pmc_xml_sha256` and `body_chars` in `like_you/data/papers_screening_100.json`) so no in-text author names or full journal articles enter this public repository. Stopped `pmcoa.cgi` immediately after one HTTP `429` refusal and used `eutils.ncbi.nlm.nih.gov` `efetch` only at `1.2s` delay.
- **2026-12-26 (Follow-up Part 5, `human_check.csv`):** Added `like_you/build_human_check.py` generating `like_you/human_check.csv` (`60` rows, `seed = 20261231`, 4 blank human columns, unit as written).
- **2026-12-27 (Post-review unit-compatibility guard in `classifier.py` and `build_picture.py`):** In response to Codex review finding `5064242805`, partitioned numeric lab and age rules into compatible vs incompatible units and routed dimensionally distinct or ambiguous units (`egfr`: `cc/hr`, `mL/kg*min`, `mL/min/m2`, `mL`, `mg/min/1.73m2`; `potassium`: `mEq/dL`) to `CAN'T TELL` in both Python and JavaScript without modifying frozen `rules_reader.py` (`v1.3.0`, SHA-256 unchanged). `kidney=23` across `830` posted studies moved from `140` `RULE` / `180` `CAN'T TELL` / `510` `NOT REPORTED` to `138` `RULE` / `186` `CAN'T TELL` / `506` `NOT REPORTED` (`700` main-HF: `131` / `162` / `407`). Codex review finding `5064242810` (`_PRIOR_HISTORY_RE` on `NCT01420393` and `NCT05492500`) is documented in `VERIFICATION.md` and `STATE.md` rather than patching `rules_reader.py` post-audit so `rule_audit_60_shipped.json` stays valid for the shipped bytes.
- **2026-12-27 (Post-review partial combined table denominator fix in `took_part.py`):** In response to Codex review finding `5064324246`, preserved `max(row_sum, omb_sum)` as `table_total` (and `max(0, table_total - row_sum)` as ethnicity `unknown_inferred_by_extractor`) when `denominator_balanced` is present in `flags`, without inventing counts for unlisted categories (`groups` and `known_total` remain strictly recognized rows). `NCT04584645` Hispanic ethnicity moved from `694 / 694` (`TOOK PART`) to `694 / 11,237` (`FEW`); `ethnicity=hispanic_latino` across `830` posted studies moved from `179` `TOOK PART` / `63` `FEW` to `175` `TOOK PART` / `67` `FEW`. Codex finding `5064324251` (categorical clinical LVEF/eGFR brackets, `23` and `5` trials) is left out of v1 per Part 3/5 scope, and `5064324252` (`NCT00004562`, `NCT00126425` cross-characteristic OR branches) is documented rather than editing frozen `rules_reader.py`.
- **2026-12-27 (Post-review conditional CrCl fallback in `classifier.py` and `build_picture.py`):** In response to Codex review finding `5064371923`, retained conditional `creatinine_clearance` rules (after unconditional ones) in the `kidney` ambiguity fallback, moving `NCT02827500` from `NOT REPORTED` to `CAN'T TELL` (`kidney=23`: `138` `RULE` / `187` `CAN'T TELL` / `505` `NOT REPORTED` across `830` posted; `131` / `163` / `406` across `700` main-HF). Codex finding `5064371919` (`NCT01800968`, `NCT03037931` historical fallback LVEF thresholds) is documented in `VERIFICATION.md` and `STATE.md` rather than modifying frozen `rules_reader.py`.
- **2026-12-27 (Label-only reliability update from `e7d4072`):** Without editing `rules_reader.py` or any rule row, updated `SCHEMA.md` and `run.json.measure_reliability` (plus additive `measure_reliability_notes`) to mark `sbp` (`9/20` with a limit; `9/60` studies), `dbp` (`2/6`; `2/60`), and `language` (`4/10`; `4/60`) `"not reliable, don't use"` alongside `time_window` (`21/60` prior validation), and `lvef` (`4/24`; `5/60`) and `age` (`7/40`; `8/60`) `"check the quote first"`. Reordered error-rate displays across `SCHEMA.md`, `picture.html`, `VERIFICATION.md`, `STATE.md`, and `PARSER_ISSUES.md` to show the rate among studies with a limit first.
- **2026-12-27 (Archive name and citation redaction from `55d9ca0`):** Expanded `like_you/fetch_studies.py` and ran `--clean-existing` offline on `like_you/data/raw_studies.jsonl.gz` (`6,330,765` bytes, SHA-256 `900a8977944c0a5f93981cdc11cfd4a60c61c8c036773bbca1e1f1e41eb2d440`) to remove `locations[].facility` (`25,744`), legacy `responsibleParty` keys (`oldNameTitle`/`oldOrganization`, `9` studies), `references[].citation` (`2,648`), and free-text doctor/citation names outside protected reader/sponsor fields (`95` field updates). Preserved all `2,606` PMIDs, `833` lead sponsor names, `537` collaborator names, and every exported table byte-for-byte (`rules_reader.py` and `rules.json` unchanged). Added regression guards in `tests/like_you/test_repo_hygiene.py`.
