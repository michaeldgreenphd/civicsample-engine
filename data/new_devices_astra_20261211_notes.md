# FDA device update · December 11, 2026

**Current update.** The [December 11 download](fda_source/README.md) expands the [review queue to 281](new_devices_astra_20261211_all281.csv). The [95 additions](new_devices_astra_20261211_increment.csv) await documents. See the [findings](../docs/astra/new_devices_findings_20261211.md) for current intervals and the [handoff](../docs/astra/HANDOFF.md) for outstanding PDF checks.

**Original review record.** The counts below describe the first 150 of [186 September additions](new_devices_astra_20261211_all186.csv). The [individual reasons](../docs/astra/agreement/unassessed.csv) and [recheck results](../docs/astra/agreement/recheck.csv) cover that review. Its evidence comes from archived transcripts.

[150 selected submissions](new_devices_astra_20261211.csv) · [36 remaining](new_devices_astra_20261211_remaining.csv) · [Findings](../docs/astra/new_devices_findings_20261211.md) · [Monthly procedure and three example rows](../docs/astra/fda_ai_update.md) · [Run metadata](../docs/astra/run_20261211.json)

## Provenance and reconciliation

- The [March 5 source](ai-ml-enabled-devices-csv_20260305.csv) has 1,451 rows and 1,430 unique submission numbers. ID comparison preserves supplements and ignores device names.
- The [archived FDA CSV](https://github.com/Pratiikpy/sakaime/blob/09b0034ce7155ae45b7a5bad4e377c06d19e6d73/data/cassettes/public-evidence-2026-10-27/bodies/b1efeb680371f44cae574ae5a5aa548ac8a63391e6888a007b17177d17527880) matches its [capture record](https://github.com/Pratiikpy/sakaime/blob/09b0034ce7155ae45b7a5bad4e377c06d19e6d73/data/sources/snapshots/fda-ai-enabled-devices.yaml) at 141,468 bytes and SHA-256 `b1efeb680371f44cae574ae5a5aa548ac8a63391e6888a007b17177d17527880`. The record dates FDA content and Last-Modified to September 4, 2026 and download to October 27. Those dates come from the archive. The [September 27 copy](https://github.com/UM-IHC-CA2i/ai2practice/blob/eba9ced98cb9ef994573cfb6ef8942cdb5f24ca5/data/fda-ai-enabled-medical-devices.csv) independently matches all 1,614 parsed records in order. Some device names have an anomalous trademark character, retained as supplied.
- All 1,614 numbers are distinct. Of these, 1,428 overlap and 186 are missing from March. Two March numbers, DEN200030 and K243042, disappeared. Reconcile separately without deleting or relabelling prior records. The net difference is 184.
- The cutoff divides five February 6 decisions. Ascending ID breaks the tie after K251474. The selected set has 145 K, 4 DEN and 1 P, all decided in 2026. The remaining 36 include 31 decisions from 2026 and 5 from 2025. No demographic review was attempted for those 36.
- The [historical sample](../docs/astra/existing_sample_20261211.csv) is a simple random draw of 150 from sorted March IDs with Python 3.11 `random.Random(20261211).sample`. The November build [recorded](../docs/device_links/runs/2026-11-14/summary.json) 1,422 unsearched and eight insufficient for demographics. The comparison covers only the newly assessed sample.

## Evidence and exceptions

All 150 selected [public transcripts](https://github.com/YamKabakov/lotter-claude-classifier/tree/4c7673ae20d3f26fc19929fbeca9152076937446/fda_classifier/cache/text_cache) were opened. The archive's [text converter](https://github.com/YamKabakov/lotter-claude-classifier/blob/4c7673ae20d3f26fc19929fbeca9152076937446/fda_classifier/fetch_fda.py) can use OCR on low-text pages. This review used existing plain text only, with no OCR, model calls or classification outputs. Transcription errors, missing tables and omitted breaks are possible. `sha256` identifies the reviewed text. `transcript_url` pins the actual source. `document_url` and `pdf_url` are inferred FDA targets, unverified on every row. PDF paths and PDF page counts are blank.

A printed page label refers to the summary, decision memo or SSED section. `whole_document_read` means the entire available transcript was read and judged sufficiently complete. Every N required that reading. Blanks remain unassessed. A Y or partial can stand on positive evidence even if another page is missing. Each positive has a quote and a printed page. Names of demographic categories follow the source. A quote can illustrate one of several cohorts. Notes explain population limits and units. A site address, user population or training set does not establish validation geography.

| Field | New Y | partial | N | Blank | Historical Y | partial | N | Blank |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Sex or gender | 32 | 21 | 72 | 25 | 16 | 22 | 94 | 18 |
| Race | 13 | 16 | 96 | 25 | 3 | 12 | 117 | 18 |
| Ethnicity | 13 | 14 | 98 | 25 | 3 | 10 | 119 | 18 |
| Age | 34 | 27 | 65 | 24 | 29 | 18 | 85 | 18 |

**125 of 150 new submissions** have all four fields assessed. One has age only. Twenty-four are entirely unassessed. Per-row reasons are in `review_reason`.

| Reason for withholding at least one field | New submissions |
|---|---|
| Order, letter or indications only | DEN250028, DEN250007, K254115, K252708, K253535 |
| Inconsistent IDs needing original documents | K253584, K253578, K254016 |
| Missing page labels for evidence or unclear separation of validation data | K261713, K253690, K253192, K260497, K254013, K260785, K253930, K253288, K253944, K253442 |
| Missing tables, garbling or uncertain completeness | K253992, K254189, K252099, K251901, K243348 |
| Cadaver versus patient cohort unresolved | K260077 |
| Missing page markers, age evidence retained | K253649 |

DEN250014 and DEN250057 have four positive fields each but incomplete tables elsewhere. No negative was inferred. K253984 has a legible six-page summary despite broken glyphs and an automatic letter classification. The review corrects its document type. The backlog has texts for 33 IDs and none for P130020/S005, P220012/S059 and P980016/S939. In the historical sample 149 transcripts opened, 132 were assessable and P140011/S008 lacked its own text. No parent SSED was substituted. The 17 other historical exceptions are identified individually in the historical CSV.

## Recheck and corrections

The [offline checker](../scripts/check_fda_ai_reviews.py) matched all 170 new and 113 historical positive or partial quotes to the archived bytes after collapsing whitespace. All are at most 40 words and have page labels. Page placement and interpretation require reading. The checks do not certify PDF fidelity.

A fresh seed of 20261211 applied to each CSV's row order selected 15 records from each. The 15 new texts were fetched again from the pinned revision. All digests agreed. All 23 positive or partial fields (6 sex, 4 race, 5 ethnicity, 8 age) were checked in context against printed pagination. **DEN250014 age moved from page 8 to 7**. The sex and combined ethnicity/race rows start on 8. **K252148 race** was shortened from a quotation spanning pages 5–6 to the contiguous portion on 6. No new-sample reporting status changed during this recheck.

New draw — K260166, K260113, K260780, K252237, K252421, K253686, K261405, K252953, DEN250014, K260032, K260419, K260524, DEN250057, K252538, K252148.

Historical draw — K243617, K201034, K223855, K200750, P140011/S008, K211867, K202229, K212466, K180163, K240697, K240704, K212074, K250416, K252204, K250818. Fourteen reopened and matched, with ten positive fields checked. P140011/S008 had no source and no positive fields. K223855 sex changed from Y to partial because only male shares were given.

Across the full review the same selected-share rule changed sex to partial for K250221 and K251218 and age to partial for K253801. K253818 race became partial for inconsistent coverage. Identifier discrepancies put K253584 and K250443 on hold. Missing markers put three negative fields for K253649 on hold. All counts and figures reflect these decisions.
