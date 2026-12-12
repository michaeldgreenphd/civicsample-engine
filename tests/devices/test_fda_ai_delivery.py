"""Offline integrity checks on the December review, independent of the source cache."""
from __future__ import annotations

import csv
import random
import re
from pathlib import Path

from scripts import fda_ai_update as update
from scripts.fda_ai_rates import rates

ROOT = Path(__file__).resolve().parents[2]
NEW = ROOT / 'data/new_devices_astra_20261211.csv'
REST = ROOT / 'data/new_devices_astra_20261211_remaining.csv'
OLD = ROOT / 'docs/astra/existing_sample_20261211.csv'
INVENTORY = ROOT / 'data/ai-ml-enabled-devices-csv_20260305.csv'


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def test_membership_and_order() -> None:
    baseline = update.read_list(INVENTORY)
    sample = [r['submission_number'] for r in read(OLD)]
    assert sample == random.Random(20261211).sample(sorted(baseline), 150)
    new, backlog = read(NEW), read(REST)
    assert len(new) == 150 and len(backlog) == 36
    combined = new + backlog
    numbers = {r['submission_number'] for r in combined}
    assert len(numbers) == len(combined) and numbers.isdisjoint(baseline)
    assert combined == sorted(sorted(combined, key=lambda r: r['submission_number']),
                              key=lambda r: r['decision_date'], reverse=True)


def test_evidence_and_rates() -> None:
    for path in (NEW, OLD):
        for row in read(path):
            assert row['Submission Number'] == row['submission_number']
            for field in update.FIELDS:
                value = row[field + '_reported']
                quote, page = row['quote_' + field], row['page_' + field]
                if value in ('Y', 'partial'):
                    assert 1 <= len(quote.split()) <= 40 and re.search('[1-9]', page)
                    assert row['document_url'] and row['transcript_url']
                    assert re.fullmatch('[0-9a-f]{64}', row['sha256'])
                elif value == 'N':
                    assert row['whole_document_read'] == 'Y'
                else:
                    assert not value and row['review_reason']
    stored = read(ROOT / 'docs/astra/figures/rates.csv')
    derived = rates(INVENTORY, NEW, OLD)
    assert stored == [{k: '' if v is None else str(v) for k, v in row.items()} for row in derived]
