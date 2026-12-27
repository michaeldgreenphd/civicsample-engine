# Parser Issues Found in `eligibility/` (Read-Only Log)

Per project rules, `eligibility/` was NOT edited on this branch. Every defect below was found by comparing standalone `eligibility/` (`1.0.1`) against the raw ClinicalTrials.gov API v2 text and the blind 120-trial audit (`like_you/data/rule_audit_120_results.json`, `seed = 20261226`, `"read by AI, not checked by a person"`).

`like_you/rules_reader.py` works around these issues inside `like_you/` without modifying `eligibility/`.

## Summary Error Rates of Standalone `eligibility/` on the 120-Trial Blind Audit

- `egfr`: **27 / 27 trials with a limit (100.0%)**; 27 / 120 trials (22.5%): missed all 27 trials with numeric eGFR limits.
- `creatinine_clearance`: **5 / 5 trials with a limit (100.0%)**; 5 / 120 trials (4.2%): missed all 5 trials with numeric CrCl limits.
- `lvef`: **47 / 51 trials with a limit (92.2%)**; 48 / 120 trials (40.0%): 46 missed, 1 wrong/extra, 1 both.
- `age` (free text): **46 / 82 trials with a limit (56.1%)**; 46 / 120 trials (38.3%): 44 missed, 2 both.
- `language`: **8 / 18 trials with a limit (44.4%)**; 8 / 120 trials (6.7%): 8 missed out of 18 trials with language or literacy rules.

## Specific Defects

### 1. Markdown-escaped comparators (`\<`, `\>`, `\<=`, `\>=`) break numeric extraction
ClinicalTrials.gov API v2 escapes `<` and `>` inside `eligibilityCriteria` markdown strings as `\<` and `\>`. `eligibility/` does not normalize backslash-escaped comparators before parsing thresholds.

- `NCT04435626` (FINEARTS-HF):
  - Quote: `eGFR \<25 mL/min/1.73m2 at Visit 1`
  - `eligibility/` output: `renal_function.status = "not_mentioned"`, `extracted_thresholds = {}`
  - Right value: `egfr < 25 mL/min/1.73m2` (`must_not_have`)
- `NCT06033950` (FINALITY-HF):
  - Quote: `Estimated glomerular filtration rate (eGFR) \<25 mL/min/1.73m2`
  - `eligibility/` output: `renal_function.status = "not_mentioned"`, `extracted_thresholds = {}`
  - Right value: `egfr < 25 mL/min/1.73m2` (`must_not_have`)
- `NCT06008197` (REDEFINE-HF):
  - Quote: `eGFR \<25 mL/min/1.73m2`
  - `eligibility/` output: `renal_function.status = "not_mentioned"`, `extracted_thresholds = {}`
  - Right value: `egfr < 25 mL/min/1.73m2` (`must_not_have`)
- `NCT06024746` (CONFIRMATION-HF):
  - Quote: `eGFR \<30 mL/min/1.73m2`
  - `eligibility/` output: `renal_function.status = "not_mentioned"`, `extracted_thresholds = {}`
  - Right value: `egfr < 30 mL/min/1.73m2` (`must_not_have`)
- `NCT00843986`:
  - Quote: `Calculated creatinine clearance \< 30 mL/min/1.73 m2 as estimated by the Modification of Diet in Renal Disease (MDRD) equation`
  - `eligibility/` output: `renal_function.status = "strictly_excluded"`, `extracted_thresholds = {}`
  - Right value: `egfr < 30 mL/min/1.73m2` (`must_not_have`; MDRD in `mL/min/1.73m2` estimates eGFR)

### 2. Post-value comparator wording missed on cardiac function
- `NCT06008197` (REDEFINE-HF):
  - Quote: `left ventricular ejection fraction (LVEF) (40% or higher)`
  - `eligibility/` output: `cardiac_function.status = "strictly_excluded"`, `extracted_thresholds = {}` (triggered by acute myocardial infarction within 30 days in Exclusion rather than capturing the LVEF requirement)
  - Right value: `lvef >= 40%` (`must_have`)
- `NCT06024746` (CONFIRMATION-HF):
  - `eligibility/` output: `cardiac_function.status = "strictly_excluded"`, `extracted_thresholds = {}` (acute cardiac event phrase in Exclusion treated as cardiac function exclusion without LVEF limit)

### 3. Missing strict vs inclusive comparator metadata on renal and cardiac thresholds
`eligibility/` stores `egfr_min`, `crcl_min`, `lvef_min_pct`, and `lvef_max_pct` as bare floats without `min_inclusive` / `max_inclusive` flags, so `< 25` and `<= 25` cannot be separated from `extracted_thresholds` alone.

### 4. Spaced operators, decimal fractions, and prefix-value LVEF ranges missed
- `NCT00095238`: `\> = 45%` missed by `eligibility/` (and read as `=` by `rules_reader` v1.0.0) -> right value `lvef >= 45%`.
- `NCT01726049`: `\> or =45%` missed -> right value `lvef >= 45%`.
- `NCT02524145`: `ejection fraction \> 0.50` missed -> right value `lvef > 50%`.
- `NCT03127852`: `EF\<0.40` missed -> right value `lvef < 40%`.
- `NCT02754518`: `25%≤ Left Ventricular Ejection Fraction (LVEF) ≤40%` missed -> right value `lvef >= 25%` and `<= 40%`.

### 5. Free-text age phrasings missed
`eligibility/` missed 44 of 82 positive free-text age trials in the 120-trial blind audit, including patterns such as:
- `NCT00067236`: `Be at least 18 years of age but not older than 80 years of age at screening` -> `age >= 18` and `age <= 80`.
- `NCT00585104`: `Under age 18` (Exclusion) -> `age >= 18`.
- `NCT01297283`: `patient younger than 18 years` (Exclusion) -> `age >= 18`.
- `NCT01441583`: `whose age is 18 or above` -> `age >= 18`.
- `NCT02232126`: `Age 65 or more` / `Age 75 or more` -> `age >= 65` / `age >= 75`.
- `NCT02825966`: `18 years of age or older` -> `age >= 18`.
- `NCT03031847`: `Age \>/= 75 years` -> `age >= 75`.

### 6. Language and literacy rules missed
`eligibility/` missed 8 of 18 positive language/literacy trials in the 120-trial blind audit:
- `NCT01726049`: `Unable to read and comprehend Dutch language`
- `NCT01877343`: `Speaks and understands English`
- `NCT02825966`: `Mental, visual, physical, literacy, and auditory limitations that prevent interaction with the WCD equipment.`
- `NCT03127852`: `Patient or their caregiver speaks and reads English adequately to provide informed consent and understand the text prompts in the application.`
- `NCT03446313`: `Lack of English proficiency/literacy`
- `NCT03491800`: `Must speak English`
- `NCT04584645`: `Speaks, reads, and understands English`
- `NCT05830318`: `English language restriction`

### 7. Non-recipient and medication-indication sections not separated
- `NCT03146741`: contains a `"Donor Organ Selection Criteria"` section (`Age <=55 years`, `LVEF >=50%`) that applies to donor hearts, not trial participants.
- `NCT03923530`: mentions `LVEF <=40%` under background medication guidance rather than enrollment eligibility.

### 8. Serum creatinine vs eGFR/CrCl note
`eligibility/` keeps `creatinine` separate from `egfr`/`crcl` in `extracted_thresholds`, which is correct. Note that `NCT00843986` literally wrote `"Calculated creatinine clearance"` while naming MDRD and `mL/min/1.73 m2`; `NCT03756285` wrote `"Creatinine clearance by ... CKD-EPI eGFR <30 ml/min/1.73m2"`. Both clinically specify eGFR, not Cockcroft-Gault CrCl.

### 9. Hyphenated and pathway section headers missed by `eligibility.sections`
`eligibility.sections.parse_eligibility_sections` expects a colon after `Inclusion Criteria` / `Exclusion Criteria` and misses hyphenated or pathway-qualified headers, leaving subsequent clauses classified under the wrong section (inverting `must_not_have` exclusions into `must_have` inclusions or vice versa):
- `NCT02941705`: `Exclusion criteria-Specific to HFpEF` left item 13 (`eGFR \< 30 mL/min/1.73 m2; serum potassium \> 5.5 mmol/L`) and item 7 (`Systolic blood pressure \> 150 mmHg`) in `inclusion` (`must_have`).
- `NCT02157506`: `Exclusion Criteria- - In order to be eligible for study participation, a patient MUST NOT:` left `eGFR < 30` and `SBP > 150 or < 100` in `inclusion` (`must_have`).
- `NCT03170219`: `Inclusion Criteria for Pathway 2 (...)` left `Age > 18 years` in `exclusion` (`must_not_have`).
`like_you/rules_reader.py` v1.2.0 adds a local header-override pass without modifying `eligibility/`.

