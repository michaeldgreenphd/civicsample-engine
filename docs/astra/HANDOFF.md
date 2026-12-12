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

## 3. Uncoded queue

All [95 additions](../../data/new_devices_astra_20261211_increment.csv) await
submission-specific evidence. A proxy refused the connection to
`www.accessdata.fda.gov` for K254302 with HTTP 403 on both attempts. The
same host serves the other 94 summaries. They were not requested individually.

Once that host is accessible, retrieve only the listed 95 summaries using
the authorized script. Start with the 65 radiology and 10 cardiovascular IDs.
Apply the [same evidence rules](fda_ai_update.md#evidence-rules), including a
complete read for N and a verbatim quote of at most 40 words plus page for
every Y or partial. Keep the frozen rows intact. Save subsequent decisions
in a new keyed review and rerun the comparisons after checking the quotes.

## 4. Reporting gaps

All four full-or-partial gaps remain positive among assessed submissions.
When every blank counts as N in both cohorts, all four intervals include zero.
Use the [two estimates together](december/gaps.png). Avoid a claim about
July–September reporting until those documents have been assessed.
[Tables and figures](new_devices_findings_20261211.md) distinguish the
stored labels from the single-coder comparison.

## 5. Original documents

The September list limitation is retired. **0 of 20 original PDF checks
are complete.** This separate audit still requires the requested connected
Chrome profile. Confirm the account first. Stay on FDA and AccessData,
with no sign-ins or forms. Stop at any CAPTCHA or bot check and record the page.

The separate [transcript recheck](december/recheck.csv) used seed 20261211
to sample 29 of the 281 IDs in CSV order. Twenty transcripts were available
and nine cases remained blank. All 28 positive citations matched their text
and printed page markers. No ratings or quotes changed. For K253720, keep
the 68-subject EF pool separate from the 50-patient Echo test on page 14.
Check the differing Auto OB counts on pages 15–16 against the original before
using them as patient denominators.

### How to resume the PDF check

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
