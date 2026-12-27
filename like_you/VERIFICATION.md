# Verification Record: `like_you/` (Heart Failure)

Date: 2026-12-26 (updated after follow-up Parts 1 to 6). All checks ran against pinned commits and saved local files. Always distinguish **trials** from **people**.

## Pinned Sources and Holdout Guard

- Site dataset projection: `clinical-trial-populations` commit `e132699` (81,495 trials with posted results, extracted `2026-12-20T11:54:21.075310+00:00`).
- Engine base commit: `civicsample-engine` commit `dd512be` (branch `gemini/like-you-data`; frozen v1 seed schema commit `827199c`; frozen reader `v1.3.0` commit `480fa4b`).
- Saved raw archive: `like_you/data/raw_studies.jsonl.gz` (6.04 MiB, `6,330,765` bytes, SHA-256 `900a8977944c0a5f93981cdc11cfd4a60c61c8c036773bbca1e1f1e41eb2d440`, fetched 2026-12-26 from ClinicalTrials.gov API v2; contact blocks, `locations[].facility`, legacy `responsibleParty` name/org fields, `references[].citation`, emails, and non-protected free-text doctor/citation names stripped; original pre-redaction `raw_http_sha256` kept in `_like_you_meta`).
- Frozen rule reader: `like_you/rules_reader.py` (`like_you_rules_reader/1.3.0`, SHA-256 `e9600805e105812eb524219676d196fefe033b368f29f578d6cbcbf691ff741c`, unchanged since `480fa4b`).
- Holdout exclusion: `data/outcomes/index.json` at `e132699` (SHA-256 `20aa8b6ea3bcb8b76b63a01251bbb3367b8f9b1b87962f4ae23f0306abc883d2`) has 598 rows and 23 `in_audit: true` holdouts. **0 of 833** fetched heart failure trials are holdouts; `refuse_holdout_mentions` ran actively against restored `outcomes_index.json` on `like_you/export/v1/` and `like_you/data/` with 0 hits.

## Raw Archive Redaction Verification (from `55d9ca0`)

- Cleaned `like_you/data/raw_studies.jsonl.gz` offline with `like_you/fetch_studies.py --clean-existing` (`6,330,765` bytes, SHA-256 `900a8977944c0a5f93981cdc11cfd4a60c61c8c036773bbca1e1f1e41eb2d440`).
- **Structured fields removed:** `contactsLocationsModule.centralContacts`, `contactsLocationsModule.overallOfficials`, `locations[].contacts`, `locations[].facility` (`25,744` entries removed; `country`, `city`, `state`, `zip`, `geoPoint`, `status`, and location counts kept), `responsibleParty` keys other than `type` (removing `oldNameTitle` and `oldOrganization` in `9` studies), `references[].citation` (`2,648` entries removed; `2,606` numeric `pmid` values and `type` kept), and `resultsSection.moreInfoModule.pointOfContact`.
- **Free-text redactions:** general structural regexes replaced doctor names (`[name-redacted]`) and inline author citations (`[citation-redacted]`) in `95` non-protected field strings, after email scrubbing (`[email-redacted]`).
- **Rebuilt exports unchanged:** rebuilding `like_you/export_v1.py` and `like_you/build_picture.py` from the cleaned archive produced byte-for-byte identical `trials.json`, `rules.json` (`a49afcc5...`), `took_part.json`, `turned_away.json`, `rule_reach.json`, `example.json`, `SCHEMA.md`, `picture.html`, and `human_check.csv`, and identical `load_saved_refs` `(pmid, ref_type)` output across all `833` IDs (`2,606` PMIDs, `833` `leadSponsor.name`, `537` `collaborators[].name`). Only `run.json` changed (`generated_at_utc` and `raw_archive_sha256`). `rules_reader.py` (`e9600805...`) was not edited.
- **What could not be redacted (counts and field names only):**
  1. `43` studies (`3` `INDIV` + `40` `OTHER`, `31` distinct strings) where `sponsorCollaboratorsModule.leadSponsor.name` is an individual sponsor-investigator (kept to preserve sponsor names and keep `trials.json` unchanged).
  2. `4` studies with inline `et al.` diagnostic or instrument references (`NCT00939640`, `NCT02543294`, `NCT02636439`, `NCT04564742`) and `2` clinical criteria eponyms (`NCT01059175`, `NCT04905290`) inside `protocolSection.eligibilityModule.eligibilityCriteria` (kept verbatim because `rules.json` stores exact quotes and character offsets; `0` `Dr.`/`Prof.` mentions appear in `eligibilityCriteria`, `preAssignmentDetails`, or `recruitmentDetails`).
  3. Single-surname method or clinical eponyms in non-reader prose without titles, degrees, `et al.`, or `(Author, YYYY)` syntax (for example `NCT03615469`, `NCT03988621`, `NCT05492500`, and standard clinical eponyms such as Cockcroft-Gault, Framingham, and Kaplan-Meier).
  4. Earlier commits on branch `gemini/like-you-data` retain the prior `raw_studies.jsonl.gz` blob in branch git history until PR #147 is squash merged.

## Cohort Counts and Participant Skew

- Total archived records: **833 unique trials** (0 duplicates across `trials.json`, `took_part.json`, `turned_away.json`, and `raw_studies.jsonl.gz`).
- Posted-results heart failure cohort: **830 trials** (`700` with `heart_failure_is_main_condition == "yes"`, `130` multi-condition).
- Recruiting seed trials (no posted results yet): **3 trials** (`NCT06008197`, `NCT06024746`, `NCT06033950`), all `main_hf == "yes"`.
- US-only sites: **473 of 830** posted-results trials (`390 of 700` main-condition trials).
- **Participant sums (skewed by observational and multi-condition mega-trials):** `3,587,102` people enrolled, `2,271,780` baseline participants across 830 posted-results trials (`752` interventional hold `440,645` baseline = `19.4%`; `78` observational hold `1,831,135` baseline = `80.6%`).

## Follow-up Part 1: Kidney Rule Fixes and `unit_in_quote`

- Reconciliation of `62` rows (`60` studies) vs prior `VERIFICATION.md` count of `48`: in `97c675f`, `62` `egfr` rows in `60` studies lacked `"1.73"` in `quote` yet carried `unit == "mL/min/1.73m2"`: `46` wrote `mL/min` (or `Milliliter per minute`) without `1.73`, `2` wrote `mL/min/m2` (`NCT02256345`, `NCT02606253`; grouped with `mL/min` in the prior `48` regex), `3` wrote other units (`cc/hr`, `ml/kg*min`, `mL`), and `11` wrote no unit at all (`46 + 2 + 3 + 11 = 62`).
- Added `unit_in_quote` (exact substring of `quote` or `null`) and `is_alternative_pathway`; never assumes `1.73` or any missing unit (`0` assumed `1.73` units across `4,622` rules). In `v1.3.0`, the `230` `egfr` rows break down cleanly into `164` with `1.73` in `unit_in_quote`, `53` non-null without `1.73`, and `13` with `unit_in_quote: null` (`66` total lacking `1.73`).
- Marked all 5 diuretic/dialysis-only trials (`NCT00531661`, `NCT02279888`, `NCT02954341`, `NCT03237858`, `NCT03387813`) conditional (`CAN'T TELL`), excluded RVEF (`NCT00751972`, `NCT01966458`), fixed compound `AND` exclusions in both orderings (`NCT03300427`, `NCT04153136`), and fixed mandatory `must_have` conjunction evaluation (`NCT01381172` `lvef=20 -> RULE`).
- Full before-and-after diff of all `149` changed, added, or removed kidney and potassium rows vs `97c675f`: [KIDNEY_FIXES.md](KIDNEY_FIXES.md).
- **Corrected `kidney = 23` count:** after Part 1 (`rules_reader.py` v1.3.0), `830` posted studies gave `140` `RULE`, `180` `CAN'T TELL`, `510` `NOT REPORTED` (`133` / `157` / `410` on `700` main-HF). After adding the unit-compatibility guard (`83c236a`, `classifier.py` and `build_picture.py`, leaving `rules_reader.py` frozen), `830` posted studies gave `138` `RULE`, `186` `CAN'T TELL`, `506` `NOT REPORTED` (`2` moved `RULE -> CAN'T TELL`: `NCT02173548`, `NCT02256345`; `4` moved `NOT REPORTED -> CAN'T TELL`: `NCT01102140`, `NCT02606253`, `NCT02769351`, `NCT03318809`). After retaining conditional CrCl rules in the kidney ambiguity fallback (`NCT02827500` moved `NOT REPORTED -> CAN'T TELL`), `830` posted studies give **`138` `RULE`**, **`187` `CAN'T TELL`**, **`505` `NOT REPORTED`**; `700` main-HF studies give **`131` `RULE`**, **`163` `CAN'T TELL`**, **`406` `NOT REPORTED`**.

## Part 2: Entry Rules (`rules.json`) and Shipped `v1.3.0` Blind Audit

- Final export (`like_you/export/v1/rules.json`, `like_you_rules_reader/1.3.0` + `eligibility/1.0.1` fallback): **4,622 rule rows** (`4,535` from `v1.3.0`, `87` from `eligibility/1.0.1`).
  - Rows by measure: `time_window` 2,637 (**not reliable, don't use**; excluded from `place_trial` and the shipped `v1.3.0` audit), `age` 642 (**check the quote first**), `lvef` 481 (**check the quote first**), `sbp` 303 (**not reliable, don't use**), `egfr` 230, `language` 113 (**not reliable, don't use**), `potassium` 99, `dbp` 82 (**not reliable, don't use**), `creatinine_clearance` 35.
  - Quote integrity: **4,622 / 4,622** rows satisfy `raw_text[start_char:end_char] == quote`, rebuild `quote_plain` deterministically (`prefix + body == quote` and `body.replace("\\", "") == quote_plain`, `0` backslashes in `quote_plain`), and carry `"checked by a person": false` and `"checked_by_a_person": false`.
- Trial-level unconditional renal limits (unique **trials**, posted `830` | main-HF `700`): `egfr` **189 | 178**, `creatinine_clearance`-only **26 | 20**, both **2 | 2**.
  - Unconditional `egfr` limit buckets (`830 | 700`): `15`: `16 | 14`; `20`: `30 | 29`; `25`: `21 | 21`; **`30`: `99 | 92`** (most common); `35`: `2 | 2`; `40`: `2 | 2`; `45`: `14 | 14`; `50`: `2 | 2`; `60`: `9 | 7`; `75`: `3 | 3`; `90`: `2 | 2`.
- **Shipped `v1.3.0` 60-study disjoint blind audit** (`seed = 20261229`, `"read by AI, not checked by a person"`, `like_you/data/rule_audit_60_shipped.json`, pairwise disjoint from earlier 120-trial `20261226` and 60-trial `20261227` audits -> `240` unique trials). Blind Reader A vs B agreed on **`473/480` (`98.5%`)** cells (`60/60` on `egfr`, `creatinine_clearance`, `potassium`, `dbp`; `59/60` `lvef`, `sbp`; `58/60` `language`; `57/60` `age`); 3rd blind adjudicator settled 7 disagreements. Exact Clopper-Pearson 95% CIs computed via binomial tail sums (rate among studies with a limit shown first):

| Measure | Reliability label | Among studies with a limit (95% CI) | Among true-or-reader studies | All 60 studies (95% CI) | Miss-only / Wrong-only / Both (`miss_any`, `wrong_any`) | Value/presence only / 60 |
| --- | --- | --- | --- | --- | --- | ---: |
| `potassium` | audited | 0/7 (0.0%, 0.0% to 41.0%) | 0/7 (0.0%) | 0/60 (0.0%, 0.0% to 6.0%) | 0 / 0 / 0 (`0`, `0`) | 0/60 |
| `egfr` | audited | 1/17 (5.9%, 0.1% to 28.7%) | 1/17 (5.9%) | 1/60 (1.7%, 0.0% to 8.9%) | 0 / 0 / 1 (`1`, `1`) | 0/60 |
| `creatinine_clearance` | audited (cond-only) | 1/1 (100.0%, 2.5% to 100.0%) | 1/1 (100.0%) | 1/60 (1.7%, 0.0% to 8.9%) | 0 / 0 / 1 (`1`, `1`) | 0/60 |
| `lvef` | check the quote first | 4/24 (16.7%, 4.7% to 37.4%) | 5/25 (20.0%) | 5/60 (8.3%, 2.8% to 18.4%) | 1 / 2 / 2 (`3`, `4`) | 4/60 |
| `age` | check the quote first | 7/40 (17.5%, 7.3% to 32.8%) | 8/41 (19.5%) | 8/60 (13.3%, 5.9% to 24.6%) | 4 / 2 / 2 (`6`, `4`) | 5/60 |
| `dbp` | not reliable, don't use | 2/6 (33.3%, 4.3% to 77.7%) | 2/6 (33.3%) | 2/60 (3.3%, 0.4% to 11.5%) | 1 / 1 / 0 (`1`, `1`) | 2/60 |
| `language` | not reliable, don't use | 4/10 (40.0%, 12.2% to 73.8%) | 4/10 (40.0%) | 4/60 (6.7%, 1.8% to 16.2%) | 2 / 0 / 2 (`4`, `2`) | 2/60 |
| `sbp` | not reliable, don't use | 9/20 (45.0%, 23.1% to 68.5%) | 9/20 (45.0%) | 9/60 (15.0%, 7.1% to 26.6%) | 4 / 0 / 5 (`9`, `5`) | 8/60 |

- Prior validation (`rule_audit_60_validation.json`, `v1.1.0`, `seed = 20261227`) flagged `time_window` at **`21/60` (`35.0%`, 95% CI `23.1%` to `48.4%`)**. `SCHEMA.md` and `run.json.measure_reliability` (with `measure_reliability_notes`) now flag `sbp`, `dbp`, `language`, and `time_window` as `"not reliable, don't use"` and `lvef` and `age` as `"check the quote first"`.
- `rules_reader.py` v1.3.0 was kept frozen after scoring, so `rule_audit_60_shipped.json` covers the exact shipped code. Known weaknesses documented rather than patched post-test: `sbp` (`NCT04435626` missed `>= 180` mmHg; `NCT01953874`/`NCT03505788` polarity bugs; `NCT03717194` DBP misread as SBP; `NCT04531280` risk-score components), `language` (`NCT05708846` 11-language double negation; `NCT02819973` generic language barriers), `_PRIOR_HISTORY_RE` over-matching measurement-recency clauses (`NCT01420393` `lvef > 45%` alternative branch marked conditional with note `"previous 12 months or preserved LV function ("`, and `NCT05492500` `lvef < 50%` marked conditional with note `"prior 12 months is not required in situations where"`; neither trial is in `rule_audit_60_shipped.json`), cross-characteristic OR criteria treated as unconditional (`NCT00004562` `EF <50% or site of occlusion is proximal`; `NCT00126425` reduced LVEF or healthy volunteers), and historical fallback LVEF thresholds exported without alternative/conditional marking (`NCT01800968` `<=40%` or `<=30%`; `NCT03037931` OR-joined screening and historical thresholds).

## Part 3 & Part 4: Participation, Registry Flow, and 100 Main-HF Papers

- **Who took part (`took_part.json`, `830` posted | `700` main-HF):** sex **819 | 689**, race **506 | 422**, ethnicity **263 | 211**, categorical age **266 | 223**, continuous-only age **523 | 440**, multi-characteristic combinations **3 | 1** (`0` combine sex or age with another characteristic). `FINEARTS-HF` (`NCT04435626`): `6,016` enrolled, `6,001` baseline (`2,732` women, `3,269` men, `88` Black, `4,735` White, `996` Asian).
- **Partial combined tables (`took_part.py`):** When `denominator_balanced` is present in extractor `flags`, `table_total` preserves `max(row_sum, omb_sum)` (and ethnicity `unknown_inferred_by_extractor` records `max(0, table_total - row_sum)`), keeping `groups` and `known_total` strictly from recognized rows without inventing unlisted counts (`NCT04584645` Hispanic: `694 / 11,237` -> `FEW`).
- **Categorical clinical brackets (v1 scope boundary):** Per Part 3 and Part 5, `took_part.json` covers demographics (`sex`, `race`, `ethnicity`, `age`) only, and clinical queries without a blocking rule return `"allowed, number not reported"`. Across `830` posted trials, `23` post categorical LVEF rows and `5` post categorical eGFR/CrCl rows (mostly wide dichotomies).
- **Registry flow (`turned_away.json`):** **0 of 830 trials** directly describe the age, sex, or race of people turned away in ClinicalTrials.gov flow notes (`1` trial, `NCT01375673`, lets you deduce `15` screened women were not enrolled). Blind 100-trial flow re-read (`seed = 20261228`): `100/100` agreement on `describes_turned_away_people`.
- **100 main-HF papers check (`papers_screening_100.json`, [PAPERS_FINDINGS.md](PAPERS_FINDINGS.md), `seed = 20261230`, `"read by AI, not checked by a person"`):**
  - 3 mutually exclusive groups summing to 100: **`25` `pmc_full_text_read`**, **`30` `paper_found_no_free_pmc_full_text`** (`28` no `PMCID`, `2` publisher-restricted XML), **`45` `no_main_results_paper_found`**.
  - Among 25 readable free PMC papers: **`0/25`** (`0.0%`, 95% CI `0.0%` to `13.7%`) directly describe age/sex/race of non-enrolled people; **`0/25`** deducible; **`1/25`** (`NCT04737759`) qualitative unquantified remark only. Screened `10/25`, not-enrolled `12/25`, reasons `11/25`, external supplement flow `2/25`.
  - Free PMC over-represents smaller US non-industry studies (median `74` enrolled, `68.0%` US-only, `28.0%` industry) vs paywalled/restricted papers (median `339.5`, `30.0%` US-only, `76.7%` industry).
  - Full PMC XML bodies stayed in session scratch only (per-article `pmc_xml_sha256` saved) so no in-text author names or full journal articles enter git. Stopped `pmcoa.cgi` after one HTTP `429` and queried only `eutils.ncbi.nlm.nih.gov` `efetch` at `1.2s` delay.

## Part 5: Human Review Sheet (`human_check.csv`)

- Built by `like_you/build_human_check.py` (`seed = 20261231`, `60` rows: `25` kidney, `15` `lvef`, `10` `potassium`, `10` BP; `17,217` bytes, SHA-256 `6d7b8197fe240495bbeaccec0149046d3c9291ced9da43e11fa22c58faaf2d42`).
- Uses `unit_in_quote` as written (or `"with no unit written in the quote"`, never assuming `1.73`). All 4 human columns (`right_or_wrong`, `the_correct_value`, `who_checked`, `date`) are strictly blank.

## Part 5 (`place_trial` across 830 Posted Trials, `v1.3.0` + unit guard + partial-table fix + conditional CrCl fallback)

| Query | TOOK PART | RULE | FEW | NOT REPORTED | CAN'T TELL | FINEARTS-HF (`NCT04435626`) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| woman (`sex=female`) | 620 | 4 | 188 | 12 | 6 | TOOK PART |
| age 78 (`age=78`) | 169 | 65 | 61 | 527 | 8 | NOT REPORTED |
| LVEF 32 (`lvef=32`) | 0 | 106 | 0 | 716 | 8 | RULE |
| kidney 23 (`kidney=23`) | 0 | 138 | 0 | 505 | 187 | RULE |
| kidney 25 (`kidney=25`) | 0 | 118 | 0 | 525 | 187 | NOT REPORTED |
| kidney 29 (`kidney=29`) | 0 | 117 | 0 | 526 | 187 | NOT REPORTED |
| kidney 30 (`kidney=30`) | 0 | 28 | 0 | 614 | 188 | NOT REPORTED |
| kidney 45 (`kidney=45`) | 0 | 3 | 0 | 639 | 188 | NOT REPORTED |
| kidney 60 (`kidney=60`) | 0 | 5 | 0 | 638 | 187 | NOT REPORTED |
| potassium 4.6 (`potassium=4.6`) | 0 | 1 | 0 | 822 | 7 | NOT REPORTED |
| potassium 4.7 (`potassium=4.7`) | 0 | 1 | 0 | 822 | 7 | NOT REPORTED |
| Black (`race=black_african_american`) | 377 | 0 | 60 | 357 | 36 | TOOK PART |
| Hispanic (`ethnicity=hispanic_latino`) | 175 | 0 | 67 | 571 | 17 | NOT REPORTED |
| Not Hispanic (`ethnicity=not_hispanic_latino`) | 246 | 0 | 0 | 581 | 3 | NOT REPORTED |

- Unit-compatibility guard (`classifier.py` and `build_picture.py`, leaving `rules_reader.py` frozen): routes dimensionally distinct or ambiguous units (`egfr`: `cc/hr`, `mL/kg*min`, `mL/min/m2`, `mL`, `mg/min/1.73m2` across `6` posted studies; `potassium`: `mEq/dL` across `6` posted studies) to `CAN'T TELL` instead of numeric comparison.
- Conditional CrCl fallback (`classifier.py` and `build_picture.py`): includes conditional CrCl rules after unconditional CrCl rules when no unconditional eGFR rule exists (`NCT02827500` moved `NOT REPORTED -> CAN'T TELL` on `kidney`).
- Partial combined table denominator fix (`took_part.py`): moved `4` US-only trials (`NCT00847288`, `NCT00940888`, `NCT03245255`, `NCT04584645`) from `TOOK PART` to `FEW` on `ethnicity=hispanic_latino` (`700` main-HF: `146` `TOOK PART`, `49` `FEW`, `491` `NOT REPORTED`, `14` `CAN'T TELL`).

## Part 6 & Part 7: NHANES and `picture.html`

- NHANES 2011 to 2023 (race-free 2021 CKD-EPI, self-reported `MCQ160B == 1`, excludes nursing homes, age top-coded at 80; valid eGFR `n = 1,028`): `<20`: `1.9%` (`1.0%` to `3.3%`), `<25`: `3.2%` (`2.1%` to `4.7%`), `<30`: `5.2%` (`3.9%` to `6.7%`), `<45`: `16.0%` (`13.7%` to `18.6%`), `<60`: `32.7%` (`29.7%` to `35.8%`). Validated against Walther et al. (2022) (`n = 39,156`).
- `like_you/picture.html` (`1,779,276` bytes, `830` trials, offline single file): 100% Node/Python parity across `26 x 830 = 21,580` placements; unit-as-written detail check verified (`NCT03334188` renders `egfr < 15 (mL/min)` with zero `1.73` and zero backslashes; `NCT02769351` and `NCT02173548` return `CAN'T TELL`); footer and query notes show limit-study error rates first and reliability labels; Playwright screenshots were inspected on `45fb244` (layout and CSS are unchanged).

## What Was Not Checked

- No human clinician or reviewer has filled in `like_you/human_check.csv` or verified the AI-read rules, flow notes, or PMC papers trial by trial.
- Thirty paywalled/publisher-restricted primary papers and embedded CONSORT figure images / external supplementary PDFs in PMC were not read.
- Local `.venv` ran Python `3.12.16` (CI targets Python `3.11`) and Node `v22.23.5`.
- No connected `clinical-trial-populations` site build rehearsal was run because this branch changes only `like_you/` and `tests/like_you/`.
- Playwright screenshots were not re-captured after `45fb244` (JavaScript classification logic, embedded denominator values, and label text only; Node parity tests re-verified every placement).
