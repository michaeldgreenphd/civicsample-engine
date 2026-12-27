"""List, review queue, and evidence checks on saved examples, with no network."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import pytest
import requests

from devices import acquire
from scripts import fda_ai_update as update
from scripts.check_fda_ai_reviews import audit, check

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures' / 'fda_ai'


class Local(requests.Session):
    def get(self, url: str, **kwargs: Any) -> requests.Response:
        names = {update.LIST_PAGE: 'list.html', 'https://www.fda.gov/media/2/download?attachment': 'list.csv'}
        response = requests.Response()
        response.status_code = 200
        response._content = (FIXTURES / names[url]).read_bytes()
        return response


def inputs(out: Path) -> argparse.Namespace:
    return argparse.Namespace(out=out, baseline=FIXTURES / 'existing.csv', snapshot=None, limit=2,
                              completed=[], sample_existing=0, seed=None, queue_only=True, texts=None, text_base_url='')


def read(path: Path) -> list[dict[str, str]]:
    with path.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def test_list_to_queue_and_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(acquire, 'now', lambda: '2026-12-11T12:00:00+00:00')
    args = inputs(tmp_path)
    result = update.run(args, Local())
    assert 'downloaded_2026-12-11_updated_2026-09-04' in result.parent.name
    meta = json.loads((result / 'run.json').read_text())
    assert (meta['source_rows'], meta['unique'], meta['missing']) == (5, 4, 3)
    assert meta['absent_from_current'] == ['P990003']
    assert (result / 'list.csv').read_bytes() == (FIXTURES / 'list.csv').read_bytes()
    assert [r['submission_number'] for r in read(result / 'queue.csv')] == ['DEN990002', 'K990001', 'P990003/S002']
    assert read(result / 'remaining.csv')[0]['decision_date'] == '2026-05-31'
    assert len(read(result / 'review_template.csv')) == 2
    args.seed, args.sample_existing = 5, 2
    args.completed = [result / 'review_template.csv']
    with pytest.raises(ValueError, match='approved'):
        update.run(args, Local())
    ledger = tmp_path / 'approved.csv'
    ledger.write_text('submission_number\nK990001\nDEN990002\n')
    args.completed = [ledger]
    again = update.run(args, Local())
    assert len(read(again / 'review_template.csv')) == 1
    assert {r['submission_number'] for r in read(again / 'existing_template.csv')} == {'P990003', 'K990011'}
    assert [r['submission_number'] for r in read(again / 'queue.csv')] == ['P990003/S002']


@pytest.mark.parametrize('old,new', [
    ('K990001', 'K999'), ('5/31/26', '2/30/26'), ('Panel (Lead)', 'Other'),
    ('A,Neurology', 'A,Extra,Neurology'), ('A,Neurology', 'A,'),
    ('den990002', 'K990001'),
])
def test_bad_inventory_fails_closed(tmp_path: Path, old: str, new: str) -> None:
    file = tmp_path / 'invalid.csv'
    file.write_text((FIXTURES / 'list.csv').read_text().replace(old, new))
    with pytest.raises(ValueError):
        update.read_list(file)


@pytest.mark.parametrize('html', [
    '<a href="/x.csv">CSV</a> decision 2026-06-30',
    '<a href="https://nonfda.invalid/x.csv">CSV</a> Last updated 1/1/2026',
    'Last updated 1/1/2026 <a href="/x.csv">CSV</a> Last updated 2/2/2026',
    'Last updated 1/1/2026 <a href="/x.csv">CSV</a> <a href="/y.csv">CSV</a>',
])
def test_ambiguous_or_untrusted_page(html: str) -> None:
    parser = update.ListPage()
    parser.feed(html)
    with pytest.raises(ValueError):
        parser.source()


def test_transcript_review(tmp_path: Path) -> None:
    args = inputs(tmp_path)
    args.texts = tmp_path
    fixture = json.loads((FIXTURES / 'documents.json').read_text())['K990001']['pages']
    (tmp_path / 'K990001.txt').write_text('\n'.join(fixture))
    directory = update.run(args, Local())
    docs = directory / 'documents'
    reviews = read(directory / 'review_template.csv')
    assert reviews[0]['document_status'] == 'unavailable'
    assert reviews[1]['sex_reported'] == ''
    reviews[1].update(review_reason='other fields pending', sex_reported='partial', page_sex='summary 3', quote_sex='10 male, 10 female')
    reviewed = tmp_path / 'reviewed.csv'
    update.write_csv(reviewed, reviews, update.COLUMNS)
    assert audit(reviewed, docs, 42)['positives'] == 1
    assert len(audit(reviewed, docs, 42)['reopen']) == 1
    (tmp_path / 'K990001.txt').write_text('Re: K990011. Predicate K990001.')
    assert update.transcript('K990001', tmp_path, docs, '')['document_status'] == 'needs_review'
    with pytest.raises(ValueError, match='source changed'):
        check(reviews[1], docs)
