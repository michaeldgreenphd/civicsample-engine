# Findings: 100 Main Heart Failure Papers Outside the Registry

Read by AI, not checked by a person. Pre-registered before sampling in [PAPERS_PLAN.md](PAPERS_PLAN.md) (`seed = 20261230`). Structured results: [data/papers_screening_100.json](data/papers_screening_100.json).

## Bottom Line

None of the **25 readable free PubMed Central (PMC) main-results papers** directly reports the age, sex, or race of people turned away before enrollment (`0 of 25`, `0.0%`, exact 95% Clopper-Pearson CI `0.0%` to `13.7%`), and none allows deducing excluded demographics from screened-versus-enrolled counts (`0 of 25`). One paper (`NCT04737759`, `PMC11714155`) makes an unquantified qualitative remark in Limitations about `"several women of color who were eager to participate in the study, but whose partner was not interested"` without giving any count, share, age, or specific race breakdown (`1 of 25`, `4.0%`, 95% CI `0.1%` to `20.4%`). Because `0.0%` (and even `4.0%`) is below the pre-specified `20%` threshold in `PAPERS_PLAN.md`, the registry gap finding stands, and `picture.html` will report the PMC check beside it.

## Three Mutually Exclusive Outcome Groups (Sum = 100 Studies)

Missing or paywalled papers are never counted as `"not described"`:

| Outcome group | Trials (out of 100) | Detail |
| --- | ---: | --- |
| `pmc_full_text_read` | **25** | Free full-text XML retrieved via NCBI PMC `efetch` and read independently by two blind AI readers. |
| `paper_found_no_free_pmc_full_text` | **30** | Primary main-results paper identified in PubMed, but no free full-text XML in PMC (`28` without a `PMCID`, plus `2` with a `PMCID` whose publisher restricts full-text XML in NCBI `efetch`: `NCT04023227` / `PMC12676478` and `NCT02887183` / `PMC6724151`). |
| `no_main_results_paper_found` | **45** | No primary peer-reviewed main-results paper found via saved registry references or PubMed `[si]` / exact `NCT` phrase search (`38` with no candidate PMID; `7` whose candidates were only design/protocol papers, reviews, unrelated earlier studies, or qualitative substudies). |

## What the 25 Readable Free PMC Papers Reported

| Field | Trials (`n = 25`) | Share | Exact 95% CI | Blind Reader A vs B agreement |
| --- | ---: | ---: | --- | --- |
| Direct quantified/table age, sex, or race of people not enrolled | **0 / 25** | `0.0%` | `0.0%` to `13.7%` | `24/25` (`96.0%`) |
| Deducible from screened vs enrolled demographics | **0 / 25** | `0.0%` | `0.0%` to `13.7%` | `25/25` (`100.0%`) |
| Unquantified qualitative remark only (`NCT04737759`) | **1 / 25** | `4.0%` | `0.1%` to `20.4%` | Adjudicated separately |
| Reports `people_screened` | **10 / 25** | `40.0%` | `21.1%` to `61.3%` | `25/25` (`100.0%`) |
| Reports or allows deriving `people_not_enrolled` | **12 / 25** | `48.0%` | `27.8%` to `68.7%` | `25/25` (`100.0%`) |
| Reports pre-enrollment exclusion reasons | **11 / 25** | `44.0%` | `24.4%` to `65.1%` | `24/25` (`96.0%`) |
| Mentions external supplement for participant flow | **2 / 25** | `8.0%` | `1.0%` to `26.0%` | `25/25` (`100.0%`) |

Pre-enrollment reason categories across the 11 papers that reported any (trials can report more than one category): `chose_not_to_join` (`7`), `not_stated` (`7`), `other` (`6`), `another_illness` (`5`), `couldnt_get_there_or_cost` (`1`).

Two disagreements were settled by a third blind AI adjudicator:
- `NCT03302910` (`PMC10782263`): accepted `another_illness` for the unquantified statement about avoiding and screening out patients with COVID-19.
- `NCT04737759` (`PMC11714155`): coded `describes_not_enrolled_age_sex_or_race: false` (no counts, percentages, age, or specific race breakdown) and `qualitative_unquantified_mention: true`.

## How Readable Free PMC Studies Differ From the Rest

Free PMC full text is not a random slice of heart failure trials: it over-represents smaller, US-only, non-industry-funded studies. Large multinational industry-sponsored trials in this sample (such as `FINEARTS-HF`, `VICTORIA`, `AFFIRM-AHF`, `COSMIC-HF`, `ENDURANCE`, and `PARACHUTE-HF`) fell into `paper_found_no_free_pmc_full_text`.

| Group | Trials | Total people enrolled | Median enrolled (IQR) | US-only | Interventional | Industry sponsor | Median completion / results year |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- |
| All main-HF posted cohort | 700 | 373,780 | 74 (28 to 308) | 390/700 (`55.7%`) | 641/700 (`91.6%`) | 326/700 (`46.6%`) | 2017 / 2020 |
| `pmc_full_text_read` | 25 | 28,126 | 74 (31 to 143) | 17/25 (`68.0%`) | 23/25 (`92.0%`) | 7/25 (`28.0%`) | 2018 / 2021 |
| `paper_found_no_free_pmc_full_text` | 30 | 34,440 | 339.5 (100 to 922) | 9/30 (`30.0%`) | 25/30 (`83.3%`) | 23/30 (`76.7%`) | 2018.5 / 2020.5 |
| `no_main_results_paper_found` | 45 | 12,128 | 45 (26 to 163) | 24/45 (`53.3%`) | 40/45 (`88.9%`) | 20/45 (`44.4%`) | 2019 / 2021 |

## Caveats, Privacy Safeguard, and Endpoint Log

- **Unreadable CONSORT images and external supplements:** Many PMC XML records omit embedded flow-diagram images (`Figure 1`/`2`/`3`/`4`), and two papers (`NCT01589601`, `NCT04737759`) point to separate supplementary flow files not bundled inside PMC main XML. Those images or PDFs could hold counts not visible in XML prose/tables.
- **Paywalled journals omitted:** Thirty identified primary papers (median `339.5` people enrolled, `76.7%` industry-sponsored) could not be read via free PMC XML. This check cannot describe what those 30 articles or their supplements contain.
- **Public-repo privacy safeguard:** Full scrubbed PMC article texts were staged in session scratch only and are **not** committed to git, preventing in-text author/investigator names and full copyrighted journal articles from entering this public repository. Each read article's `pmc_xml_sha256`, `body_chars`, and `pmc_url` are recorded in `like_you/data/papers_screening_100.json`.
- **Rate-limit handling:** During an earlier fallback attempt, the separate NCBI BioNLP CGI (`pmcoa.cgi`) returned HTTP `429` on `PMC6724151`, and Europe PMC (`www.ebi.ac.uk`) dropped TLS connections. All fallback calls were stopped immediately and removed; the final run queried only `eutils.ncbi.nlm.nih.gov` (`efetch.fcgi?db=pmc`) at `1.2` seconds per request with zero refusals.
- **Data policies:** PubMed metadata and PMC XML accessed under NCBI public policies: https://pubmed.ncbi.nlm.nih.gov/disclaimer/ and https://www.ncbi.nlm.nih.gov/home/about/policies/.
- **Not checked by a person:** All paper selections and readings were performed by AI in this session and have not been reviewed by a human.
