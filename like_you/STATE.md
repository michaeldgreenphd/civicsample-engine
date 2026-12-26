# State: `like_you/`

Last updated: 2026-12-26 (All parts 0 through 8 and verification complete; ready for draft PR)

## Done
- **Part 0:** branched `gemini/like-you-data` from `dd512be`; verified baseline counts on `clinical-trial-populations` (`e132699`); confirmed 0 of 833 trials are `in_audit` holdouts; wrote `like_you/PRIOR_WORK.md` and `like_you/PLAN.md` (with dated Amendment Log).
- **Part 1:** fetched all 830 posted-results heart failure trials plus 3 recruiting seeds (`NCT06033950`, `NCT06008197`, `NCT06024746`) from ClinicalTrials.gov API v2; stripped contact blocks and scrubbed emails; saved deterministically to `like_you/data/raw_studies.jsonl.gz` (6.62 MiB, SHA-256 `51c6eb6ba2c1...`) with manifest.
- **Early Part 8 (`827199c`):** froze v1 export schema with the 4 seed trials (`NCT04435626`, `NCT06033950`, `NCT06008197`, `NCT06024746`).
- **Part 2:** completed 120-trial blind audit (`seed = 20261226`), logged `eligibility/` defects in `like_you/PARSER_ISSUES.md`, built `rules_reader.py` v1.1.0, validated blindly on 60 fresh disjoint trials (`seed = 20261227`), then applied surgical post-breaker fixes in `rules_reader.py` v1.2.0 (`4,622` quote-backed rules exported across 833 trials; `194` of `830` posted trials have an unconditional numeric eGFR limit, most commonly `30 mL/min/1.73 m2` in `99` trials).
- **Part 3:** verified `took_part.json` across 830 posted-results trials (`700` main-HF); fixed combined race/ethnicity table `not_hispanic_latino` counts and `NCT03133793` duplicate unknown (`0` sum mismatches across 263 ethnicity-reported trials).
- **Part 4:** directly read all 431 non-empty `preAssignmentDetails` / `recruitmentDetails` notes and completed 100-trial blind re-read (`seed = 20261228`); `0` of `830` trials directly describe turned-away demographics in flow notes (`NCT01375673` deducible `15` screened women not enrolled).
- **Part 5:** updated `classifier.py` with age unit conversion and multi-cohort `must_have` OR pathways (`0` unsatisfiable `(trial, characteristic)` pairs across all 830 trials on 7 numeric measures).
- **Part 6:** downloaded/verified 17 CDC NHANES XPT files (2011 to 2023, 11.2 non-overlapping years); Walther et al. (2022) `n = 39,156` exact match; overall race-free 2021 CKD-EPI eGFR exclusion `<20: 1.9%`, `<25: 3.2%`, `<30: 5.2%`, `<45: 16.0%`, `<60: 32.7%` (Parker et al. 2017 suppression applied).
- **Part 7:** built single-file offline `like_you/picture.html` (`1,706,785` bytes, 830 trials, `prefers-reduced-motion`), verified 100% Node/Python parity (`8,300` placements), visually inspected `390px` and `1280px` screenshots, passed fresh blind visual reading check, and polished labels/diamond/ticks.
- **Full Part 8 & Verification:** exported full 833-trial `like_you/export/v1/`, passed all 28 tests in `tests/like_you/`, passed Independent Recounter and Adversarial Breaker audits (documented in `like_you/VERIFICATION.md`), confirmed 0 missing AST type hints.

## Next
- Run full repository CI gates, clean `/tmp` caches, commit and push `gemini/like-you-data`, open draft PR against `main`, post `@codex review`.

## Open Questions / Needs Owner
- Review the draft PR and decide whether to fund/schedule a human audit of AI-read rules (especially `lvef` `4/60` and `time_window` `21/60`) and participant flow notes before clinical or production reliance.
- Separate app session should read `like_you/export/v1/` and check against `SCHEMA.md`, `run.json`, and `example.json`.
