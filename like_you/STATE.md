# State: `like_you/`

Last updated: 2026-12-27 (Offline name and citation redaction of `raw_studies.jsonl.gz` from `55d9ca0`; `rules_reader.py` v1.3.0 and all exported tables unchanged)

## Done
- **Initial build (`827199c`, `97c675f`, Draft PR #147):** Parts 0 through 8 completed on `gemini/like-you-data` (`833` archived studies, `830` posted-results, `700` main-HF).
- **Follow-up Step 0 (CI shallow-clone fix):** embedded `FROZEN_SEED_KEYS` from `827199c` in `tests/like_you/test_export_contract.py` so shallow GitHub Actions clones still enforce the frozen v1 schema.
- **Follow-up Part 1 (`480fa4b`, frozen `rules_reader.py` v1.3.0, SHA-256 `e9600805e105812eb524219676d196fefe033b368f29f578d6cbcbf691ff741c`):**
  - Reconciled `62` rows (`60` studies) vs `VERIFICATION.md`'s `48`: `46` rows wrote `mL/min` (or `Milliliter per minute`) without `1.73`, `2` wrote `mL/min/m2` (`NCT02256345`, `NCT02606253`; grouped into the prior `48` regex), `3` wrote other non-`1.73` units (`cc/hr`, `ml/kg*min`, `mL`), and `11` wrote no unit (`46 + 2 + 3 + 11 = 62`).
  - Added `unit_in_quote` and `is_alternative_pathway`; stopped assuming `mL/min/1.73m2` or any missing unit (`0` violations across `4,622` rules).
  - Marked all 5 Part 1b diuretic/dialysis studies conditional; fixed Codex #1, #2, #3; corrected `kidney=23` across `830` posted studies to `140` `RULE`, `180` `CAN'T TELL`, `510` `NOT REPORTED` (`700` main-HF: `133` `RULE`, `157` `CAN'T TELL`, `410` `NOT REPORTED`) prior to the unit-compatibility guard and conditional CrCl fallback below.
  - Documented before-and-after diff (`149` changed/added/removed kidney & potassium rows) in `like_you/KIDNEY_FIXES.md`.
- **Follow-up Part 2 (shipped `v1.3.0` 60-study disjoint blind audit, `like_you/data/rule_audit_60_shipped.json`, `seed = 20261229`, `"read by AI, not checked by a person"`):**
  - Pairwise disjoint from earlier 120-trial (`20261226`) and 60-trial (`20261227`) audits (`240` unique trials). Blind reader A vs B agreed on `473/480` (`98.5%`) cells; 3rd blind adjudicator settled 7 disagreements.
  - `rules_reader.py` v1.3.0 kept frozen unchanged. Strict error rates (among studies with a limit | all 60 studies): `potassium` `0/7` (`0/60`), `egfr` `1/17` (`1/60`, `0/17` val/pres), `creatinine_clearance` `1/1` (`1/60`, cond-only), `lvef` `4/24` (`5/60`, `"check the quote first"`), `age` `7/40` (`8/60`, `"check the quote first"`), `dbp` `2/6` (`2/60`, `"not reliable, don't use"`), `language` `4/10` (`4/60`, `"not reliable, don't use"`), `sbp` `9/20` (`9/60`, `"not reliable, don't use"`).
  - Marked `sbp`, `dbp`, `language`, and `time_window` (`21/60` studies in prior validation) `"not reliable, don't use"`, and `lvef` and `age` `"check the quote first"`, in `SCHEMA.md` and `run.json.measure_reliability` (with `measure_reliability_notes`).

- **Follow-up Part 3 (`quote_plain`, `unit_in_quote`, `is_alternative_pathway` docs):**
  - Added `like_you/quote_plain.py` stripping only leading list markers and backslash escapes (never modifying frozen `rules_reader.py`), attached `quote_plain` to all `4,622` exported rows in `rules.json`, documented all 3 additive fields in `SCHEMA.md`, and verified exact prefix/body rebuild across all `4,622` rows plus edge cases.

- **Follow-up Part 4a (`PAPERS_PLAN.md`):** Pre-registered sampling frame (`700` main-HF studies), saved seed (`20261230`), PubMed + free PMC full-text rules, 3 mutually exclusive outcome groups, blind dual reading protocol, CI rule, and page-wording threshold before sampling or querying.

- **Follow-up Part 4b (`papers_screening_100.json`, `PAPERS_FINDINGS.md`, `seed = 20261230`, `"read by AI, not checked by a person"`):**
  - 100 main-HF trials split cleanly: `25` `pmc_full_text_read`, `30` `paper_found_no_free_pmc_full_text` (`28` no `PMCID`, `2` publisher-restricted `PMCID`), `45` `no_main_results_paper_found`.
  - Among 25 readable free PMC papers: **`0/25`** (`0.0%`, 95% CI `0.0%` to `13.7%`) directly describe age/sex/race of non-enrolled people; **`0/25`** deducible; **`1/25`** (`NCT04737759`) qualitative unquantified remark only. Screened `10/25`, not-enrolled `12/25`, pre-enrollment reasons `11/25`, external supplement flow `2/25`.
  - Blind A vs B agreed `24/25` to `25/25` (`96%` to `100%`); 3rd blind adjudicator settled 2 items. Full XML texts kept in session scratch only (per-article `pmc_xml_sha256` saved) so no in-text author names or journal articles enter git. Stopped `pmcoa.cgi` on HTTP `429` and used `ncbi_pmc_efetch` only at `1.2s` spacing.
  - Free PMC sample over-represents smaller, US-only, non-industry studies (median `74` enrolled, `68.0%` US-only, `28.0%` industry) vs paywalled/restricted papers (`339.5` enrolled, `30.0%` US-only, `76.7%` industry).

- **Follow-up Part 5 (`like_you/human_check.csv`, `seed = 20261231`):**
  - Built 60-row review sheet (`25` kidney, `15` LVEF, `10` potassium, `10` blood pressure) via `like_you/build_human_check.py`, using `unit_in_quote` as written (or `"with no unit written in the quote"`, never assuming `1.73`) and leaving all 4 human columns strictly blank.

- **Follow-up Part 6 (`picture.html` rebuilt, parity & screenshots verified):**
  - Updated `like_you/build_picture.py` (`uRaw` backslash strip simplified, gap line cites Part 4 `0 of 25` readable free PMC papers, query notes for `age` and `lvef` say `"check the quote first"`, footer shows limit-study error rates first and marks `sbp`, `dbp`, `language`, and `time windows` `"not reliable, don't use"`).
  - Rebuilt `like_you/picture.html` (`1,779,276` bytes, `830` trials); expanded `tests/like_you/test_picture_parity.py` to `26` queries x `830` trials (`21,580` placements, 100% Node/Python parity) plus unit-as-written, incompatible-unit, conditional-CrCl, and limit-first label checks.
  - Inspected real Playwright screenshots at `390px` and `1280px` on `45fb244` (`scrollWidth == innerWidth`, `0` console/page errors, `NCT03334188` displays `egfr < 15 (mL/min)` with zero `1.73` and zero backslashes); layout/CSS unchanged afterward.

- **Follow-up Finish (`d17585a`, `83c236a`, `f11df34`, `e7d4072`, `55d9ca0`, CI green) & Archive Redaction:**
  - Resolved Codex findings `5063487089`, `5063487093`, `5063487099`, `5064242805` (unit-compatibility guard), `5064324246` (partial combined table denominators), and `5064371923` (conditional CrCl fallback).
  - Updated `kidney=23`: **`138` `RULE`, `187` `CAN'T TELL`, `505` `NOT REPORTED`** across `830` posted (`700` main-HF: `131` `RULE`, `163` `CAN'T TELL`, `406` `NOT REPORTED`). `potassium=4.6/4.7` (`830` posted): `0` `TOOK PART`, `1` `RULE`, `822` `NOT REPORTED`, `7` `CAN'T TELL`. `ethnicity=hispanic_latino` (`830` posted): **`175` `TOOK PART`, `67` `FEW`, `571` `NOT REPORTED`, `17` `CAN'T TELL`** (`700` main-HF: `146` `TOOK PART`, `49` `FEW`).
  - Cleaned `like_you/data/raw_studies.jsonl.gz` offline (`6,330,765` bytes, SHA-256 `900a8977944c0a5f93981cdc11cfd4a60c61c8c036773bbca1e1f1e41eb2d440`): removed `locations[].facility` (`25,744`), legacy `responsibleParty` fields (`9` studies), `references[].citation` (`2,648`), and free-text doctor/citation names outside protected fields (`95` field updates). Verified byte-identical rebuild of all 6 exported JSON tables, `SCHEMA.md`, `picture.html`, and `human_check.csv`, and added regression tests in `tests/like_you/test_repo_hygiene.py`.

## Next
- Push the archive-redaction commit to `gemini/like-you-data`, update Draft PR #147 body noting it should be squash merged so earlier branch commits carrying the prior `raw_studies.jsonl.gz` blob do not enter `main`, leave the 4 open review threads untouched for the owner, post `@codex review`, verify CI green, and report the new commit and unredacted categories.

## Open Questions / Needs Owner
- Squash merge PR #147 when ready so earlier branch commits holding the unredacted `raw_studies.jsonl.gz` blob are not merged into `main`.
- Human review of AI-read rules (`like_you/human_check.csv`, 60 blank rows), participant flow notes, and PMC papers remains pending.
- Intentional v1 scope boundary (`5064324251`, left open): `took_part.json` covers demographics (`sex`, `race`, `ethnicity`, `age`) only, per Part 3/5 (`"allowed, number not reported"` for kidney and LVEF). Across `830` posted studies, `23` post categorical LVEF rows and `5` post categorical eGFR/CrCl rows (mostly wide dichotomies). Decide whether a future v2 should extract categorical clinical brackets.
- Frozen `rules_reader.py` v1.3.0 limitations left unpatched so `rule_audit_60_shipped.json` stays valid for the shipped bytes: `sbp` (`9/20` among true-limit studies, including `NCT04435626` missing `>= 180` and `NCT01953874`/`NCT03505788` polarity bugs), `language` (`4/10`), Codex P2 `5064242810` (`_PRIOR_HISTORY_RE` over-matching measurement-recency clauses in `NCT01420393` `lvef > 45%` and `NCT05492500` `lvef < 50%`), Codex P2 `5064324252` (cross-characteristic OR branches in `NCT00004562` and `NCT00126425`), and Codex P2 `5064371919` (historical fallback LVEF thresholds in `NCT01800968` and `NCT03037931`). Decide whether to unfreeze `rules_reader.py` in a future PR with a fresh 60-study blind audit.
