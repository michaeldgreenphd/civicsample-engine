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
