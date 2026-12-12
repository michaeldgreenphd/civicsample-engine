"""Verify review evidence offline and select a reproducible random tenth to reopen.

PDF page numbers count from one. For a provisional text archive only, check the
quote against its transcript and require a printed locator for manual checking.
A machine cannot certify that a person read a document, or what a quote means.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from devices import inventory
from scripts.fda_ai_documents import _read
from scripts.fda_ai_update import FIELDS, SUBMISSION


def check(row: dict[str, str], directory: Path) -> int:
    sn = row['submission_number']
    if not SUBMISSION.fullmatch(sn) or row['Submission Number'] != sn:
        raise ValueError(f'{sn}: submission mismatch')
    status = row['document_status']
    digest = row['sha256']
    folder = directory / sn.replace('/', '_')
    text = ''
    pages = []
    if status in ('ready', 'partial_text', 'archived_text'):
        if not re.fullmatch(r'[a-f0-9]{64}', digest):
            raise ValueError(f'{sn}: missing digest')
        if status == 'archived_text':
            source = folder / 'source.txt'
            text = ' '.join(source.read_text(encoding='utf-8-sig').split())
        else:
            source = folder / 'store' / (digest + '.pdf')
        if inventory.sha256_file(source) != digest:
            raise ValueError(f'{sn}: source changed')
        if status != 'archived_text':
            pages, error = _read(folder, digest)
            if error or not pages or len(pages) != int(row['n_pages']):
                raise ValueError(f'{sn}: unreadable PDF or wrong page count')
            if pages != json.loads((folder / 'pages.json').read_text(encoding='utf-8')):
                raise ValueError(f'{sn}: page text changed')
    positives = 0
    for field in FIELDS:
        value, quote, page = (row[k].strip() for k in (field + '_reported', 'quote_' + field, 'page_' + field))
        prefix = f'{sn} {field}'
        if value not in ('Y', 'partial', 'N', ''):
            raise ValueError(f'{prefix}: invalid status')
        if value == 'N' and (row['whole_document_read'] != 'Y' or status not in ('ready', 'archived_text')):
            raise ValueError(f'{prefix}: N without complete reading')
        if not value and not (row['review_reason'] or (status != 'archived_text' and row['reason'])):
            raise ValueError(f'{prefix}: unexplained blank')
        if value in ('Y', 'partial'):
            if not quote or len(quote.split()) > 40 or not re.search(r'[1-9]', page):
                raise ValueError(f'{prefix}: missing page or invalid quote length')
            if pages:
                if not page.isdecimal() or not 1 <= int(page) <= len(pages):
                    raise ValueError(f'{prefix}: invalid PDF page')
                text = ' '.join(pages[int(page)-1].split())
            if ' '.join(quote.split()) not in text:
                raise ValueError(f'{prefix}: quote absent from source')
            positives += 1
        elif quote or page:
            raise ValueError(f'{prefix}: stray evidence')
    return positives


def audit(path: Path, directory: Path, seed: int) -> dict[str, object]:
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    ids = [r['submission_number'] for r in rows]
    if len(set(ids)) != len(rows):
        raise ValueError('duplicate submission')
    counts = {r['submission_number']: check(r, directory) for r in rows}
    sample = random.Random(seed).sample(ids, math.ceil(len(ids)/10))
    return dict(submissions=len(rows), positives=sum(counts.values()), seed=seed,
                reopen=sample, sample_positives=sum(counts[sn] for sn in sample))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reviews', type=Path)
    parser.add_argument('documents', type=Path)
    parser.add_argument('--seed', required=True, type=int)
    args = parser.parse_args()
    print(json.dumps(audit(args.reviews, args.documents, args.seed), indent=2))
