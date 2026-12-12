# FDA AI device list · December 11, 2026 download

The project owner downloaded [this CSV](aiml-devices-csv_20261211.csv) from
FDA’s [Artificial Intelligence-Enabled Medical Devices list](https://www.fda.gov/medical-devices/artificial-intelligence-enabled-medical-devices/list-artificial-intelligence-enabled-medical-devices)
on **December 11, 2026** and supplied the original bytes as `aiml-devices-csv (1).csv`.
We verified the supplied SHA-256 before parsing. December 11 dates the download.
The file does not establish an FDA page revision date.

| Property | Verified value |
|---|---|
| File size | 149,887 bytes |
| Data records | 1,709 |
| Distinct submission numbers | 1,709 |
| Earliest final decision | 1995-09-29 |
| Latest final decision | 2026-09-30 |
| SHA-256 | `3fc7963e003a2fffaa27d23282fb757fb22d773c1cef3bd1b74b568ab5109f1e` |

The count excludes the header. A quoted field contains an embedded newline.
Preserve the original line endings and whitespace to keep the checksum intact.

## Offline replay

From the engine root with the [review dependencies](../../docs/astra/fda_ai_update.md#run-from-the-engine-root)
installed, run the following commands.

```bash
printf '%s  %s\n' '3fc7963e003a2fffaa27d23282fb757fb22d773c1cef3bd1b74b568ab5109f1e' data/fda_source/aiml-devices-csv_20261211.csv | sha256sum -c -
python scripts/fda_ai_december.py
python -m pytest tests/devices/test_fda_ai_december.py -q
```

The replay checks the digest, runs the monthly update in queue-only mode,
compares submission numbers with March and September, and joins the
[stored 186](../new_devices_astra_20261211_all186.csv) and
[95 pending reviews](../new_devices_astra_20261211_increment.csv).
It rebuilds the [281-row cohort](../new_devices_astra_20261211_all281.csv),
[change list](../../docs/astra/december/list_changes.json), rates, gap intervals
and figures without contacting FDA. Use `--no-figures` to omit plotting.
The [handoff](../../docs/astra/HANDOFF.md) separates list verification from
the outstanding document review.

For the missing-submission queue alone, choose a private output directory.

```bash
python scripts/fda_ai_update.py --out "$HOME/fda-review" --queue-only --limit 281 \
  --snapshot data/fda_source/aiml-devices-csv_20261211.csv --downloaded-on 2026-12-11 \
  --update-date-unknown --expected-sha256 3fc7963e003a2fffaa27d23282fb757fb22d773c1cef3bd1b74b568ab5109f1e \
  --source-url https://www.fda.gov/medical-devices/artificial-intelligence-enabled-medical-devices/list-artificial-intelligence-enabled-medical-devices
```

## Original PDFs · December 12, 2026

[`scripts/fda_ai_pdf_fetch.py`](../../scripts/fda_ai_pdf_fetch.py) downloaded FDA's
summaries for the 95 additions and the 20 sampled findings on December 12, 2026,
between 04:58 and 05:08 UTC. It contacted only `www.accessdata.fda.gov` and refuses
any other host before sending. The PDFs stay in `data/fda_pdfs/`, which Git ignores.

- The [manifest](pdf_manifest_20261212.csv) lists every request with its URL, UTC time,
  HTTP status, outcome, size and SHA-256. A release page's digest is of the HTML as served.
- The [status table](pdf_status_20261212.csv) gives one outcome per submission.

FDA's release database answered HTTP 400 to 61 of the first 115 page requests. After
eight runs all 115 pages answered, each naming its own submission and listing the PDF
already fetched. The runs retrieved 114 summaries. K260980 has none: its release page
lists only a 510(k) Statement. Thirty-one fallback addresses returned 404 and are
recorded as not found.

```bash
python scripts/fda_ai_pdf_fetch.py --manifest data/fda_source/pdf_manifest_20261212.csv \
  --status data/fda_source/pdf_status_20261212.csv
```

A rerun reuses every settled document, retries only failures and rewrites both tables.
The [PDF review](../../docs/astra/pdf_review/README.md) uses these files.
