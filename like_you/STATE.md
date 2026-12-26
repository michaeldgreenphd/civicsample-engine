# State: `like_you/`

Last updated: 2026-12-26 (Part 1 + early Part 8 seed-4 schema commit)

## Done
- Part 0: checked out `gemini/like-you-data` at `dd512be`, confirmed all baseline counts on `clinical-trial-populations` (`e132699`), confirmed 0 of 833 trials are `in_audit` holdouts (`data/outcomes/index.json` has 598 rows, 23 holdouts), wrote `like_you/PRIOR_WORK.md` and `like_you/PLAN.md`.
- Part 1: fetched all 830 posted-results heart failure trials plus 3 recruiting seed trials (`NCT06033950`, `NCT06008197`, `NCT06024746`) from ClinicalTrials.gov API v2 (`9` single-record refetches for empty baseline measurements, `7` email tokens scrubbed, personal contact fields stripped), saved deterministically to `like_you/data/raw_studies.jsonl.gz` (6.62 MiB, SHA-256 `51c6eb6ba2c1...`) with manifest.
- Early Part 8 commit: built `like_you/` modules (`stats_math.py`, `cohort.py`, `rules_reader.py`, `took_part.py`, `turned_away.py`, `classifier.py`, `export_v1.py`) and exported `like_you/export/v1/` with the 4 seed trials (`NCT04435626`, `NCT06033950`, `NCT06008197`, `NCT06024746`). Schema is now frozen for v1.

## Next
- Part 2: draw 120 random trials (`seed = 20261226`), run 2 blind independent AI readers + 1 adjudicator, compute error rates with 95% Clopper-Pearson CIs, write `like_you/PARSER_ISSUES.md`, fix any measure > 5% error rate and re-check on 60 fresh trials (`seed = 20261227`).
- Part 3: extract participation across all 833 trials and scan baseline measures for multi-characteristic combinations.
- Part 4: read every non-empty `preAssignmentDetails` / `recruitmentDetails` note and have a fresh AI reader re-read 100 random trials (`seed = 20261228`).
- Part 6: download public CDC NHANES XPT files (2011 to 2023 non-overlapping, plus 2017 to 2018 for published validation), compute race-free 2021 CKD-EPI estimates and US HF demographic shares with Korn-Graubard 95% CIs and NCHS suppression rules.
- Part 5: classify all 833 trials using NHANES benchmarks for US-only `FEW` comparisons.
- Part 7: build single-file offline `like_you/picture.html`, inspect 390px and 1280px screenshots, and run a blind fresh-agent reading test.
- Full Part 8: export all 833 trials to `like_you/export/v1/` preserving the frozen schema.
- Verification: unit/parity/hygiene tests, independent recount and breaker subagents, repo CI gates, draft PR, and `@codex review`.

## Open Questions / Needs Owner
- None blocking yet.
