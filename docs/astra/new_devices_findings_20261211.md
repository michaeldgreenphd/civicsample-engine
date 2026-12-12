# Demographic reporting in 281 FDA AI device submissions

**All four gaps hold among assessed submissions, and they now hold when every blank counts as no disclosure.** The latest 95 decisions account for 33.8% of the cohort. Their [original FDA PDFs](pdf_review/README.md) were read on December 12, and 88 of the 95 have all four fields assessed.

## 1. December 11 list

The [FDA CSV downloaded December 11, 2026](../../data/fda_source/README.md) matched the supplied SHA-256. It contains 1,709 distinct submission numbers with final decisions from September 29, 1995 through September 30, 2026.

## 2. Changes since September 4

**281 IDs are missing from the March inventory**, up from 186. The December file retained all 1,614 September IDs, including all 186 under review. [All 95 additions](december/list_changes.json) are new to the review. None dropped off. Two March IDs, DEN200030 and K243042, remain absent from both later lists.

## 3. The 95 additions

The [frozen list](../../data/new_devices_astra_20261211_increment.csv) contains 94 510(k) submissions and one PMA. There were 37 decisions in July, 24 in August and 34 in September. Radiology accounts for 65 of 95.

FDA’s document host answered on December 12, 2026. The [PDF review](pdf_review/README.md) read all 95 from the original PDFs under the same evidence rules. Every decision falls between July 1 and September 30, after the September list’s newest decision on June 29, so none is an older device added late. **88 of 95 have all four fields assessed.** K260980 has no summary, K260192 and K260567 are scanned summaries without a text layer, and K260382’s summary prints another number. Three more have one or two blank fields.

## 4. Reporting rates and gaps

Of the [281 submissions](../../data/new_devices_astra_20261212_all281.csv), 243 have all four fields assessed, four have some and 34 have none. The 95 additions contribute 88 fully assessed submissions.

| Field | New, reported/assessed (95% interval) | Historical sample, reported/assessed (95% interval) | New, blanks counted as N |
|---|---:|---:|---:|
| Sex or gender | 105/243 · 43.2% (37.1–49.5) | 38/132 · 28.8% (21.8–37.0) | 105/281 · 37.4% |
| Race | 49/246 · 19.9% (15.4–25.4) | 15/132 · 11.4% (7.0–17.9) | 49/281 · 17.4% |
| Ethnicity | 46/246 · 18.7% (14.3–24.0) | 13/132 · 9.8% (5.8–16.1) | 46/281 · 16.4% |
| Age | 123/245 · 50.2% (44.0–56.4) | 47/132 · 35.6% (28.0–44.1) | 123/281 · 43.8% |

The [stored review rates](pdf_review/rates.csv) count Y and partial as reported. Wilson intervals describe assessed submissions only. The [panel](pdf_review/panel.png) and [decision-year](pdf_review/year.png) figures show inventory totals alongside reporting counts and assessed denominators.

**With the blinded second reading for the 186 and the historical sample**, and one reading for the 95, the assessed gaps range from +9.1 to +16.7 percentage points. Counting all blanks as N in both groups no longer brings any interval across zero. In December it brought all four across. This sensitivity check shows how much the answer depends on unavailable evidence. It does not classify the missing documents.

| Field | Assessed gap, points (95% interval) | All blanks as N, points (95% interval) |
|---|---:|---:|
| Sex or gender | +15.4 (5.3–24.6) | +12.7 (3.4–21.3) |
| Race | +9.1 (1.4–15.9) | +7.7 (0.8–13.8) |
| Ethnicity | +10.4 (3.1–16.8) | +9.0 (2.5–14.8) |
| Age | +16.7 (6.4–26.4) | +14.2 (4.5–23.2) |

[Differences](pdf_review/comparisons.csv) use the locked second reading, new minus historical, with Newcombe 95% intervals. Counting blanks as N uses 281 and 150 submissions. Requiring full reporting (Y only) leaves the assessed sex gap above zero throughout its interval, +9.2 points (1.4–16.1). Race, +5.1 (0.21–9.3), and ethnicity, +5.0 (0.15–9.3), stay barely above zero. Age, +3.5 (−5.6–11.9), includes zero. The [December estimates](december/comparisons.csv) remain for comparison.

![How unassessed fields affect the four reporting gaps](pdf_review/gaps.png)

## 5. Source status

The December 11 download replaces the September list for membership. **The 20 original-page checks are complete.** [Nineteen archived quotes](pdf_review/original_pdf_check.csv) match the original PDFs, and one quote differs: DEN250014 race sits on printed page 9, not 8. The same pages suggest DEN250014 age could become Y, which awaits a separate recalculation. All 211 stored positive or partial quotations matched archived text. A separate [random recheck](december/recheck.csv) confirmed 28 citations without rating or quote corrections.

<details>
<summary>Earlier cohorts, agreement and schema proposal</summary>

### Why 27 disagreements appear as seven

**Seven ratings differed where both readings assigned a label.** Five differed
between Y and partial. Two ethnicity ratings changed from partial to N because
K240697 and K221738 described representativeness or diversity without naming groups.
The [full table](agreement/disagreements.csv) also counts 20 fields assessed by
only one reading, bringing the total to **27 across 12 submissions**.

| Field | Both rated, matches | Ratings differ | One rating missing | All differences | Cohen’s κ (95% interval) |
|---|---:|---:|---:|---:|---:|
| Sex or gender | 129/132 | 3 | 4 | 7 | 0.950 (0.888–1.000) |
| Race | 131/131 | 0 | 5 | 5 | 1.000 (1.000–1.000) |
| Ethnicity | 128/130 | 2 | 6 | 8 | 0.910 (0.747–1.000) |
| Age | 129/131 | 2 | 5 | 7 | 0.970 (0.924–1.000) |
| **Total** | **517/524** | **7** | **20** | **27** | — |

[Three-category κ](agreement/agreement.csv) uses only paired Y, partial or N ratings and 20,000 paired bootstrap draws per field. The full comparison includes 56 pairs left blank by both readings and the 20 one-sided ratings, giving 573/600 matches overall.

### Reporting in the original 150 and the historical sample

| Field | Original new | Existing stored | Existing recoded | New recoded | One coder, new minus existing in points (95% interval) |
|---|---:|---:|---:|---:|---:|
| Sex or gender | 53/125 · 42.4% | 38/132 · 28.8% | 38/136 · 27.9% | 55/129 · 42.6% | +14.7 (3.2–25.7) |
| Race | 29/125 · 23.2% | 15/132 · 11.4% | 14/135 · 10.4% | 28/125 · 22.4% | +12.0 (3.0–21.1) |
| Ethnicity | 27/125 · 21.6% | 13/132 · 9.8% | 11/134 · 8.2% | 27/126 · 21.4% | +13.2 (4.6–21.9) |
| Age | 61/126 · 48.4% | 47/132 · 35.6% | 46/135 · 34.1% | 64/129 · 49.6% | +15.5 (3.6–26.9) |

Five blinded assistant readers prepared evidence. One separate blinded assistant applied the [same rules](fda_ai_update.md#evidence-rules) to both cohorts. We [locked those decisions](agreement/README.md) before comparing labels. We counted Y and partial as reporting. A gap survives if its exploratory 95% Newcombe interval excludes zero.

Holding the original new group fixed, replacing the historical labels changed the gaps from +13.6 to +14.5 points for sex, +11.8 to +12.8 for race, +11.8 to +13.4 for ethnicity and +12.8 to +14.3 for age. [All three comparisons](agreement/comparisons.csv) cleared zero on all four fields.

### What happens when unassessed fields count as missing disclosures?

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

### The remaining 36 and all 186

Thirty of the final 36 were assessable. Three PMA supplements lacked transcripts, one table was missing and two studies pooled training and validation. In the [expanded cohort](../../data/new_devices_astra_20261211_all186.csv), **23/155** disclosed something about every field. Only **6/155** reported all four fully, and **79/155** disclosed none.

| Field | Final 36, assessed | All new, assessed (95% Wilson) | All new, blanks as N | One coder, all new vs historical in points (95% interval) |
|---|---:|---:|---:|---:|
| Sex or gender | 15/30 · 50.0% | 68/155 · 43.9% (36.3–51.7) | 68/186 · 36.6% | +16.1 (5.1–26.4) |
| Race | 6/30 · 20.0% | 35/155 · 22.6% (16.7–29.8) | 35/186 · 18.8% | +11.6 (3.0–19.8) |
| Ethnicity | 4/30 · 13.3% | 31/155 · 20.0% (14.5–27.0) | 31/186 · 16.7% | +11.7 (3.6–19.5) |
| Age | 16/30 · 53.3% | 77/156 · 49.4% (41.6–57.1) | 77/186 · 41.4% | +16.2 (4.9–26.9) |

The first three columns append the 36 to the unchanged original reviews. The last uses [blinded ratings](agreement/blind_reviews.csv) throughout. Under the stricter Y-only rule, the sex gap was +9.1 points (0.7–17.2), with 32/159 versus 15/136.

The [panel](agreement/figures/panel.png) and [decision-year](agreement/figures/year.png) plots show why the comparison group matters. Race reporting was 35/155 (22.6%) versus 6/26 (23.1%) in the **2025** historical sample. The pooled gap does not establish a year-over-year improvement. [Counts and intervals](agreement/figures/rates.csv) use the full inventory for historical totals and the random sample for rates.

All 41 positive fields in the final 36 matched the archived text and had a page label. Reopening four randomly selected transcripts confirmed all eight positive citations.

### Scope, denominators and unknown counts

[Draft PR #137](https://github.com/michaeldgreenphd/civicsample-engine/pull/137) adds a proposed schema, migration note and three fictional rows. K254131 reported ethnicity but marked it unknown for **849 of 850** full-field mammography images. A field can be fully tabulated yet tell readers almost nothing about representation.

</details>

## HANDOFF.md

The [verification handoff](HANDOFF.md) records the outstanding source checks and the correction procedure.

- **Headline measure** — Decide whether to lead with full or any reporting. I recommend replacing the frequency tiles with both rates by decision year, labelled with counts on a common 0–100% scale and filterable by panel.
- **Evidence threshold** — Decide whether to accept section-only citations. I recommend keeping these pending, retrying orders and checking contradictory IDs such as K254016 against FDA originals.
- **Schema rollout** — Decide whether to adopt #137 prospectively and link reused cohorts, starting with K260673’s reuse of K253366. Keep prior rows intact.
