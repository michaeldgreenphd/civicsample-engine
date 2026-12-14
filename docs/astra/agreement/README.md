# Reproducing the December comparison

The [original 150 new submissions](../../../data/new_devices_astra_20261211.csv),
[historical draw](../existing_sample_20261211.csv) and [remaining queue](../../../data/new_devices_astra_20261211_remaining.csv)
are fixed at commit `7893a876692b70160ef474c72683e53f2b3caf4b`. The historical
labels are the earlier archive review. The March inventory itself has no
demographic labels. Read the [coding rules](../fda_ai_update.md#evidence-rules)
before interpreting the [findings](../new_devices_findings_20261211.md).

## How the second reading was blinded

The coordinating assistant had seen earlier results and did not assign the
blinded ratings. Fresh assistant sessions were given only submission IDs,
device and company titles, the same rules, the archived transcripts and
keyword locations. They received no cohort labels, prior decisions, review
notes or earlier quotes. Submission dates in the documents remained visible.

We sorted all 336 IDs and shuffled them with Python's
`random.Random(531991).shuffle`. Five isolated readers worked through
positions 1–67, 68–134, 135–201, 202–268 and 269–336. They checked the
individual documents and prepared evidence, including full-read attestations
for negatives. One separate blinded assistant assigned all four final ratings
on both sides from those packets, with access to the source texts. The
packets showed counts, quotes, locators, notes and limitations. The coding
view hid the preparatory ratings. This measures repeatability of an assisted
review. It does not measure agreement between two independent clinicians.

We saved the [decisions and evidence](blind_reviews.csv) in shuffle order and
[locked their digest](blind_reviews.sha256) before joining by submission number.
The join also checks the transcript hash, link, decision date, panel and
product code. A disagreement is retained even when a later check suggests
how to resolve it. No label changes flow back into either input.

## Tables and checks

* [Agreement](agreement.csv) reports exact matches for three ratings among
  paired assessments, any disclosure versus N on the same pairs and all four
  states including unassessed. Each field uses 20,000 bootstrap samples of
  paired submissions, drawn as multinomial cell counts, with seeds 20261211
  through 20261214 in field order. Limits are the 2.5th and 97.5th percentiles.
  Replicates with undefined κ are excluded and valid draws counted.
* [Disagreements](disagreements.csv) includes both positive excerpts where
  available. For N versus unassessed, [context](context.csv) gives a passage
  that helps locate the issue. A passage cannot prove absence. Page labels
  come from the printed document where available.
* [Reasons](unassessed.csv) preserves field-level blanks and original text.
  [Classification](reason_codes.csv) records the primary reason chosen for
  each original submission. A missing submission-specific file, letter or
  order falls under no summary document. Missing or corrupt study text falls
  under unreadable. Inseparable study populations fall under out of scope.
  Other includes page and identifier conflicts.
* [Rates](sensitivity.csv) includes Wilson 95% limits, assessed counts and a
  second denominator that counts every blank as a negative. [Comparisons](comparisons.csv)
  reports new minus existing with independent Newcombe 95% intervals from the
  two Wilson intervals. These are exploratory comparisons without multiplicity
  or case-mix adjustment. Each ID has one vote regardless of shared data.

The original 150 and the appended 36 form `new186`. The prefix `blind_`
selects the second reading throughout. The appended 36 have only one reading.
Both `any` (Y or partial) and `Y` alone are provided.

## Run offline

From the repository root, use the [archive replay](../fda_ai_update.md#replaying-the-december-archive)
to restore the source cache and set `RUN` for the two evidence checks.
The summary calculations and tests use committed files only.

```bash
sha256sum -c docs/astra/agreement/blind_reviews.sha256
python scripts/fda_ai_agreement.py
python scripts/check_fda_ai_reviews.py docs/astra/agreement/blind_reviews.csv "$RUN/documents" --seed 20261211
python scripts/check_fda_ai_reviews.py data/new_devices_astra_20261211_all186.csv "$RUN/documents" --seed 20261211
python scripts/fda_ai_rates.py --existing data/ai-ml-enabled-devices-csv_20260305.csv \
  --baseline-reviews docs/astra/existing_sample_20261211.csv \
  --new data/new_devices_astra_20261211_all186.csv --out docs/astra/agreement/figures
python -m pytest tests/devices -q
```

## Recheck record

[Three random checks](recheck.csv) use Python 3.11
`random.Random(20261211).sample` independently on each file order, rounding
a tenth up. Samples overlap. The separate 36-submission check uses the
last 36 records in the expanded cohort. Reopening checks the quoted text,
printed page and population, including whether the number covers a subset.

| File or subset | Selected | Positive fields checked | Rating or quote corrections |
|---|---:|---:|---:|
| Appended 36 | 4 | 8 of 41 | 0 |
| Expanded 186 | 19 | 27 of 211 | 0 |
| Shuffled 336 | 34 | 36 of 324 | 0 |

One of the 19, P130020/S005, had no transcript to reopen and no positive
fields. All other sampled texts were reopened. The six additional passages
used for availability disagreements were checked separately. K191688’s
performance excerpt falls on page 42, confirmed from its footer. This corrects
the initial context locator of 41 and changes no ratings.
