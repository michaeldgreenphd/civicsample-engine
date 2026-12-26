"""Offline follow-up to the September FDA review. Read local files only."""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from devices import inventory
from scripts.fda_ai_update import BASELINE, FIELDS, ROOT, missing, read_list

DOCS = ROOT / 'docs/astra'
ORIGINAL = ROOT / 'data/new_devices_astra_20261211.csv'
EXPANDED = ROOT / 'data/new_devices_astra_20261211_all186.csv'
SEED = 20261212


def draw() -> list[dict[str, str]]:
    """Sample findings in original row and field order, before access is known."""
    with ORIGINAL.open(encoding='utf-8-sig', newline='') as f:
        candidates = [
            dict(submission_number=row['submission_number'], field=field,
                 rating=row[field + '_reported'], archived_quote=row['quote_' + field],
                 archived_page=row['page_' + field], candidate_pdf_url=row['document_url'])
            for row in csv.DictReader(f) for field in FIELDS
            if row[field + '_reported'] in ('Y', 'partial')
        ]
    if len(candidates) != 170 or len({(r['submission_number'], r['field']) for r in candidates}) != 170:
        raise ValueError('original finding frame changed')
    return random.Random(SEED).sample(candidates, 20)


def compare(snapshot: Path, as_of: date) -> dict[str, Any]:
    """Separate returns to the FDA list from new submissions missing in March."""
    prior = json.loads((DOCS / 'run_20261211.json').read_text(encoding='utf-8'))
    meta = dict(as_of=as_of.isoformat(), sha256=inventory.sha256_file(snapshot))
    if as_of <= date.fromisoformat(prior['last_updated']):
        return dict(**meta, status='not newer')
    if inventory.sha256_file(BASELINE) != prior['baseline_sha256']:
        raise ValueError('March inventory changed')
    march = set(read_list(BASELINE))
    with EXPANDED.open(encoding='utf-8-sig', newline='') as f:
        cohort = {r['submission_number'] for r in csv.DictReader(f)}
    september = (march - set(prior['absent_from_current'])) | cohort
    if len(cohort) != prior['missing'] or cohort & march or len(september) != prior['unique']:
        raise ValueError('September membership cannot be reconstructed')
    current = read_list(snapshot)
    ids = set(current)
    return dict(**meta, status='compared', total=len(ids), missing_count=len(ids - march),
                previous_missing_count=len(cohort), new_to_list=sorted(ids - september),
                dropped_from_list=sorted(september - ids),
                no_longer_listed_from_186=sorted(cohort - ids),
                new_to_review=missing(current, march | cohort))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(dest='action', required=True)
    sample = action.add_parser('sample')
    sample.add_argument('out', type=Path, help='New CSV path. Never overwrites an audit.')
    diff = action.add_parser('compare')
    diff.add_argument('csv', type=Path)
    diff.add_argument('--as-of', required=True, type=date.fromisoformat)
    args = parser.parse_args()
    if args.action == 'compare':
        print(json.dumps(compare(args.csv, args.as_of), ensure_ascii=False, indent=2))
        return
    rows = draw()
    columns = [*rows[0], 'result', 'original_pdf_sha256', 'pdf_page', 'printed_page',
               'corrected_quote', 'note']
    with args.out.open('x', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


if __name__ == '__main__':
    main()
