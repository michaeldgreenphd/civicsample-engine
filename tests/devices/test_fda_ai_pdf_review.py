"""The PDF review of the 95 additions: checker gate, review validation and committed outputs.

Synthetic PDFs and committed files only. The private PDFs under data/fda_pdfs/ are
not needed; their digests are pinned through the committed manifest.
"""
from __future__ import annotations

import csv
import json
import math
import random
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests

from devices import acquire
from scripts import fda_ai_documents as docs
from scripts import fda_ai_pdf_review as review
from scripts import fda_ai_update as update
from scripts.check_fda_ai_reviews import check
from tests.devices.test_fda_ai_documents import Offline

PAGES = ['510(k) Summary K990001. Clinical validation with 120 patients.', '',
         'Results: sensitivity 0.91 for the 120 patients, 61 female and 59 male.']


@pytest.fixture(autouse=True)
def no_delays(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(docs, '_THROTTLE', acquire.Throttle(0, sleep=lambda _: None))


def reviewed(tmp_path: Path, **values: str) -> dict[str, str]:
    """A row for a 510(k) whose page 2 has no text layer, rated N on every field."""
    result = docs.collect(Offline('K990001', pages=PAGES), 'K990001', tmp_path)
    assert result['document_status'] == 'partial_text' and result['reason'] == 'check unread PDF pages 2'
    row = dict.fromkeys(review.COLUMNS, '')
    row.update({k: str(v) for k, v in result.items() if k in row}, submission_number='K990001',
               whole_document_read='Y', sex_reported='N', race_reported='N', ethnicity_reported='N',
               age_reported='N')
    row['Submission Number'] = 'K990001'
    row.update(values)
    return row


def test_negative_on_partial_text_needs_every_image_page(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match='N without complete reading'):
        check(reviewed(tmp_path), tmp_path)
    assert check(reviewed(tmp_path, pages_read_as_images='2: Indications for Use form'), tmp_path) == 0
    row = reviewed(tmp_path, pages_read_as_images='2: Indications for Use form', sex_reported='Y',
                   quote_sex='61 female and 59 male', page_sex='3')
    assert check(row, tmp_path) == 1
    for listed, message in [('2: form; 3: results', 'has a text layer'), ('2 Indications', "PAGE: what it shows"),
                            ('2: form; 2: again', 'twice'), ('2:', "PAGE: what it shows")]:
        with pytest.raises(ValueError, match=message):
            check(reviewed(tmp_path, pages_read_as_images=listed), tmp_path)
    # A finding seen only on the image page cannot be quoted from it.
    with pytest.raises(ValueError, match='quote absent'):
        check(reviewed(tmp_path, pages_read_as_images='2: table', sex_reported='Y', quote_sex='61 female',
                       page_sex='2'), tmp_path)
    # Without the column, as in every earlier review file, the gate is unchanged.
    row = reviewed(tmp_path)
    del row['pages_read_as_images']
    with pytest.raises(ValueError, match='N without complete reading'):
        check(row, tmp_path)


def test_image_pages_cannot_be_claimed_on_a_text_document(tmp_path: Path) -> None:
    result = docs.collect(Offline('K990001'), 'K990001', tmp_path)
    row = reviewed(tmp_path / 'other')
    row.update({k: str(v) for k, v in result.items() if k in row}, pages_read_as_images='')
    assert result['document_status'] == 'ready' and check(row, tmp_path) == 0
    with pytest.raises(ValueError, match='has a text layer'):
        check({**row, 'pages_read_as_images': '1: cover'}, tmp_path)


def frozen_and_status() -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    frozen = review.study.read(review.dec.INCREMENT)
    status = {sn: dict(submission_number=sn, document_status='ready', document_type='510k_summary',
                       document_url=f'https://www.accessdata.fda.gov/cdrh_docs/pdf26/{sn}.pdf',
                       sha256='a' * 64, n_pages='9') for sn in frozen}
    return frozen, status


def synthetic(frozen: dict[str, dict[str, str]], status: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    rows = {}
    for sn, row in frozen.items():
        new = {k: row.get(k, '') for k in review.COLUMNS}
        new.update({k: status[sn][k] for k in review.DOCUMENT}, whole_document_read='Y', review_reason='',
                   reason='', sex_reported='Y', quote_sex='61 female and 59 male', page_sex='7',
                   race_reported='N', ethnicity_reported='N', age_reported='N')
        rows[sn] = new
    return rows


@pytest.mark.parametrize('change, message', [
    (lambda r: r.update(quote_sex=''), 'quote'),
    (lambda r: r.update(quote_sex='word ' * 41), 'quote'),
    (lambda r: r.update(page_sex='summary 7'), 'PDF page'),
    (lambda r: r.update(race_reported='Yes'), 'invalid rating'),
    (lambda r: r.update(whole_document_read=''), 'complete reading'),
    (lambda r: r.update(race_reported='', review_reason=''), 'review_reason'),
    (lambda r: r.update(quote_race='White 20', page_race='7'), 'without a positive'),
    (lambda r: r.update(sha256='b' * 64), 'fetch status'),
    (lambda r: r.update(Device='Another device'), 'list metadata'),
])
def test_review_validation(change: object, message: str) -> None:
    frozen, status = frozen_and_status()
    rows = synthetic(frozen, status)
    review.validate(rows, frozen, status)
    change(rows[next(iter(rows))])  # type: ignore[operator]
    with pytest.raises(ValueError, match=message):
        review.validate(rows, frozen, status)


def test_review_must_keep_queue_order_and_readable_documents() -> None:
    frozen, status = frozen_and_status()
    rows = synthetic(frozen, status)
    with pytest.raises(ValueError, match='order'):
        review.validate(dict(reversed(list(rows.items()))), frozen, status)
    first = next(iter(rows))
    status[first]['document_status'] = rows[first]['document_status'] = 'unavailable'
    with pytest.raises(ValueError, match='readable PDF'):
        review.validate(rows, frozen, status)


def test_decision_dates_flag_older_devices_and_letter_disagreements() -> None:
    frozen, _ = frozen_and_status()
    letters = {sn: dict(submission_number=sn, decision_date=r['decision_date'], letter_date=r['decision_date'])
               for sn, r in frozen.items()}
    summary = review.decision_dates(frozen, letters)
    assert summary['decided_on_or_before_september_list'] == [] and summary['letter_differs_from_list'] == []
    first = next(iter(frozen))
    older = {**frozen, first: {**frozen[first], 'decision_date': review.SEPTEMBER_LATEST.isoformat()}}
    letters[first]['letter_date'] = '2026-01-02'
    summary = review.decision_dates(older, letters)
    assert summary['decided_on_or_before_september_list'] == [first]
    assert summary['letter_differs_from_list'] == [first]
    with pytest.raises(ValueError, match='cover the 95'):
        review.decision_dates(frozen, dict(list(letters.items())[1:]))


def test_change_pairs_each_estimate() -> None:
    frozen = review.study.read(review.dec.INCREMENT)
    before = review.dec.comparisons(frozen)
    paired = review.change(before, before)
    assert len(paired) == 32
    assert all(r['before_gap_pp'] == r['after_gap_pp'] and r['before_new_n'] == r['after_new_n'] for r in paired)


def table(path: Path) -> list[dict[str, str]]:
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def test_manifest_stays_on_fda_host_and_pins_each_summary() -> None:
    manifest = table(review.study.DATA / 'fda_source/pdf_manifest_20261212.csv')
    status = {r['submission_number']: r for r in table(review.STATUS)}
    assert len(status) == 115
    assert all(urlsplit(r['url']).scheme == 'https' and urlsplit(r['url']).netloc == 'www.accessdata.fda.gov'
               for r in manifest)
    pages = [r for r in manifest if r['kind'] == 'release_page']
    assert sorted(r['submission_number'] for r in pages) == sorted(status)
    assert all(r['http_status'] == '200' and len(r['sha256']) == 64 for r in pages)
    selected = {r['submission_number']: r for r in manifest if r['selected'] == 'Y'}
    assert len(selected) == len([r for r in manifest if r['selected'] == 'Y']) == 114
    for sn, s in status.items():
        if sn == 'K260980':  # FDA lists a 510(k) Statement only
            assert sn not in selected and s['document_status'] == 'unavailable'
            continue
        row = selected[sn]
        assert (row['url'], row['sha256']) == (s['document_url'], s['sha256']) and row['outcome'] == 'retrieved'
        assert row['stored_as'] == f"{sn}/store/{s['sha256']}.pdf"
    for row in manifest:
        assert date.fromisoformat(row['downloaded_at'][:10]) == date(2026, 12, 12)
        assert row['downloaded_at'].endswith('+00:00')
    lists = {r['submission_number']: r['lists'] for r in table(review.STATUS)}
    assert sorted(lists.values()).count('increment95') == 95 and sorted(lists.values()).count('pdf_sample20') == 20


def test_original_pdf_check() -> None:
    sample = table(review.study.DOCS / 'original_pdf_sample.csv')
    checked = table(review.OUT / 'original_pdf_check.csv')
    keys = ('submission_number', 'field', 'rating', 'archived_quote', 'archived_page', 'candidate_pdf_url')
    assert [tuple(r[k] for k in keys) for r in checked] == [tuple(r[k] for k in keys) for r in sample]
    assert all(not r['result'] for r in sample)  # the drawn sample itself is left as it was
    status = {r['submission_number']: r for r in table(review.STATUS)}
    for r in checked:
        s = status[r['submission_number']]
        assert r['result'] in ('match', 'page differs', 'quote differs', 'not found')
        assert r['original_pdf_sha256'] == s['sha256'] and r['candidate_pdf_url'] == s['document_url']
        assert 1 <= int(r['pdf_page']) <= int(s['n_pages']) and r['printed_page'] and r['note']
        assert bool(r['corrected_quote']) == (r['result'] == 'quote differs')
        assert len(r['corrected_quote'].split()) <= 40
    assert [(r['submission_number'], r['field'], r['result'], r['pdf_page'], r['printed_page'])
            for r in checked if r['result'] != 'match'] == [('DEN250014', 'race', 'quote differs', '9', 'Page 9')]
    extra = table(review.OUT / 'additional_corrections.csv')
    assert [(r['field'], r['result'], r['pdf_page']) for r in extra] == [
        ('sex', 'page differs', '9'), ('ethnicity', 'quote differs', '9'), ('age', 'page differs', '8')]


def test_committed_review_follows_the_rules_and_logs_every_change() -> None:
    frozen = review.study.read(review.dec.INCREMENT)
    rows = review.study.read(review.REVIEW)
    review.validate(rows, frozen, review.study.read(review.STATUS))
    for change in table(review.OUT / 'coordinator_changes.csv'):
        row = rows[change['submission_number']]
        assert row[change['field'] + '_reported'] == change['final_rating'] != change['reader_rating']
        assert change['reason'].split(':')[0] in ('Single source heading', 'Coverage', 'Cohorts')
    # The documented tenth to reopen: seed 20261211 on the review's row order.
    ids = list(rows)
    rechecked = [r['submission_number'] for r in table(review.OUT / 'recheck.csv')]
    assert rechecked == random.Random(20261211).sample(ids, math.ceil(len(ids) / 10))


def test_outputs_reproduce_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError('unexpected network request')

    monkeypatch.setattr(requests.Session, 'request', no_network)
    review.generate(tmp_path, tmp_path, figures=False)
    for name in ('comparisons.csv', 'change.csv', 'totals.csv', 'unassessed.csv', 'decision_dates.json', 'rates.csv'):
        assert (tmp_path / name).read_bytes() == (review.OUT / name).read_bytes(), name
    assert (tmp_path / review.COMBINED).read_bytes() == (review.study.DATA / review.COMBINED).read_bytes()


def test_281_totals_and_gaps() -> None:
    totals = {(r['group'], r['field']): r for r in table(review.OUT / 'totals.csv')}
    assert [tuple(totals['increment95', f][k] for k in ('Y', 'partial', 'N', 'blank')) for f in update.FIELDS] == [
        ('18', '19', '51', '7'), ('8', '6', '77', '4'), ('8', '7', '76', '4'), ('25', '21', '43', '6')]
    rows = table(review.OUT / 'comparisons.csv')
    assert len(rows) == 32
    for r in rows:
        assert r['new_n'] == '281' if r['denominator'] == 'all' else int(r['new_n']) < 281
        if r['definition'] == 'any':
            # With the 95 read, no any-disclosure interval includes zero in either coding.
            assert float(r['low_pp']) > 0, (r['coding'], r['field'], r['denominator'])
    blind_any = [(r['new_reported'], r['new_n']) for r in rows
                 if r['coding'] == 'blind' and r['definition'] == 'any' and r['denominator'] == 'assessed']
    assert blind_any == [('107', '247'), ('48', '246'), ('46', '247'), ('126', '248')]
    dates = json.loads((review.OUT / 'decision_dates.json').read_text())
    assert dates['decided_on_or_before_september_list'] == [] and dates['by_month'] == {
        '2026-07': 37, '2026-08': 24, '2026-09': 34}
    assert dates['letter_dates_read'] == 93 and dates['letter_differs_from_list'] == ['K253794']
    unassessed = {r['submission_number']: r['category'] for r in table(review.OUT / 'unassessed.csv')}
    assert unassessed == {'K262127': 'unreadable', 'K262452': 'unreadable', 'K260567': 'unreadable',
                          'K260852': 'out of scope', 'K260980': 'no summary document', 'K260382': 'other',
                          'K260192': 'unreadable'}
