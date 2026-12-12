# FDA AI device list source record

**Direct download pending.** This directory contains no current FDA file.
The page date, download timestamp and SHA-256 for a direct download remain
unknown. The [September run record](../../docs/astra/run_20261211.json)
describes a separate archived capture.

The starting page recorded by the monthly pipeline is
[Artificial Intelligence-Enabled Medical Devices](https://www.fda.gov/medical-devices/artificial-intelligence-enabled-medical-devices/list-artificial-intelligence-enabled-medical-devices).
Its live URL and download link still need confirmation.

For each browser download, retain the unmodified file here and record its
filename, final FDA page URL, download URL, literal “Content current as of”
date, any distinct list update date, download timestamp with UTC offset and
SHA-256 of the saved bytes. Keep earlier captures separate. Do not substitute
a page retrieval time, HTTP header or latest decision for the FDA date.

For a saved CSV, run from the repository root with `CSV` set to the local
path and `AS_OF` to the verified list date in YYYY-MM-DD format.

```bash
python scripts/fda_ai_source_check.py compare "$CSV" --as-of "$AS_OF"
```

The offline command prints the source hash and stops before comparison for
dates through September 4, 2026. For a later date, it reports changes in
unique IDs and a newest-first review queue. The reference set combines the
March IDs still present in September with the [186 reviewed additions](../new_devices_astra_20261211_all186.csv).
A March ID that returns appears in the list changes but stays out of the
new review queue. The [handoff](../../docs/astra/HANDOFF.md) records outstanding checks.
