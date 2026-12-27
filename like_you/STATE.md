# State: `like_you/`

Last updated: 2026-12-26 (Follow-up Part 1 complete; `rules_reader.py` v1.3.0 frozen)

## Done
- **Initial build (`827199c`, `97c675f`, Draft PR #147):** Parts 0 through 8 completed on `gemini/like-you-data` (`833` archived studies, `830` posted-results, `700` main-HF).
- **Follow-up Step 0 (CI shallow-clone fix):** embedded `FROZEN_SEED_KEYS` from `827199c` in `tests/like_you/test_export_contract.py` so shallow GitHub Actions clones still enforce the frozen v1 schema.
- **Follow-up Part 1 (frozen `rules_reader.py` v1.3.0, SHA-256 `e9600805e105812eb524219676d196fefe033b368f29f578d6cbcbf691ff741c`):**
  - Reconciled `62` rows (`60` studies) vs `VERIFICATION.md`'s `48`: `48` rows wrote `mL/min` without `1.73`, `3` wrote other non-`1.73` units (`cc/hr`, `ml/kg*min`, `mL`), and `11` wrote no unit.
  - Added `unit_in_quote` and `is_alternative_pathway`; stopped assuming `mL/min/1.73m2` or any missing unit (`0` violations across `4,622` rules).
  - Marked all 5 Part 1b diuretic/dialysis studies (`NCT00531661`, `NCT02279888`, `NCT02954341`, `NCT03237858`, `NCT03387813`) conditional; fixed Codex #1 (mandatory `must_have` conjunctions, `NCT01381172` `lvef=20` -> `RULE`), Codex #2 (RVEF excluded), Codex #3 (compound `AND` exclusions in both orderings -> conditional `CAN'T TELL`), `defined as` false conditionals, `mEq/dL` typos, `equal or less than`, missing range bounds (`NCT00982423`, `NCT01132846`, `NCT01544998`, `NCT01807221`, `NCT02002702`, `NCT02007720`, `NCT02064868`), and non-patient age fallbacks.
  - Synced `like_you/build_picture.py` JS evaluator and unit-as-written detail line; `33/33` `tests/like_you` pass (`0` unsatisfiable pairs, 100% Node/Python parity).
  - Corrected `kidney=23` across `830` posted studies: **`140` `RULE`, `180` `CAN'T TELL`, `510` `NOT REPORTED`** (`9` left `RULE`, `4` entered `RULE` vs `145` prior). Across `700` main-HF studies: `133` `RULE`, `157` `CAN'T TELL`, `410` `NOT REPORTED`.
  - Documented complete before-and-after diff (`149` changed/added/removed kidney & potassium rows) in `like_you/KIDNEY_FIXES.md`.

## Next
- **Part 2:** Draw 60 fresh disjoint posted-results studies (`seed = 20261229`) unused in either earlier check; blind dual read + third adjudicator on frozen `rules_reader.py` v1.3.0; report missed/wrong apart with 95% CIs and error rate among studies with a limit; mark `time_window` `"not reliable, don't use"` in `SCHEMA.md` and `run.json`.
- **Part 3:** `quote_plain` helper + export + `SCHEMA.md` + rebuild tests.
- **Part 4:** Commit `PAPERS_PLAN.md`, then sample 100 of 700 main-HF studies via PubMed + free PMC full text (`seed = 20261230`).
- **Part 5:** `like_you/human_check.csv` (60 rows, blank human columns).
- **Part 6:** Final `picture.html` rebuild with Part 4 findings, shipped `v1.3.0` error rates, parity tests, and 390/1280 screenshot inspection.
- **Finish:** Independent Recounter, full `verify.md` checks, push to PR #147, reply/resolve 3 Codex threads, `@codex review`, verify CI green, `<250`-word report.

## Open Questions / Needs Owner
- Human review of AI-read rules (using `like_you/human_check.csv` once built in Part 5) and participant flow notes remains pending.

