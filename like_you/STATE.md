# State: `like_you/`

Last updated: 2026-12-26 (Follow-up Part 2 complete; `v1.3.0` 60-study disjoint blind audit scored)

## Done
- **Initial build (`827199c`, `97c675f`, Draft PR #147):** Parts 0 through 8 completed on `gemini/like-you-data` (`833` archived studies, `830` posted-results, `700` main-HF).
- **Follow-up Step 0 (CI shallow-clone fix):** embedded `FROZEN_SEED_KEYS` from `827199c` in `tests/like_you/test_export_contract.py` so shallow GitHub Actions clones still enforce the frozen v1 schema.
- **Follow-up Part 1 (`480fa4b`, frozen `rules_reader.py` v1.3.0, SHA-256 `e9600805e105812eb524219676d196fefe033b368f29f578d6cbcbf691ff741c`):**
  - Reconciled `62` rows (`60` studies) vs `VERIFICATION.md`'s `48`: `48` rows wrote `mL/min` without `1.73`, `3` wrote other non-`1.73` units (`cc/hr`, `ml/kg*min`, `mL`), and `11` wrote no unit.
  - Added `unit_in_quote` and `is_alternative_pathway`; stopped assuming `mL/min/1.73m2` or any missing unit (`0` violations across `4,622` rules).
  - Marked all 5 Part 1b diuretic/dialysis studies conditional; fixed Codex #1, #2, #3; corrected `kidney=23` across `830` posted studies to **`140` `RULE`, `180` `CAN'T TELL`, `510` `NOT REPORTED`** (`700` main-HF: `133` `RULE`, `157` `CAN'T TELL`, `410` `NOT REPORTED`).
  - Documented before-and-after diff (`149` changed/added/removed kidney & potassium rows) in `like_you/KIDNEY_FIXES.md`.
- **Follow-up Part 2 (shipped `v1.3.0` 60-study disjoint blind audit, `like_you/data/rule_audit_60_shipped.json`, `seed = 20261229`, `"read by AI, not checked by a person"`):**
  - Pairwise disjoint from earlier 120-trial (`20261226`) and 60-trial (`20261227`) audits (`240` unique trials). Blind reader A vs B agreed on `473/480` (`98.5%`) cells; 3rd blind adjudicator settled 7 disagreements.
  - `rules_reader.py` v1.3.0 kept frozen unchanged. Strict error rates (all 60 | among true-limit studies): `potassium` `0/60` (`0/7`), `egfr` `1/60` (`1/17`, `0/60` val/pres), `creatinine_clearance` `1/60` (`1/1`, cond-only), `dbp` `2/60` (`2/6`), `language` `4/60` (`4/10`), `lvef` `5/60` (`4/24`), `age` `8/60` (`7/40`), `sbp` `9/60` (`9/20`).
  - Marked `time_window` `"not reliable, don't use"` (`21/60` prior validation) in `SCHEMA.md` and `run.json`.

- **Follow-up Part 3 (`quote_plain`, `unit_in_quote`, `is_alternative_pathway` docs):**
  - Added `like_you/quote_plain.py` stripping only leading list markers and backslash escapes (never modifying frozen `rules_reader.py`), attached `quote_plain` to all `4,622` exported rows in `rules.json`, documented all 3 additive fields in `SCHEMA.md`, and verified exact prefix/body rebuild across all `4,622` rows plus edge cases.

- **Follow-up Part 4a (`PAPERS_PLAN.md`):** Pre-registered sampling frame (`700` main-HF studies), saved seed (`20261230`), PubMed + free PMC full-text rules, 3 mutually exclusive outcome groups, blind dual reading protocol, CI rule, and page-wording threshold before sampling or querying.

## Next
- **Part 4b:** Run `like_you/papers_screening.py` (`seed = 20261230`), strip author names/emails, dual blind read PMC full texts + adjudicator, write `papers_screening_100.json` and `PAPERS_FINDINGS.md`.
- **Part 5:** `like_you/human_check.csv` (60 rows, blank human columns).
- **Part 6:** Final `picture.html` rebuild with Part 4 findings, shipped `v1.3.0` error rates, parity tests, and 390/1280 screenshot inspection.
- **Finish:** Independent Recounter, full `verify.md` checks, push to PR #147, reply/resolve 3 Codex threads, `@codex review`, verify CI green, `<250`-word report.

## Open Questions / Needs Owner
- Human review of AI-read rules (using `like_you/human_check.csv` once built in Part 5) and participant flow notes remains pending.
- `sbp` (`9/20` among true-limit studies, including `NCT04435626` missing `>= 180` and `NCT01953874`/`NCT03505788` polarity bugs) and `language` (`4/10`) are documented as known weaknesses of frozen `v1.3.0` rather than silently patched after testing.
