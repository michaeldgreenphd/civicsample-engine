# FDA source verification · draft PR #136

**Keep the September 4 caveat.** The [findings](new_devices_findings_20261211.md)
use the archived list and transcripts. The required Chrome profile could not be reached for the live check.

## 1. Current list

Resume only in the connected Chrome profile after confirming the requested
account. Stay on FDA and AccessData, with no sign-ins or forms. Stop at any
bot check and record the page. Save the original file and its provenance
in the [source directory](../../data/fda_source/README.md).

## 2. Missing submissions

The last confirmed count is 186. Stop the comparison if the list date is
September 4, 2026 or earlier. For a newer list, use the offline comparison
in the source README. Report additions, removals and the subset of the 186
that disappeared. Retain prior records.

## 3. New reviews

The new queue is undetermined. For each new ID, verify the submission on
the original summary and apply the [review rules](fda_ai_update.md#evidence-rules).
Give each Y or partial up to 40 verbatim words and a page. A negative needs
a complete reading. Keep unresolved fields blank with a reason.

## 4. Original PDF check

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

Blank outcomes mean unchecked. Record corrections in the sample by submission
and field, leaving the original rows intact. If a correction changes a rating,
flag it for a separate recalculation before release.

## 5. Disagreements

Resolved. The [27 field differences](agreement/disagreements.csv) comprise
seven differences in assigned ratings and 20 with only one rating. Use
the 524 jointly rated pairs for the three-category agreement analysis and
all 600 pairs for the comparison that includes unassessed.
