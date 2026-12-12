"""The PDF fetch stays on FDA's document host and logs every request. No live traffic."""
from __future__ import annotations

import csv
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import requests

from devices import acquire
from scripts import fda_ai_documents as docs
from scripts import fda_ai_pdf_fetch as fetch
from tests.devices.test_fda_ai_documents import Offline


@pytest.fixture(autouse=True)
def no_delays(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(docs, '_THROTTLE', acquire.Throttle(0, sleep=lambda _: None))


def test_session_refuses_other_hosts_before_sending(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []

    def record(self: requests.Session, method: str, url: str, *args: Any, **kwargs: Any) -> str:
        sent.append(url)
        return 'sent'

    monkeypatch.setattr(requests.Session, 'request', record)
    session = fetch.OneHost()
    for url in ('https://api.fda.gov/device/510k.json', 'http://www.accessdata.fda.gov/cdrh_docs/pdf25/K253716.pdf',
                'https://www.accessdata.fda.gov.example.com/x.pdf', 'https://www.fda.gov/media/1/download'):
        with pytest.raises(ValueError, match='refused'):
            session.get(url)
    assert session.get('https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253716.pdf') == 'sent'
    assert sent == ['https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253716.pdf']


def test_manifest_records_release_page_and_selected_summary(tmp_path: Path) -> None:
    session = Offline('K990001')
    manifest, status = fetch.run({'K990001': ['increment95']}, tmp_path, session)
    assert [r['kind'] for r in manifest] == ['release_page', 'document']
    page, document = manifest
    assert page['url'] == 'https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID=K990001'
    assert page['sha256'] == hashlib.sha256(session.release).hexdigest() and page['http_status'] == 200
    assert document['selected'] == 'Y' and document['outcome'] == 'retrieved'
    assert document['url'] == session.pdf_url and document['http_status'] == 200
    stored = tmp_path / document['stored_as']
    assert hashlib.sha256(stored.read_bytes()).hexdigest() == document['sha256'] == status[0]['sha256']
    assert document['bytes'] == len(session.body)
    for row in manifest:
        assert datetime.fromisoformat(row['downloaded_at']).utcoffset().total_seconds() == 0
    assert status == [dict(submission_number='K990001', lists='increment95', document_status='ready',
                           document_type=status[0]['document_type'], document_url=session.pdf_url,
                           sha256=document['sha256'], n_pages=3, reason='')]


def test_missing_summary_is_reported_not_raised(tmp_path: Path) -> None:
    manifest, status = fetch.run({'K990001': ['pdf_sample20']}, tmp_path, Offline('K990001', body=b''))
    assert status[0]['document_status'] == 'unavailable' and '404' in status[0]['reason']
    documents = [r for r in manifest if r['kind'] == 'document']
    assert documents and all(r['outcome'] == 'not_found' and not r['selected'] and not r['sha256']
                             for r in documents)


def test_logged_request_outside_host_stops(tmp_path: Path) -> None:
    folder = tmp_path / 'K990001'
    acquire.Manifest(folder / 'manifest.jsonl').append(dict(
        document_id='doc:K990001:x', url='https://example.com/K990001.pdf', official_label=None,
        discovery='url_pattern', retrieved_at=acquire.now(), http_status=404, outcome='not_found',
        bytes=None, sha256=None))
    result = dict(document_url='', sha256='')
    with pytest.raises(ValueError, match='outside'):
        fetch.manifest_rows('K990001', ['increment95'], result, folder, tmp_path)


def test_lists_merge_and_validate(tmp_path: Path) -> None:
    def table(name: str, numbers: list[str]) -> Path:
        path = tmp_path / name
        with path.open('w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['submission_number', 'field'])
            writer.writerows([n, 'sex'] for n in numbers)
        return path

    ids = fetch.read_ids({'a': table('a.csv', ['K990001', 'DEN990002']),
                          'b': table('b.csv', ['K990001', 'K990001', 'P990003/S002'])})
    assert ids == {'K990001': ['a', 'b'], 'DEN990002': ['a'], 'P990003/S002': ['b']}
    with pytest.raises(ValueError, match='invalid'):
        fetch.read_ids({'c': table('c.csv', ['K99001'])})


def test_committed_lists_name_115_submissions() -> None:
    ids = fetch.read_ids(fetch.LISTS)
    assert len(ids) == 115
    assert sum(lists == ['increment95'] for lists in ids.values()) == 95
    assert sum(lists == ['pdf_sample20'] for lists in ids.values()) == 20
