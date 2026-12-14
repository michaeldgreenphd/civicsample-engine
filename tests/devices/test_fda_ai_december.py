"""Reconcile the original attachment and reproduce the December estimates offline."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest
import requests

from scripts import fda_ai_december as dec


def test_digest_precedes_parsing_and_writes(tmp_path: Path) -> None:
    bad = tmp_path / 'altered.csv'
    bad.write_bytes(b'not a CSV')
    cache = tmp_path / 'replay'
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        dec.queue(bad, cache)
    assert not cache.exists()


def test_snapshot_queue_and_missing_date(tmp_path: Path) -> None:
    raw = dec.SNAPSHOT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == '3fc7963e003a2fffaa27d23282fb757fb22d773c1cef3bd1b74b568ab5109f1e'
    with dec.SNAPSHOT.open(encoding='utf-8-sig', newline='') as f:
        records = list(csv.DictReader(f))
    assert len(records) == len({r['Submission Number'] for r in records}) == 1709
    queue = dec.queue(dec.SNAPSHOT, tmp_path)
    meta = json.loads(next(tmp_path.glob('*/queue/run.json')).read_text())
    assert meta['last_updated'] is None and meta['downloaded_on'] == '2026-12-11'
    assert meta['missing'] == len(queue) == 281 and not meta['duplicates']
    assert list(queue) == list(dec.study.read(dec.INCREMENT)) + list(dec.study.read(dec.source.EXPANDED))


def test_no_inferred_negatives_or_evidence() -> None:
    extra = dec.study.read(dec.INCREMENT)
    assert len(extra) == 95
    for r in extra.values():
        assert r['document_status'] in ('unavailable', 'not_requested')
        assert r['reason'] and r['review_reason'] and not r['whole_document_read']
        assert not any(r[k] for k in ('validation_n', 'sha256', 'document_url', 'n_pages'))
        for f in dec.update.FIELDS:
            assert not any((r[f + '_reported'], r['quote_' + f], r['page_' + f]))
    combined = (dec.study.DATA / dec.COMBINED).read_bytes()
    assert combined == dec.INCREMENT.read_bytes() + dec.source.EXPANDED.read_bytes().split(b'\n', 1)[1]


def test_offline_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError('unexpected network request')

    monkeypatch.setattr(requests.Session, 'request', no_network)
    dec.generate(tmp_path, tmp_path, figures=False)
    for name in ('list_changes.json', 'rates.csv', 'comparisons.csv', dec.COMBINED):
        directory = dec.study.DATA if name == dec.COMBINED else dec.OUT
        assert (tmp_path / name).read_bytes() == (directory / name).read_bytes()
    audit = json.loads((tmp_path / 'list_changes.json').read_text())
    assert audit['earliest_decision'] == '1995-09-29' and audit['latest_decision'] == '2026-09-30'
    assert audit['previous_missing_count'] == 186
    assert audit['dropped_from_list'] == audit['no_longer_listed_from_186'] == []
    assert set(audit['new_to_list']) == set(dec.study.read(dec.INCREMENT))
    assert audit['added_by_month'] == {'2026-07': 37, '2026-08': 24, '2026-09': 34}


def test_gaps_and_denominators() -> None:
    gaps = dec.comparisons(dec.study.read(dec.INCREMENT))
    assert len(gaps) == 32
    for row in gaps:
        if row['denominator'] == 'all':
            assert row['new_n'] == 281 and row['existing_n'] == 150
            assert row['low_pp'] < 0 < row['high_pp']
        elif row['definition'] == 'any':
            assert row['low_pp'] > 0
        elif row['coding'] == 'blind':
            assert (row['low_pp'] > 0) == (row['field'] == 'sex')
    assert [(r['new_reported'], r['new_n']) for r in gaps if r['coding'] == 'stored'
            and r['definition'] == 'any' and r['denominator'] == 'assessed'] == [
                (68, 155), (35, 155), (31, 155), (77, 156)]
