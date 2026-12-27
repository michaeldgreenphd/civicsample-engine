# Monthly FDA AI device review

## Inventory and scope

The source list is [data/ai-ml-enabled-devices-csv_20260305.csv](../../data/ai-ml-enabled-devices-csv_20260305.csv).
Its six columns are the first six below. The engine's [enriched inventory](../../data/ai-ml-enabled-devices-enriched.csv)
adds the final two. Here are the first three records, including their historical path strings.

| Date of Final Decision | Submission Number | Device | Company | Panel (Lead) | Primary Product Code | pdf_url | local_pdf_path |
|---|---|---|---|---|---|---|---|
| 12/30/25 | K253532 | TruSPECT Processing Station | Spectrum Dynamics Medical, Ltd. | Radiology | QIH | https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253532.pdf | Data/FDA Summary Statements/2026-04-16_K253532.pdf |
| 12/23/25 | K253091 | ART-Plan+ (v3.1.0) | Therapanacea Sas | Radiology | MUJ | https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253091.pdf | Data/FDA Summary Statements/2026-04-16_K253091.pdf |
| 12/23/25 | K252379 | AIR Recon DL | Ge Medical Systems, LLC | Radiology | LNH | https://www.accessdata.fda.gov/cdrh_docs/pdf25/K252379.pdf | Data/FDA Summary Statements/2026-04-16_K252379.pdf |

**Submission Number** identifies a regulatory submission. It can repeat across source rows. Keep leading zeroes and the full PMA supplement suffix. Uppercase and trim surrounding whitespace. The baseline has 1,451 rows for 1,430 IDs, with seven identical duplicate pairs and 14 spelling variants. Compare only those IDs. A product, device family, manufacturer or patient can appear more than once.

[build_device_links.py](../../scripts/build_device_links.py) reads both files. This update reuses its [inventory](../../devices/inventory.py), [FDA acquisition](../../devices/acquire.py), [document classification](../../devices/documents.py) and [PDF extractor](../../devices/pdftext.py). The earlier [fetcher](../../scripts/extraction/fetch_fda_pdfs.py) reads a fixed snapshot and rewrites the enriched file. Its uniform URL pattern can retrieve De Novo orders instead of decision summaries and miss PMA SSEDs. The model extraction script has no role here.

## Run from the engine root

Use Python 3.11. Keep the private cache outside Git. It contains complete regulatory correspondence. Run these commands by hand each month. They leave both inventories, the linked-study build, site and scheduled jobs untouched.

```bash
python -m pip install -r requirements-dev.txt -r docs/astra/requirements.txt
python -m pytest tests/devices -q
python scripts/fda_ai_update.py --out "$HOME/fda-review" --limit 150
```

The default fetches the [list page](https://www.fda.gov/medical-devices/artificial-intelligence-enabled-medical-devices/list-artificial-intelligence-enabled-medical-devices) and follows its labelled CSV link. It requires a dated label, preferring an explicit last update over “Content current as of”. Check the recorded label in `run.json`. A footer dates the page and can lag a file revision. The directory name records the UTC download date, update date and raw digest prefix. The raw page and CSV, source URL, full SHA-256, code version, exclusions and counts stay together.

- Add `--queue-only` for list and diff only. Use `--snapshot FILE --source-url URL --last-updated YYYY-MM-DD --downloaded-on YYYY-MM-DD` to reuse original list bytes and dates. For a saved download with no verified page date, use `--update-date-unknown` in place of `--last-updated`. Supply `--expected-sha256 HEX` to check the source before parsing. A snapshot alone still requests documents.
- Pass each **accepted** increment as `--completed ledger.csv`, a one-column file headed `submission_number`. Omit pending IDs so they return on the next run. Use a separate output root for a changed baseline or ledger. Never feed an unreviewed queue back as accepted.
- Optionally use `--sample-existing 150 --seed 20261211` for a reproducible simple random comparison drawn from sorted unique baseline IDs before document retrieval. Keep the resulting draw. Use the same seed and unchanged baseline for a fixed comparison.
- Verify row counts, `duplicates` and `absent_from_current`. Malformed IDs, invalid dates, conflicting duplicates, changed headers or a missing date label stop the run. Inspect the source before changing the parser. Disappearances never remove history.
- `queue.csv` is newest decision first with ascending ID for ties. `remaining.csv` lists rows beyond the cutoff. By default the locator covers the whole queue. `documents.csv` logs coverage. Copy `review_template.csv` and, if sampled, `existing_template.csv` to separate working files before editing. Generated files are replaced on replay.

Under `documents/ID/` (slash becomes underscore), the release log records FDA links and the manifest records attempts, failures and URL guesses. PDFs live in `store/` by digest. `pages.json` keeps page order and `hits.json` gives one match, context and one-based PDF page per hit. The PDF path in a template is relative to the run. Temporary failures retry on replay. A new monthly directory retries earlier 404s. No OCR, inference service or paid API runs.

## Evidence rules

1. Check the release record, number on the summary, device and document type. A letter, parent approval, predicate or unvalidated URL alone cannot support a row. Leave unverified fields empty with a reason. Review missing and garbled pages before concluding absence.
2. Read the hits and the study. Record the observed test or validation population. Keep denominators with units, substudies separate, and patient, scan and reader counts distinct. Never sum potentially overlapping cohorts. Record study sites and countries only where supported. Leave unknowns blank.
3. Use **Y** for a quantitative distribution, observed age summary or explicitly single-group cohort. **partial** covers selected shares, incomplete cohorts, named subgroup results, qualitative composition or inseparable race and ethnicity. Preserve source spellings under the source heading, even when unfamiliar. Combined tables can contribute partial to both fields. Patient gender is included under sex with source wording preserved. Country alone does not establish ethnicity. An unknown category can be reported even when the underlying value is missing.
4. Training, eligibility, indications, design plans and nonspecific statements about subgroup testing do not establish composition. Record **N** only after reading the whole document and finding no qualifying evidence. Mark `whole_document_read` only then or after an equally complete positive review. Never infer N from a failed fetch or zero hits.
5. Give each Y or partial a verbatim `quote_<field>` of at most 40 words and `page_<field>`. For PDFs use the one-based PDF page. Collapse only whitespace in quotations. A quote anchors the finding, while notes describe additional cohorts and discrepancies. Keep contacts and reviewer names out. Reopen the sampled records and check the numbers, context and page manually.

```bash
python scripts/check_fda_ai_reviews.py reviewed.csv "$RUN/documents" --seed 20261211
python scripts/fda_ai_rates.py --existing data/ai-ml-enabled-devices-csv_20260305.csv \
  --baseline-reviews baseline_reviewed.csv --new reviewed.csv --out figures
```

Set `RUN` to the directory printed by the update command. The evidence check validates source digests, text, page and length, then prints a 10% sample rounded up. Review each cited field before regenerating figures. The rates script uses only classified fields and also emits strict Y-only estimates. No output is automatically published.

## Replaying the December archive

The [December 11 download](../../data/fda_source/README.md) supersedes the earlier list for current membership. The steps below reproduce the original September archive and its transcript review.

The [run record](run_20261211.json) and [notes](../../data/new_devices_astra_20261211_notes.md) identify the exact list, transcript revision and exceptions. Four supplements have no transcript.

For an exact replay from the repository root, this optional download step restores only pinned public source files to a private directory. It checks each digest before saving and refuses to replace an existing file with different bytes.

```bash
export SOURCE="$HOME/fda-review/archive-20261211"
python - <<'PY'
import csv, hashlib, json, os, re, time
from pathlib import Path
import requests

root = Path(os.environ['SOURCE'])
(root / 'text').mkdir(parents=True, exist_ok=True)
raw = 'https://raw.githubusercontent.com/'
digest = json.loads(Path('docs/astra/run_20261211.json').read_text())['sha256']
files = [(root / 'list.csv', digest, raw + 'Pratiikpy/sakaime/09b0034ce7155ae45b7a5bad4e377c06d19e6d73/'
          + 'data/cassettes/public-evidence-2026-10-27/bodies/' + digest)]
prefix = raw + 'YamKabakov/lotter-claude-classifier/4c7673ae20d3f26fc19929fbeca9152076937446/fda_classifier/cache/text_cache/'
for table in ('data/new_devices_astra_20261211.csv', 'data/new_devices_astra_20261211_remaining.csv',
              'docs/astra/existing_sample_20261211.csv'):
    with open(table, encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            if row['transcript_url']:
                name = row['submission_number'].replace('/', '_') + '.txt'
                if not re.fullmatch(r'(?:K|DEN|P)[0-9]{6}(?:_S[0-9]{3})?\.txt', name):
                    raise ValueError(name)
                files.append((root / 'text' / name, row['sha256'], prefix + name))
with requests.Session() as session:
    for path, digest, url in files:
        if path.exists():
            body = path.read_bytes()
        else:
            time.sleep(0.55)
            response = session.get(url, timeout=60)
            response.raise_for_status()
            body = response.content
        if hashlib.sha256(body).hexdigest() != digest:
            raise ValueError(path)
        if not path.exists():
            path.write_bytes(body)
PY
```

Then run the offline replay and checks.

```bash
RUN=$(python scripts/fda_ai_update.py --out "$HOME/fda-review" --sample-existing 150 --seed 20261211 \
  --snapshot "$SOURCE/list.csv" --last-updated 2026-09-04 --downloaded-on 2026-10-27 \
  --source-url 'https://www.fda.gov/media/178541/download?attachment' --texts "$SOURCE/text" \
  --text-base-url https://github.com/YamKabakov/lotter-claude-classifier/blob/4c7673ae20d3f26fc19929fbeca9152076937446/fda_classifier/cache/text_cache)
python scripts/check_fda_ai_reviews.py data/new_devices_astra_20261211.csv "$RUN/documents" --seed 20261211
python scripts/check_fda_ai_reviews.py docs/astra/existing_sample_20261211.csv "$RUN/documents" --seed 20261211
python scripts/fda_ai_rates.py --existing data/ai-ml-enabled-devices-csv_20260305.csv \
  --baseline-reviews docs/astra/existing_sample_20261211.csv \
  --new data/new_devices_astra_20261211.csv --out docs/astra/figures
```

Archived text can lose page breaks. Its hits use line anchors with a null PDF page. For this mode the checker verifies the quote against the entire saved transcript and requires a printed page label. Only a reader can check that label. Reconcile these provisional records with a fresh FDA run before accepting them.
