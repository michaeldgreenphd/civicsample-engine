# Verification Record: `like_you/` (Heart Failure)

Date: 2026-12-26. All checks ran against pinned commits and saved local files. Always distinguish **trials** from **people**.

## Pinned Sources and Holdout Guard

- Site dataset projection: `clinical-trial-populations` commit `e132699` (81,495 trials with posted results, extracted `2026-12-20T11:54:21.075310+00:00`).
- Engine base commit: `civicsample-engine` commit `dd512be` (branch `gemini/like-you-data`; frozen v1 seed schema commit `827199c`).
- Saved raw archive: `like_you/data/raw_studies.jsonl.gz` (6.62 MiB, SHA-256 `51c6eb6ba2c17c7e4ecc8f4af764ef440363eef65c9ab04665416cc34d5fd9b6`, fetched 2026-12-26 from ClinicalTrials.gov API v2; contact blocks and email addresses stripped prior to saving).
- Holdout exclusion: `data/outcomes/index.json` at `e132699` has 598 rows and 23 `in_audit: true` holdouts. **0 of 833** fetched heart failure trials are holdouts, and `refuse_holdout_mentions` verified 0 holdout IDs across `like_you/data/` and `like_you/export/v1/`.

## Cohort Counts and Participant Skew

- Total archived records: **833 unique trials** (0 duplicates across `trials.json`, `took_part.json`, `turned_away.json`, and `raw_studies.jsonl.gz`).
- Posted-results heart failure cohort: **830 trials** (`700` with `heart_failure_is_main_condition == "yes"`, `130` multi-condition).
- Recruiting seed trials (no posted results yet): **3 trials** (`NCT06008197`, `NCT06024746`, `NCT06033950`), all `main_hf == "yes"`.
- US-only sites: **473 of 830** posted-results trials (`390 of 700` main-condition trials). Remaining 357 posted trials: 186 non-US-only, 162 multinational including US, 9 no sites listed.
- **Participant sums (heavily skewed by observational and multi-condition mega-trials; do not treat as unweighted trial averages):**
  - Across all 830 posted-results trials: `3,587,102` people enrolled, `2,271,780` baseline participants.
  - By study type: **752 interventional trials** hold `440,645` baseline participants (`19.4%`), whereas **78 observational trials** hold `1,831,135` baseline participants (`80.6%`).
  - Largest baseline trials: `NCT03694392` (observational, `main_hf == "no"`, `2,776,278` enrolled, `1,630,328` baseline = `71.8%` of total baseline) and `NCT02612688` (interventional, `main_hf == "no"`, `197,692` enrolled, `103,048` baseline = `4.5%`).

## Part 2: Entry Rules and Validation Error Rates

- Final export (`like_you/export/v1/rules.json`, `like_you_rules_reader/1.2.0` + `eligibility/1.0.1` fallback): **4,622 rule rows** (`4,529` from `v1.2.0`, `93` from `eligibility/1.0.1`).
  - Rows by measure: `time_window` 2,639 (`within` 1,934, `at_least` 554, `at_most` 151), `age` 649 (`0` synthesized `=` rows), `lvef` 482, `sbp` 302, `egfr` 223, `language` 113 (`inclusion/must_have` 68, `exclusion/must_not_have` 38, `unheaded/must_have` 5, `unheaded/must_not_have` 2), `potassium` 99, `dbp` 82, `creatinine_clearance` 33.
  - Quote integrity: **4,622 / 4,622** rows satisfy `raw_text[start_char:end_char] == quote`, and all 4,622 rows carry `"checked by a person": false` and `"checked_by_a_person": false`.
- Trial-level renal limits (unique **trials**, posted 830 | main-HF 700):
  - Unconditional numeric eGFR limit: **194 | 182 trials**.
  - Unconditional CrCl-only (no unconditional eGFR): **27 | 21 trials**.
  - Both unconditional eGFR and CrCl: **2 | 2 trials**.
  - Qualitative renal exclusion (`eligibility/`): **258 | 231 trials** (`148 | 131` with neither unconditional numeric eGFR nor CrCl; total `CAN'T TELL` on eGFR query = `175` of 830 trials).
  - Unconditional eGFR threshold distribution (trials with multiple rules appear in each bucket):
    - **Most common ("usual") threshold: `30 mL/min/1.73 m2` in 99 | 92 trials** (`93 | 87` exclude `< 30`, `7 | 6` exclude `<= 30`, `1` overlaps).
    - `25`: `25 | 25`; `20`: `25 | 24`; `15`: `17 | 15`; `45`: `14 | 14`; `60`: `13 | 10`; `35`: `2 | 2`; `40`: `2 | 2`; `90`: `2 | 2`; `50`: `1 | 1`; `70`: `1 | 1`.
- **120-trial blind development audit** (`seed = 20261226`, `"read by AI, not checked by a person"`, `like_you/data/rule_audit_120_results.json`):
  - Standalone `eligibility/1.0.1` trial error rates: `egfr` 27/120 (22.5%), `creatinine_clearance` 5/120 (4.2%), `lvef` 48/120 (40.0%), free-text `age` 46/120 (38.3%), `language` 8/120 (6.7%).
  - `rules_reader.py` v1.0.0 trial error rates: `egfr` 2/120 (1.7%), `creatinine_clearance` 1/120 (0.8%), `potassium` 5/120 (4.2%), `lvef` 13/120 (10.8%), `age` 36/120 (30.0%), `sbp` 12/120 (10.0%), `dbp` 9/120 (7.5%), `language` 8/120 (6.7%), `time_window` 60/120 (50.0%).
- **60-trial disjoint blind validation** (`seed = 20261227`, `"read by AI, not checked by a person"`, frozen benchmark of **`v1.1.0`** in `like_you/data/rule_audit_60_validation.json`; not re-scored after `v1.2.0` fixes):

| Measure | Errors / 60 trials | Rate | 95% Clopper-Pearson CI | Miss / Extra / Both | Blind Reader A vs B |
| --- | ---: | ---: | --- | --- | --- |
| `egfr` | 0/60 | 0.0% | 0.0% to 6.0% | 0 / 0 / 0 | 60/60 (100.0%) |
| `creatinine_clearance` | 0/60 | 0.0% | 0.0% to 6.0% | 0 / 0 / 0 | 60/60 (100.0%) |
| `sbp` | 0/60 | 0.0% | 0.0% to 6.0% | 0 / 0 / 0 | 60/60 (100.0%) |
| `dbp` | 0/60 | 0.0% | 0.0% to 6.0% | 0 / 0 / 0 | 60/60 (100.0%) |
| `language` | 0/60 | 0.0% | 0.0% to 6.0% | 0 / 0 / 0 | 60/60 (100.0%) |
| `potassium` | 2/60 | 3.3% | 0.4% to 11.5% | 1 / 1 / 0 | 60/60 (100.0%) |
| `age` (free text) | 2/60 | 3.3% | 0.4% to 11.5% | 0 / 0 / 2 | 60/60 (100.0%) |
| `lvef` | 4/60 | 6.7% | 1.8% to 16.2% | 2 / 1 / 1 | 60/60 (100.0%) |
| `time_window` | 21/60 | 35.0% | 23.1% to 48.4% | 6 / 15 / 0 | 56/60 (93.3%) |

## Part 3: Who Took Part (`took_part.json`)

- Reporting counts across **830 posted-results trials** (`700` main-HF):
  - Sex reported: **819 | 689** (`11 | 11` uninformative). Posted zeros: female **29** (`19` US-only), male **7** (`6` US-only). `NCT01277783` has female `category_not_listed` (male=106, baseline_total=136).
  - Race reported: **506 | 422**. Black posted zeros: **74** (`38` US-only); `category_not_listed`: **33**.
  - Ethnicity reported: **263 | 211** (all 22 combined race/ethnicity tables now satisfy `sum(groups) == table_total`, and `NCT03133793` equals `153 == baseline_total` with 0 mismatches across all 263 ethnicity-reported trials). Hispanic posted zeros: **52** (`35` US-only).
  - Age groups: categorical **266 | 223** (533 brackets, widths 1.5 to 66 years, median 20 years), continuous-only **523 | 440**, neither/uninformative **41 | 37**.
  - Multi-characteristic combination tables: **3 of 830** (`1` main-HF: `NCT02271230`; also `NCT02543281`, `NCT05315908`), all race-by-ethnicity compound labels. **0 of 830** combine sex or age with another characteristic.
- `FINEARTS-HF` (`NCT04435626`, **people**): `6,016` enrolled, `6,001` baseline participants (`2,732` women, `3,269` men, `88` Black, `4,735` White, `996` Asian; ethnicity not reported; age continuous-only, mean `71.99` years, SD `9.65`).

## Part 4: Who Was Turned Away (`turned_away.json`)

- Read all **431** non-empty `preAssignmentDetails` / `recruitmentDetails` notes directly (`"read by AI, not checked by a person"`), plus scanned all remaining participant-flow fields across 830 trials.
- **0 of 830 trials** directly describe the age, sex, or race of people turned away before enrollment in ClinicalTrials.gov flow notes. One trial (`NCT01375673`) reports `15` women among `98` screened alongside baseline `0` female / `14` male, allowing deduction that all `15` screened women were not enrolled.
- `people_screened` reported: **152 trials**, `538,273` people (`151` trials and `136,668` people excluding VITAL `NCT02271230`'s `401,605` screened = `74.6%`).
- `people_not_enrolled` reported: **177 trials**, `425,390` people (`176` trials and `49,656` people excluding VITAL's `375,734` = `88.3%`).
- `mentions_rescreening`: **3 trials** (`NCT00894387`, `NCT01166347`, `NCT04561778`).
- Free-text reason categories (186 trials, 319 rows): `other` 108 trials, `chose_not_to_join` 51, `not_stated` 48, `another_illness` 29, `a_test_result` 25, `couldnt_get_there_or_cost` 15, `a_medicine` 9.
- **100-trial blind re-read** (`seed = 20261228`, 48 non-empty / 52 empty): `describes_turned_away_people` **100/100** (48/48 non-empty), `mentions_rescreening` **100/100** (48/48), `people_not_enrolled` exact **93/100** (41/48), `reason_categories` exact set **92/100** (40/48), `people_screened` exact **84/100** (32/48; all 16 differences were blind `null` vs primary integer due to wording convention around recruited/enrolled).
- Caveat: ClinicalTrials.gov silence does not mean site logs or published papers lacked screening records.

## Part 5: Post-Fix Worked Example (`place_trial` across 830 Posted Trials)

| Query | TOOK PART | RULE | FEW | NOT REPORTED | CAN'T TELL | FINEARTS-HF (`NCT04435626`) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| woman (`sex=female`) | 620 | 4 | 188 | 12 | 6 | TOOK PART (`2,732/6,001`, non-US) |
| age 78 (`age=78`) | 171 | 61 | 62 | 529 | 7 | NOT REPORTED (continuous only) |
| LVEF 32 (`lvef=32`) | 0 | 100 | 0 | 730 | 0 | RULE (`>= 40.0%`) |
| kidney 23 (`kidney=23`) | 0 | 145 | 0 | 510 | 175 | RULE (`< 25.0 mL/min/1.73 m2`) |
| kidney 25 (`kidney=25`) | 0 | 121 | 0 | 534 | 175 | NOT REPORTED (allowed, count not posted) |
| kidney 29 (`kidney=29`) | 0 | 120 | 0 | 535 | 175 | NOT REPORTED (allowed, count not posted) |
| kidney 30 (`kidney=30`) | 0 | 30 | 0 | 625 | 175 | NOT REPORTED |
| kidney 45 (`kidney=45`) | 0 | 6 | 0 | 649 | 175 | NOT REPORTED |
| kidney 60 (`kidney=60`) | 0 | 8 | 0 | 647 | 175 | NOT REPORTED |
| potassium 4.6 (`potassium=4.6`) | 0 | 1 | 0 | 829 | 0 | NOT REPORTED |
| potassium 4.7 (`potassium=4.7`) | 0 | 1 | 0 | 829 | 0 | NOT REPORTED |
| Black (`race=black_african_american`) | 377 | 0 | 60 | 357 | 36 | TOOK PART (`88/6,001`, non-US) |
| Hispanic (`ethnicity=hispanic_latino`) | 179 | 0 | 63 | 571 | 17 | NOT REPORTED |
| Not Hispanic (`ethnicity=not_hispanic_latino`) | 246 | 0 | 0 | 581 | 3 | NOT REPORTED |

The single remaining `RULE` hit at `potassium=4.6`/`4.7` is `NCT04142788`, a hyperkalemia trial requiring serum potassium `> 5.0 mmol/L`.

## Part 6: NHANES Kidney Rule Reach (`nhanes_results.json`)

- Pooled 2011 to 2023 (11.2 non-overlapping years, race-free 2021 CKD-EPI): interview `n = 1,287`, valid eGFR `n = 1,028` (self-reported `MCQ160B == 1`, excludes nursing homes, age top-coded at 80).
- Overall eGFR exclusion (none suppressed, 0 exact threshold ties): `<20`: `1.9%` (`1.0% to 3.3%`, 29/1,028); `<25`: `3.2%` (`2.1% to 4.7%`, 42/1,028); `<30`: `5.2%` (`3.9% to 6.7%`, 68/1,028); `<45`: `16.0%` (`13.7% to 18.6%`, 189/1,028); `<60`: `32.7%` (`29.7% to 35.8%`, 378/1,028).
- Suppressed cells per Parker et al. (2017): 2/15 age cells, 1/10 sex cells, 14/25 race/ethnicity cells. All suppressed cells store `null` for `estimate`, `ci_low`, and `ci_high`.
- Published validation against Walther et al. (2022) (`doi:10.1001/jamanetworkopen.2022.0460`): 2011 to 2018 sample size `39,156` exact match; Black eGFR `<60`: 2009 `6.71%` (published `7.1%`), 2021 `9.34%` (published `9.9%`); non-Black: 2009 `7.23%` (published `7.5%`), 2021 `5.57%` (published `5.9%`).

## Part 7: Picture Verification (`picture.html`)

- Self-contained offline single-file HTML (`1,706,785` bytes, 830 trials, zero external scripts/fonts/images, `prefers-reduced-motion: reduce`).
- Verified **100% Node/Python parity** across all `830 x 10 = 8,300` placements (`tests/like_you/test_picture_parity.py`).
- Playwright screenshots at `390px` and `1280px` wide verified `scrollWidth == innerWidth`, zero console/page errors, collapsed optional race/ethnicity drawer on load, linear slider ticks (`10, 20, 30, 45, 60, 75, 90`), crisp hollow diamonds, solid race-button border, unescaped display quotes, `Posted count in baseline table:` label, and NHANES benchmark shares with 95% CIs in `query-note`.
- Fresh blind `research` agent inspecting only the screenshots correctly identified one mark = one trial, all five lanes, kidney 35 -> 23 movement, FINEARTS-HF's placement and rule quote, the turned-away gap line, and the medical-advice disclaimer.

## Adversarial Breaker Audit and Resolutions

- **Resolved:** 50 mathematically unsatisfiable `(trial, characteristic)` pairs reduced to **0** (enforced by `test_zero_unsatisfiable_trial_characteristic_pairs_in_cohort`); 15 false `age = X` rules reduced to **0**; `age` unit blindness (`days`/`weeks`/`months`) fixed in both Python and JS; hyphenated/pathway section headers (`NCT02941705`, `NCT02157506`, `NCT03170219`) fixed; `creatinine`, seated/supine BP, and ventricular pacing stopwords added; Cockcroft-Gault -> `creatinine_clearance` fixed; 151 `time_window` `"at_least"` polarity bugs fixed to `"at_most"`; language inclusion polarity fixed (`68` inclusion rules now `must_have`); 22 combined-table ethnicity totals fixed (`0` sum mismatches).
- **Clean checks:** 0 duplicate trials; 0 exact duplicate rules; 0 `FEW` calls on non-US-only trials; 0 `TOOK PART`/`FEW` calls on lab measures; 0 quote/offset mismatches; 0 holdout IDs; 0 `"checked by a person"` values set to `true`; all `run.json` byte sizes and SHA-256 checksums match; AST check found `0` missing parameter/return type hints across `like_you/*.py` and `tests/like_you/*.py`.
- **Known residual caveats (kept transparent, not hidden):** `raw_studies.jsonl.gz` was kept frozen at its original SHA-256 per Part 1 after contact/email stripping, so public registry facility names and one IPD-access string (`NCT02660385`) still contain sponsor-submitted text inside the archive (never emitted in `export/v1/` or authored files); `rules.json` keeps both `"checked by a person"` and `"checked_by_a_person"` (`false`) to preserve frozen v1 keys from `827199c`; `time_window` remains high-error (`21/60`) and is not used by `place_trial`; 48 `egfr` rows quote `mL/min` without `/1.73 m2` and 12 potassium rows quote sponsor typo `mEq/dL` (labeled `mEq/L`).

## What Was Not Checked

- No human clinician or reviewer verified the AI-read entry rules or participant flow notes trial by trial.
- `rules_reader.py` v1.2.0 was checked with targeted regression tests and the cohort-wide satisfiability invariant, not re-validated on a third 60-trial blind sample.
- Local `.venv` ran Python `3.12.16` (CI targets Python `3.11`) and Node `v22.23.5`.
- No connected `clinical-trial-populations` site build rehearsal was run because this branch touches only `like_you/` and `tests/like_you/`.
