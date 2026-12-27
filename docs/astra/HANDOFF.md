# December 11 FDA review · draft PR #136

## 1. Source file

The [original download](../../data/fda_source/README.md) passed the supplied
SHA-256 check. It contains 1,709 unique IDs with decisions from September 29,
1995 through September 30, 2026. The attached file establishes membership for
the December 11 download.

## 2. Submission changes

The [monthly update](../../scripts/fda_ai_update.py) found **281 missing from
March**. All 186 prior additions remain listed. The [change record](december/list_changes.json)
identifies 95 additions and zero removals since September 4. Rerun
`python scripts/fda_ai_december.py` from the engine root to rebuild this review
offline. Preserve the raw CSV bytes, including mixed line endings.

## 3. The 95 additions

All [95 additions](../../data/new_devices_astra_20261211_increment.csv) were read
from FDA's original PDFs on December 12, 2026. The [PDF review](pdf_review/README.md)
records the retrieval, the readings and the checks. The decisions are in a
[new keyed review](../../data/new_devices_astra_20261212_increment_review.csv); the
frozen rows are unchanged. **88 of 95 have all four fields assessed.** K260980 has
no summary, two summaries are scans without a text layer and K260382's summary
prints another number. The evidence checker passed all 95 against the PDFs.

The coordinator changed 11 reader ratings to follow three precedents from the
earlier coding. [Each change](pdf_review/coordinator_changes.csv) names its reason.
Decide whether to keep them; every full-or-partial interval excludes zero either way.

## 4. Reporting gaps

All four full-or-partial gaps remain positive among assessed submissions.
With the 95 read, they also stay above zero when every blank counts as N in
both cohorts. Use the [two estimates together](pdf_review/gaps.png). Under full
disclosure (Y only), race and ethnicity sit barely above zero and age includes it.
[Tables and figures](new_devices_findings_20261211.md) distinguish the
stored labels from the single-coder comparison.

## 5. Original documents

The September list limitation is retired. **All 20 original PDF checks are
complete.** The PDFs came directly from `www.accessdata.fda.gov`, without a
browser. In the [results](pdf_review/original_pdf_check.csv), 19 match and one
quote differs: DEN250014 race sits on printed page 9, not 8. The same pages move
three other [DEN250014 locators](pdf_review/additional_corrections.csv). Its age
could become Y; that flag awaits a separate recalculation.

The separate [transcript recheck](december/recheck.csv) used seed 20261211
to sample 29 of the 281 IDs in CSV order. Twenty transcripts were available
and nine cases remained blank. All 28 positive citations matched their text
and printed page markers. No ratings or quotes changed. For K253720, keep
the 68-subject EF pool separate from the 50-patient Echo test on page 14.
Check the differing Auto OB counts on pages 15–16 against the original before
using them as patient denominators.

### How the PDF check was drawn

[Twenty findings](original_pdf_sample.csv) are fixed before retrieval.
Reproduce the draw with Python 3.11 from the repository root, using a new
output filename. The command refuses to replace an existing file.

```bash
python scripts/fda_ai_source_check.py sample /tmp/fda-original-draw.csv
```

The draw used seed 20261212, the original 150 in CSV order and the field order
sex, race, ethnicity, age. It sampled without replacement from the 170 Y or
partial pairs. Do not replace inaccessible cases.

The candidate links come from the earlier review. Check the submission
and document type before recording an outcome. Store the PDF digest, the
one-based file page and the printed page separately. Compare the cited
printed page with the original label. Cover letters can shift file pages.

| Outcome | Evidence required |
|---|---|
| match | The exact passage and printed locator agree after whitespace normalization. |
| page differs | The passage matches elsewhere. Record the corrected locator. |
| quote differs | The passage is identifiable but the wording differs. Record the verbatim correction and any page change. |
| not found | A completed lookup failed to locate the correct summary or passage. Explain which in the note. |

The drawn sample keeps its blank outcomes. The
[results](pdf_review/original_pdf_check.csv) record each outcome by submission
and field, leaving the original rows intact. If a correction changes a rating,
flag it for a separate recalculation before release.
