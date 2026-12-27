# Plan: Checking 100 Main Heart Failure Papers Outside the Registry

Written and committed before drawing the 100-study sample or running any PubMed or PubMed Central query.

## Question

In ClinicalTrials.gov participant-flow notes, 0 of 830 posted-results heart failure trials directly describe the age, sex, or race of people turned away before enrollment (one trial, `NCT01375673`, allows deducing that 15 screened women were not enrolled). Registry silence does not prove papers lack that information. This check tests whether peer-reviewed main results papers available as free full text in PubMed Central (PMC) describe who was screened out or not enrolled.

## Sampling Frame and Saved Seed

- Frame: all `700` posted-results heart failure trials in `like_you/export/v1/trials.json` with `in_posted_results_cohort == true` and `heart_failure_is_main_condition == "yes"`, sorted ascending by `nct_id`.
- Sample: `100` trials drawn without replacement using Python's `random.Random(20261230).sample(sorted_main_700, 100)`.
- Holdout check: confirm `0` overlap with the 23 `in_audit: true` holdout trials documented in `like_you/export/v1/run.json`.

## Data Sources and Polite Access Rules

- Public, no-cost endpoints only (no paid APIs, no paywall bypassing):
  1. Saved `protocolSection.referencesModule.references` PMIDs in `like_you/data/raw_studies.jsonl.gz` (prioritizing `type == "RESULT"`, then inspecting `type == "DERIVED"` and `BACKGROUND` titles/abstracts).
  2. PubMed E-utilities (`esearch`, `efetch` XML, `elink` PubMed-to-PMC): search `<NCT>[si]` first, then exact `"<NCT>"` if needed.
  3. Free full text in **PubMed Central (PMC) only**: PMC `efetch` XML (`db=pmc`) or Europe PMC `fullTextXML` strictly for verified open-access/free `PMCID` articles.
- Rate limit: at most `2` requests per second. Stop immediately on HTTP `429` or `403` refusal.
- Privacy and repo hygiene: strip all author lists, collaborator lists, affiliations, investigator names, and email addresses in memory before saving `like_you/data/papers_sample_100_corpus.jsonl.gz`.
- Policies cited in outputs: https://pubmed.ncbi.nlm.nih.gov/disclaimer/ and https://www.ncbi.nlm.nih.gov/home/about/policies/.

## Main Results Paper Definition

A trial's **main results paper** is a peer-reviewed primary report presenting that specific `nct_id`'s enrolled study results (participant count, primary/main outcome, or primary completed analysis). Exclude:
- Protocol, design, or rationale papers with no enrolled trial results.
- Editorials, commentaries, reviews, meta-analyses, or guidelines.
- Secondary papers that only cite the `nct_id` as background or pool it with other trials without reporting the trial's own primary cohort.
When a trial has more than one qualifying main-results paper, pick the primary results paper that reports participant enrollment flow (or the earliest main-results publication if tied).

## Three Mutually Exclusive Outcome Groups (Sum = 100)

Never count a missing paper or paywalled article as `"not described"`:

1. `no_main_results_paper_found`: no peer-reviewed main results paper found in saved registry references or PubMed queries for that `nct_id`.
2. `paper_found_no_free_pmc_full_text`: a main results paper (`PMID`) was found, but free full text is not available in PubMed Central (no `PMCID`, or PMC/Europe PMC does not serve full text XML).
3. `pmc_full_text_read`: free full text XML was retrieved from PMC and read directly.

## Extraction Fields (For Every `pmc_full_text_read` Paper)

- `people_screened`: integer stated for screened/assessed pool, or `null`.
- `people_not_enrolled`: integer explicitly stated as excluded/screen-failed/not enrolled (or note `screened - enrolled` separately when only screened and enrolled are given), or `null`.
- `reasons_not_enrolled`: list of `{category, quote}` mapped to the fixed 7 categories from Part 4: `a_test_result`, `another_illness`, `a_medicine`, `chose_not_to_join`, `couldnt_get_there_or_cost`, `other`, `not_stated`.
- `describes_not_enrolled_age_sex_or_race`: boolean (`true` only if the paper directly reports age, sex, or race/ethnicity of people screened out or not enrolled, in prose, table, or figure caption).
- `deducible_from_screened_vs_enrolled`: boolean (`true` if the paper reports demographics of the screened pool alongside enrolled demographics such that excluded group counts can be computed by subtraction; reported separately from direct descriptions).
- `described_fields`: subset of `["age", "sex", "race", "ethnicity"]`.
- `evidence_quote`: short verbatim excerpt supporting the finding (or short statement of sections checked when absent).
- `paper_location`: section, table, or figure label (for example `Results`, `Table 1`, `Figure 1 caption`).
- `mentions_external_supplement_flow`: boolean flagging whether the paper directs readers to a separate supplementary file not included in the PMC main full text.

## Blind Dual Reading Protocol

- Two fresh AI reader subagents (`Papers Blind Reader A` and `Papers Blind Reader B`) read every saved `pmc_full_text_read` paper independently, without seeing each other's output.
- A third fresh AI subagent (`Papers Blind Adjudicator`) settles all disagreements.
- Label all readings `"read by AI, not checked by a person"`.

## Statistics, Comparison, and Page-Wording Rule

- Primary estimate: `k / n` where `k` is papers with `describes_not_enrolled_age_sex_or_race == true` and `n` is the number of `pmc_full_text_read` papers ONLY (never divided by `100`), with exact Clopper-Pearson 95% confidence interval.
- Report `deducible_from_screened_vs_enrolled` separately alongside `k / n`.
- Selection-bias check: compare `pmc_full_text_read`, `paper_found_no_free_pmc_full_text`, `no_main_results_paper_found`, and all `700` main-HF trials on enrollment (median and sum of people), `study_type`, `lead_sponsor_class`, `us_only`, and completion/results-posting year.
- Pre-specified `picture.html` wording rule:
  - If `k / n >= 0.20` (20% or more of readable PMC papers directly describe people not enrolled), update the fixed gap line under the dots to state plainly that published papers often do describe who was turned away, giving both the registry count (`0 of 830`) and the PMC paper count (`k of n` readable papers, noting the rest had no paper found or no free full text).
  - If `k / n < 0.20`, keep the registry gap line prominent and add the exact PMC check result (`k of n` readable free PMC papers, plus counts without a paper or without free PMC full text) beside it.

## Limitations Fixed in Advance

- Non-PMC paywalled journals, conference abstracts, and separate supplementary PDFs/DOCX files are outside this free-PMC-only check and may hold additional screening details.
- Automated `NCT` matching in PubMed can miss papers that omitted the trial number from PubMed metadata and abstract text; saved registry references mitigate but do not eliminate that miss rate.
- Readings are AI-generated and not checked by a person.
