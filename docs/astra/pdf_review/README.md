# Original FDA PDFs: 20 quote checks and the 95 December additions

**Reading the 95 additions from FDA's original PDFs lifts all four blanks-as-N
intervals for full or partial reporting above zero.** In December, with the 95 unread,
counting blanks as no disclosure pulled all four across zero. Among assessed
submissions the gaps moved by 2.5 points or less. Nineteen of the 20 sampled archive quotes match the original
PDFs word for word, and none of the 95 is an older device that FDA added late.

## 1. Retrieval

[`scripts/fda_ai_pdf_fetch.py`](../../../scripts/fda_ai_pdf_fetch.py) contacted only
`www.accessdata.fda.gov` on December 12, 2026. It read each submission's release page,
then fetched the summary that page links, with the same `collect()` as the monthly
update. The two lists name 115 submissions. The
[manifest](../../../data/fda_source/pdf_manifest_20261212.csv) records all 260
requests with URL, UTC time, HTTP status and SHA-256. The
[status table](../../../data/fda_source/pdf_status_20261212.csv) gives one outcome per
submission. The PDFs stay in `data/fda_pdfs/`, which Git ignores.

- 114 summaries were retrieved: 110 510(k) summaries, 2 De Novo decision summaries
  and 2 PMA SSEDs. All 115 release pages name their own submission, and each of the
  114 lists the file fetched.
- **One failure.** K260980 has no summary. Its release page lists only a 510(k)
  Statement.
- Two 510(k) summaries are scans with no text layer: K260192 and K260567.

## 2. Twenty archived quotes against the original PDFs

[Results](original_pdf_check.csv) are keyed by submission and field. The
[drawn sample](../original_pdf_sample.csv) is unchanged. Each candidate URL was the
file FDA's release page lists. The check compared each quote with the PDF text
layer after collapsing whitespace, then read the printed page label on the same
page. Three table quotes and DEN250014's image-only pages 7 to 9 were also read on
the page image.

| Result | Findings |
|---|---:|
| match | 19 |
| page differs | 0 |
| quote differs | 1 |
| not found | 0 |

**DEN250014 race** is the exception. The ethnicity and race rows are on printed page 9,
not 8, and the archive's text inserted "{" before 11 and moved "American" out of its
row. The corrected quote is in the results. The rating stays partial.

The same pages show three issues outside the sample, recorded in
[additional corrections](additional_corrections.csv). DEN250014 sex sits on page 9 and
ethnicity carries the same correction as race. The age quote comes from the validation
table on page 8. Page 7, where the stored row points, holds the training table. The
original also prints the first age band, which the archive garbled, so the four bands
cover all 857 recordings. **Age could move from partial to Y.** That change is flagged
for a separate recalculation and is not applied.

## 3. Coding the 95

### How the readings were made

Eight fresh assistant sessions read the 92 readable summaries in batches of 10 to
12, under the [evidence rules](../fda_ai_update.md#evidence-rules). Like the
earlier blinded readers, they received submission numbers, device and company
names, the documents and the rules, with no cohort label and no earlier decision
about the submissions they read. The brief quoted rulings from the earlier coding as
precedents. The coordinating
session coded K260980, K260192 and K260567 itself.

Quotes come from the PDF text layer and cite one-based PDF pages. Most 510(k) PDFs
carry FDA's Indications for Use form as an image without text. Readers viewed every
such page and listed it in `pages_read_as_images`. The
[checker](../../../scripts/check_fda_ai_reviews.py) now accepts an N on such a PDF only
when that list names every page without text. Evidence seen only on an image stays
blank, with the transcription in the note.

### Results

The [keyed review](../../../data/new_devices_astra_20261212_increment_review.csv)
replaces nothing. The [frozen queue](../../../data/new_devices_astra_20261211_increment.csv)
keeps its 95 blank rows.

| Field | Y | partial | N | Blank |
|---|---:|---:|---:|---:|
| Sex or gender | 18 | 19 | 51 | 7 |
| Race | 8 | 6 | 77 | 4 |
| Ethnicity | 8 | 7 | 76 | 4 |
| Age | 25 | 21 | 43 | 6 |

**88 of 95 have all four fields assessed.** Four have none and three have one or two
blanks. [Reasons](unassessed.csv) fall into four categories.

| Category | Submissions |
|---|---|
| No summary document | K260980 |
| Unreadable | K260192, K260567 (scanned summaries), K262127 (testing pages are images), K262452 (sex table on an image page) |
| Out of scope | K260852 (demographics pool training and validation data) |
| Other | K260382 (summary pages print K260328) |

K260192's scanned page reads "72.4% female and 27.6% male" for more than 1,800 examinations.
It would be a Y with a checkable text layer.

### Changes after reading

The coordinator changed [11 field ratings in 8 submissions](coordinator_changes.csv)
to follow three precedents from the earlier coding:

- **Heading.** A list under one heading counts for that field only, as both earlier
  readings coded K253595, K260667 and K253564. This changed K252571, K253884,
  K260086 and K260898.
- **Coverage.** A distribution that leaves subjects unaccounted for is partial, as in
  K253818. This changed K260008, K260055 and K261835.
- **Cohorts.** A validation on patient data without demographics makes the field
  partial, as in K253148. This changed K261349.

The coordinator knew the cohort when making these changes. On the readers' own
ratings every full-or-partial interval below still excludes zero. The changes lower
the new cohort's counts by three for race and one for ethnicity.

### Quote-and-page check

`scripts/check_fda_ai_reviews.py` passed all 95 rows against the PDFs. It verified
112 quotes on their cited pages, the 40-word limit and a complete reading behind every
N. Seed 20261211 drew [ten records](recheck.csv); nine were reopened, and K260980 has
no document. Six positive fields were checked and confirmed. K260008's sex change is
among the eleven above. A
keyword screen also listed 291 passages on N fields. Rereading them found
indications, intended populations, training data, subgroup names without results
and unrelated words, but no qualifying evidence.

## 4. Decision dates

**None of the 95 is an older device added late.** FDA's list dates every decision
from July 1 through September 30, 2026: 37 in July, 24 in August and 34 in
September. The September list's newest decision was June 29, 2026. The
[letters](decision_dates.csv) agree: 92 of 93 letter dates match the list. K253794's
letter is dated August 16, 2026, while the list says August 10. P250029's SSED gives
the list's approval date of July 24, 2026. K260980 has no document.

## 5. Totals, intervals and sensitivity for 281

The [281-row cohort](../../../data/new_devices_astra_20261212_all281.csv) joins the
frozen 186 to the 95. Under the stored coding, [rates](comparisons.csv) count Y and
partial as reported with Wilson intervals.

| Field | New 281, reported/assessed (95% interval) | Historical sample, reported/assessed (95% interval) | New, blanks counted as N |
|---|---:|---:|---:|
| Sex or gender | 105/243 · 43.2% (37.1–49.5) | 38/132 · 28.8% (21.8–37.0) | 105/281 · 37.4% |
| Race | 49/246 · 19.9% (15.4–25.4) | 15/132 · 11.4% (7.0–17.9) | 49/281 · 17.4% |
| Ethnicity | 46/246 · 18.7% (14.3–24.0) | 13/132 · 9.8% (5.8–16.1) | 46/281 · 16.4% |
| Age | 123/245 · 50.2% (44.0–56.4) | 47/132 · 35.6% (28.0–44.1) | 123/281 · 43.8% |

The gaps use the locked second reading for the 186 and the historical sample, as in
December, with Newcombe 95% intervals. The 95 have one reading in both codings, as
the appended 36 did.

| Field | Assessed gap, points (95% interval) | All blanks as N (95% interval) | December, all blanks as N |
|---|---:|---:|---:|
| Sex or gender | +15.4 (5.3–24.6) | +12.7 (3.4–21.3) | −0.4 (−9.3–7.8) |
| Race | +9.1 (1.4–15.9) | +7.7 (0.8–13.8) | +2.8 (−3.8–8.5) |
| Ethnicity | +10.4 (3.1–16.8) | +9.0 (2.5–14.8) | +3.7 (−2.5–9.0) |
| Age | +16.7 (6.4–26.4) | +14.2 (4.5–23.2) | −2.2 (−11.4–6.6) |

![Reporting gaps with the 95 read](gaps.png)

**Full disclosure is weaker.** Counting Y only, the assessed sex gap is +9.2 points
(1.39–16.1). Race is +5.1 (0.21–9.3) and ethnicity +5.0 (0.15–9.3), barely above zero.
Age is +3.5 (−5.62–11.9) and includes zero. The stored coding gives the same pattern,
with every full-or-partial interval above zero. [Before and after](change.csv) pairs
each of the 32 estimates with its December value. [Totals](totals.csv) and the
[panel](panel.png) and [decision-year](year.png) figures cover the same cohort.

## 6. Limits

- The 95 were read from original PDFs, the 186 and the historical sample from archived
  transcripts. The 20-quote check supports the archive's positive quotes. It does not
  test the archive's negatives.
- No OCR was run. Four submissions with scanned or image-only pages stay partly or
  wholly blank: K260192, K260567, K262127 and K262452. Three of them show evidence on
  the image. They count as unassessed, and as N in the blanks-as-N columns.
- The comparisons remain exploratory, without multiplicity or case-mix adjustment.
- The DEN250014 age flag would add one Y to the 186 if accepted. It changes no
  full-or-partial count.

## 7. Reproduce

```bash
python scripts/fda_ai_pdf_fetch.py --manifest data/fda_source/pdf_manifest_20261212.csv \
  --status data/fda_source/pdf_status_20261212.csv
python scripts/check_fda_ai_reviews.py data/new_devices_astra_20261212_increment_review.csv \
  data/fda_pdfs/documents --seed 20261211
python scripts/fda_ai_pdf_review.py
python -m pytest tests/devices -q
```

The first two commands need the PDFs. The last two use committed files only.
