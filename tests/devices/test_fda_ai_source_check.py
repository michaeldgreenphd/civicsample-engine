"""Independently reproduce the original finding sample and count reconciliation."""
from __future__ import annotations

import csv
import random
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from scripts import fda_ai_source_check as check


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def test_sample_draw() -> None:
    frame = [(r['submission_number'], f, r[f + '_reported'], r['quote_' + f], r['page_' + f])
             for r in rows(check.ORIGINAL) for f in ('sex', 'race', 'ethnicity', 'age')
             if r[f + '_reported'] in ('Y', 'partial')]
    assert Counter(r[2] for r in frame) == {'Y': 92, 'partial': 78}
    sample = rows(check.DOCS / 'original_pdf_sample.csv')
    assert [(r['submission_number'], r['field'], r['rating'], r['archived_quote'], r['archived_page'])
            for r in sample] == random.Random(20261212).sample(frame, 20)
    for r, expected in zip(sample, check.draw(), strict=True):
        assert all(r[k] == v for k, v in expected.items())
        assert urlsplit(r['candidate_pdf_url']).netloc == 'www.accessdata.fda.gov'
        assert r['result'] in ('', 'match', 'page differs', 'quote differs', 'not found')
        if r['result'] in ('match', 'page differs', 'quote differs'):
            assert len(r['original_pdf_sha256']) == 64 and int(r['pdf_page']) >= 1
        if r['result'] == 'quote differs':
            assert r['corrected_quote'] and len(r['corrected_quote'].split()) <= 40


def test_disagreement_partition() -> None:
    directory = check.DOCS / 'agreement'
    diffs = rows(directory / 'disagreements.csv')
    assert len({(r['submission_number'], r['field']) for r in diffs}) == 27
    assert all(r['stored'] != r['blind'] for r in diffs)
    counts = Counter((r['field'], 'unassessed' in (r['stored'], r['blind'])) for r in diffs)
    assert [counts[f, False] for f in check.FIELDS] == [3, 0, 2, 2]
    assert [counts[f, True] for f in check.FIELDS] == [4, 5, 6, 5]
    graded = [r for r in rows(directory / 'agreement.csv') if r['labels'] == 'graded']
    assert sum(int(r['pairs']) for r in graded) == 524
    assert sum(int(r['agree']) for r in graded) == 517
    assert sum(int(r['both_unassessed']) for r in graded) == 56


def test_older_or_equal_date_stops_before_diff() -> None:
    fixture = check.ROOT / 'tests/fixtures/fda_ai/list.csv'
    for as_of in (date(2026, 8, 31), date(2026, 9, 4)):
        result = check.compare(fixture, as_of)
        assert result['status'] == 'not newer' and 'missing_count' not in result


def test_distinguish_returns_from_new_reviews(tmp_path: Path) -> None:
    # Reconstruct a synthetic later snapshot, return both March-only IDs,
    # remove a reviewed supplement, omit one March ID and add a new submission.
    march = rows(check.BASELINE)
    extra = rows(check.EXPANDED)
    dropped = next(r['submission_number'] for r in extra if '/S' in r['submission_number'])
    omitted = march[0]['Submission Number']
    new = {**march[0], 'Submission Number': 'K999990'}
    snapshot = tmp_path / 'example.csv'
    with snapshot.open('w', encoding='utf-8', newline='') as output:
        writer = csv.DictWriter(output, list(march[0]), extrasaction='ignore')
        writer.writeheader()
        writer.writerows(r for r in march + extra + [new] if r['Submission Number'] not in {dropped, omitted})
    result = check.compare(snapshot, date(2026, 9, 5))
    assert result['new_to_list'] == ['DEN200030', 'K243042', 'K999990']
    assert result['dropped_from_list'] == sorted([dropped, omitted])
    assert result['no_longer_listed_from_186'] == [dropped]
    assert [r['submission_number'] for r in result['new_to_review']] == ['K999990']
    assert result['missing_count'] == result['previous_missing_count'] == 186
