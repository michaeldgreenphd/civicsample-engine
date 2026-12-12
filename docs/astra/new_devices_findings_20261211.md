# Demographic reporting in 186 FDA device submissions

**All four reporting gaps survived the blinded comparison** when partial disclosures counted. Across all 186, **only sex** retained a clear gap when one coder rated both groups and we required full reporting.

## 1. Agreement on the 150 historical submissions

The two readings matched on 573 of 600 field decisions. Of the [27 disagreements across 12 submissions](agreement/disagreements.csv), 20 concerned whether a field could be assessed, five changed between full and partial, and two changed from partial to N. Those two ethnicity claims described the population as representative (K240697) or diverse (K221738) without naming groups.

| Field | All states matched | Both assessed, exact matches | Cohen’s κ (95% interval) |
|---|---:|---:|---:|
| Sex or gender | 143/150 | 129/132 | 0.950 (0.888–1.000) |
| Race | 145/150 | 131/131 | 1.000 (1.000–1.000) |
| Ethnicity | 142/150 | 128/130 | 0.910 (0.747–1.000) |
| Age | 143/150 | 129/131 | 0.970 (0.924–1.000) |

Unweighted κ uses Y, partial and N with 20,000 paired bootstrap draws. Every resample preserved the observed perfect race agreement. [Additional estimates](agreement/agreement.csv) include unassessed as a fourth state and collapse Y and partial.

| Field | Original new | Existing stored | Existing recoded | New recoded | One coder, new minus existing in points (95% interval) |
|---|---:|---:|---:|---:|---:|
| Sex or gender | 53/125 · 42.4% | 38/132 · 28.8% | 38/136 · 27.9% | 55/129 · 42.6% | +14.7 (3.2–25.7) |
| Race | 29/125 · 23.2% | 15/132 · 11.4% | 14/135 · 10.4% | 28/125 · 22.4% | +12.0 (3.0–21.1) |
| Ethnicity | 27/125 · 21.6% | 13/132 · 9.8% | 11/134 · 8.2% | 27/126 · 21.4% | +13.2 (4.6–21.9) |
| Age | 61/126 · 48.4% | 47/132 · 35.6% | 46/135 · 34.1% | 64/129 · 49.6% | +15.5 (3.6–26.9) |

Five blinded assistant readers prepared evidence. One separate blinded assistant applied the [same rules](fda_ai_update.md#evidence-rules) to both cohorts. We [locked those decisions](agreement/README.md) before comparing labels. We counted Y and partial as reporting. A gap survives if its exploratory 95% Newcombe interval excludes zero.

Holding the original new group fixed, replacing the historical labels changed the gaps from +13.6 to +14.5 points for sex, +11.8 to +12.8 for race, +11.8 to +13.4 for ethnicity and +12.8 to +14.3 for age. [All three comparisons](agreement/comparisons.csv) cleared zero on all four fields.

## 2. What happens when unassessed fields count as missing disclosures?

[Individual reasons and affected fields](agreement/unassessed.csv) cover the original 43 submissions and six additional cases. Most “other” cases lack a printed page or have conflicting identifiers.

| Group | No summary document | Unreadable | Out of scope | Other | Total |
|---|---:|---:|---:|---:|---:|
| Original new 150 | 5 | 6 | 2 | 12 | 25 |
| Historical 150 | 2 | 7 | 0 | 9 | 18 |
| Remaining 36 | 3 | 1 | 2 | 0 | 6 |
| All new 186 | 8 | 7 | 4 | 12 | 31 |

| Field | Original new, assessed | Blanks as N | Historical, assessed | Blanks as N |
|---|---:|---:|---:|---:|
| Sex or gender | 53/125 · 42.4% | 53/150 · 35.3% | 38/132 · 28.8% | 38/150 · 25.3% |
| Race | 29/125 · 23.2% | 29/150 · 19.3% | 15/132 · 11.4% | 15/150 · 10.0% |
| Ethnicity | 27/125 · 21.6% | 27/150 · 18.0% | 13/132 · 9.8% | 13/150 · 8.7% |
| Age | 61/126 · 48.4% | 61/150 · 40.7% | 47/132 · 35.6% | 47/150 · 31.3% |

The [sensitivity check](agreement/sensitivity.csv) uses the original labels and changes only the denominator. K253649 retains its age evidence while the other three fields remain unresolved.

## 3. The remaining 36 and all 186

Thirty of the final 36 were assessable. Three PMA supplements lacked transcripts, one table was missing and two studies pooled training and validation. In the [expanded cohort](../../data/new_devices_astra_20261211_all186.csv), **23/155** disclosed something about every field. Only **6/155** reported all four fully, and **79/155** disclosed none.

| Field | Final 36, assessed | All new, assessed (95% Wilson) | All new, blanks as N | One coder, all new vs historical in points (95% interval) |
|---|---:|---:|---:|---:|
| Sex or gender | 15/30 · 50.0% | 68/155 · 43.9% (36.3–51.7) | 68/186 · 36.6% | +16.1 (5.1–26.4) |
| Race | 6/30 · 20.0% | 35/155 · 22.6% (16.7–29.8) | 35/186 · 18.8% | +11.6 (3.0–19.8) |
| Ethnicity | 4/30 · 13.3% | 31/155 · 20.0% (14.5–27.0) | 31/186 · 16.7% | +11.7 (3.6–19.5) |
| Age | 16/30 · 53.3% | 77/156 · 49.4% (41.6–57.1) | 77/186 · 41.4% | +16.2 (4.9–26.9) |

The first three columns append the 36 to the unchanged original reviews. The last uses [blinded ratings](agreement/blind_reviews.csv) throughout. Under the stricter Y-only rule, the sex gap was +9.1 points (0.7–17.2), with 32/159 versus 15/136.

The [panel](agreement/figures/panel.png) and [decision-year](agreement/figures/year.png) plots show why the comparison group matters. Race reporting was 35/155 (22.6%) versus 6/26 (23.1%) in the **2025** historical sample. The pooled gap does not establish a year-over-year improvement. [Counts and intervals](agreement/figures/rates.csv) use the full inventory for historical totals and the random sample for rates.

All 41 positive fields in the final 36 passed the quote and page-label check. Reopening four randomly selected submissions confirmed all eight positive citations. [Recheck logs](agreement/recheck.csv) show no rating or quote corrections.

## 4. FDA list currency

The cloud proxy blocked both FDA hosts. This analysis uses a checksum-verified copy of the **September 4** list and archived plain text. December currency, transcript completeness and the original PDF pages remain unverified. The [source notes and recheck](../../data/new_devices_astra_20261211_notes.md) identify unresolved submissions. Do not publish these as verified FDA results.

## 5. Scope, denominators and unknown counts

[Draft PR #137](https://github.com/michaeldgreenphd/civicsample-engine/pull/137) adds a proposed schema, migration note and three fictional rows. K254131 reported ethnicity but marked it unknown for **849 of 850** full-field mammography images. A field can be fully tabulated yet tell readers almost nothing about representation.

## HANDOFF.md

- **Headline measure** — Decide whether to lead with full or any reporting. I recommend replacing the frequency tiles with both rates by decision year, labelled with counts on a common 0–100% scale and filterable by panel.
- **Evidence threshold** — Decide whether to accept section-only citations. I recommend keeping these pending, retrying orders and checking contradictory IDs such as K254016 against FDA originals.
- **Schema rollout** — Decide whether to adopt #137 prospectively and link reused cohorts, starting with K260673’s reuse of K253366. Keep prior rows intact.
