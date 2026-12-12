# What the new FDA device summaries say about validation populations

**December 11, 2026 · Provisional archive review**

Age and sex appeared more often than race and ethnicity. Of the 125 new submissions assessable on all four fields, **19 reported something about all four and only six provided a full breakdown or summary for each**. Sixty-five gave no qualifying information on any field. A summary can describe a bench test without including a patient study.

The cloud proxy blocked both FDA hosts. This analysis uses a checksum-verified copy of the **September 4** list and archived plain text. December currency, transcript completeness and the original PDF pages remain unverified. The [source notes and recheck](../../data/new_devices_astra_20261211_notes.md) identify unresolved submissions. Do not publish these as verified FDA results.

## How often did a submission report the field?

“Any” counts Y and partial. Each denominator includes only submissions assessed for that field. The ranges are two-sided 95% Wilson intervals. The last columns show the sensitivity to counting only Y.

| Field | New, any | Existing sample, any | New, Y only | Existing sample, Y only |
|---|---|---|---|---|
| Sex or gender | 53/125 · 42.4% (34.1–51.2) | 38/132 · 28.8% (21.8–37.0) | 32/125 · 25.6% | 16/132 · 12.1% |
| Race | 29/125 · 23.2% (16.7–31.3) | 15/132 · 11.4% (7.0–17.9) | 13/125 · 10.4% | 3/132 · 2.3% |
| Ethnicity | 27/125 · 21.6% (15.3–29.6) | 13/132 · 9.8% (5.8–16.1) | 13/125 · 10.4% | 3/132 · 2.3% |
| Age | 61/126 · 48.4% (39.9–57.1) | 47/132 · 35.6% (28.0–44.1) | 34/126 · 27.0% | 29/132 · 22.0% |

The [new cohort](../../data/new_devices_astra_20261211.csv) comprises the newest 150 of 186 missing IDs, with decisions from February 6 through June 29, 2026. The existing set had no comparable census of demographic reporting. Its [prior build](../device_links/runs/2026-11-14/README.md) carried forward extractions from eight granting letters. We drew [150 of 1,430 existing IDs](existing_sample_20261211.csv) at random and applied the same criteria. Eighteen sampled IDs were unresolved. Rates estimate reporting among assessable submissions, with one vote per regulatory ID.

These intervals describe binomial uncertainty only. They cannot correct for the date cutoff, missing text, shared patient cohorts or different panel mixes. If all 25 unresolved new race fields were negative versus all positive, the rate over 150 would range from 29/150 (19.3%) to 54/150 (36.0%). Do not interpret a disclosure rate as patient representation.

## What stands out

1. **The choice of comparison year matters.** Race appears about twice as often in new submissions as in the pooled historical sample (23.2% versus 11.4%). Against 2025 alone, the estimates are nearly identical (29/125 versus 6/26, or 23.2% versus 23.1%). The data do not establish an improvement over last year.
2. **Partial reporting drives much of the difference between mentioning a field and describing a population.** Of 29 new race disclosures, 16 were partial. Of 27 ethnicity disclosures, 14 were partial. A combined table can count toward both.
3. **The cardiovascular result is fragile.** Six of ten cardiovascular submissions reported race, compared with 16/93 in radiology. Five of those six cardiovascular disclosures were partial. Counting only Y leaves 1/10 versus 10/93.
4. **Even a complete table can tell readers very little.** In [K254131, summary p. 4, Table 1](https://github.com/YamKabakov/lotter-claude-classifier/blob/4c7673ae20d3f26fc19929fbeca9152076937446/fda_classifier/cache/text_cache/K254131.txt), ethnicity was “Unknown” for 849/850 full-field digital mammography images and 859/925 tomosynthesis images. These are image counts.

## Panel and decision year

Read the direct labels as percent and reporting/assessed. “Total” covers the entire existing inventory or the selected 150 new submissions in that stratum. Thin green lines show 95% intervals. The bottom sections give counts for groups with no assessed fields. Single-submission estimates are particularly imprecise.

![Reporting by FDA lead panel with 95% Wilson intervals](figures/panel.png)

![Reporting by decision year with 95% Wilson intervals](figures/year.png)

[Counts, missing fields and intervals for both definitions](figures/rates.csv) · [Method, inventory and rerun instructions](fda_ai_update.md)

## What Civic Sample should change

**Verify the document before counting it.** The archived DEN250028 and DEN250007 files contain orders. Keep those records pending and retry the FDA decision-summary route. Never infer absence from a letter or an unreadable page. In K254016, the first summary page and the identifier K254061 on page 4 disagree. Check the FDA record and PDF before assigning evidence. A transcription error is possible. Keep both strings and the reason for the hold.

**Track the population behind each number.** K260673 says on page 6 that it uses the predicate’s clinical data. Link that cohort back to K253366 and avoid counting its patients twice. Add a child table keyed by submission, document digest, cohort and demographic field. Store scope (whole cohort, subgroup, pooled or unclear), denominator, unit, number unknown, source label and evidence location. That would separate the partial coverage in K254161 (382 of 401 patients) from the near-total missingness in K254131.

**Replace the AI Devices “Demographic Reporting Frequency” tiles** with four aligned plots, one per field. Use decision year on the horizontal axis and percent of assessed submissions on a shared 0–100% vertical axis. Label full and any reporting directly with counts, show the unassessed count underneath and offer a lead-panel filter. Open a point to its source quotations and unknown shares. Show gaps where evidence is missing.
