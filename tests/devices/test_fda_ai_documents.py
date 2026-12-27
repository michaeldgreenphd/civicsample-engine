"""Offline release pages and synthetic PDFs only. No live FDA traffic."""
from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
import requests
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from devices import acquire
from scripts import fda_ai_documents as docs, fda_ai_update as update
from scripts.check_fda_ai_reviews import check

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures' / 'fda_ai'
SAMPLES = json.loads((FIXTURES / 'documents.json').read_text())


def _pdf(pages: list[str]) -> bytes:
    """Turn the fixture strings into actual text layers so the isolated worker runs."""
    pdf = PdfWriter()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                             NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    for text in pages:
        page = pdf.add_blank_page(612, 792)
        if text:
            page[NameObject('/Resources')] = DictionaryObject({
                NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
            stream = DecodedStreamObject()
            stream.set_data(f'BT /F1 10 Tf 15 700 Td <{text.encode().hex()}> Tj ET'.encode())
            page[NameObject('/Contents')] = stream
    result = io.BytesIO()
    pdf.write(result)
    return result.getvalue()


class Offline(requests.Session):
    def __init__(self, number: str, **overrides: Any) -> None:
        super().__init__()
        sample = {**SAMPLES[number], **overrides}
        self.url, self.params = acquire.database_page_url(number)
        self.release = sample['release'].encode()
        self.pdf_url = f"{acquire.CDRH_DOCS}/{sample['pdf']}"
        self.body = overrides.get('body', _pdf(sample['pages']))
        self.calls: list[str] = []

    def get(self, url: str, **kwargs: Any) -> requests.Response:
        self.calls.append(url)
        if url == self.url:
            assert kwargs['params'] == self.params
            body = self.release
        else:
            assert url in {self.pdf_url, self.pdf_url.replace('/pdf/', '/reviews/'),
                           f'{acquire.CDRH_DOCS}/reviews/DEN990002.pdf'}
            body = self.body if url == self.pdf_url else b''
        response = requests.Response()
        response.status_code = 200 if body else 404
        response._content = body
        response._content_consumed = True
        return response


@pytest.fixture(autouse=True)
def no_delays(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(docs, '_THROTTLE', acquire.Throttle(0, sleep=lambda _: None))


@pytest.mark.parametrize('number', SAMPLES)
def test_release_to_summary_and_repeat(tmp_path: Path, number: str) -> None:
    session = Offline(number)
    folder = tmp_path / number.replace('/', '_')
    result = docs.collect(session, number, tmp_path)
    assert result['document_status'] == 'ready'
    assert result['document_url'] == session.pdf_url
    assert result['n_pages'] == len(SAMPLES[number]['pages'])
    stored = folder / 'store' / (result['sha256'] + '.pdf')
    assert stored.read_bytes() == session.body
    assert json.loads((folder / 'pages.json').read_text()) == SAMPLES[number]['pages']
    assert json.loads((folder / 'hits.json').read_text()) == docs.locate(SAMPLES[number]['pages'])
    assert docs.collect(session, number, tmp_path) == result
    assert session.calls == [session.url, session.pdf_url]


def test_locator_keeps_each_hit_and_page_but_not_substrings() -> None:
    pages = SAMPLES['K990001']['pages'] + ['image dosage opposite', 'Gender\nGENDER']
    hits = docs.locate(pages)
    assert [(h['keyword'], h['page']) for h in hits] == [
        ('retrospective', 2), ('hospital', 2), ('age', 2), ('years', 2),
        ('sex', 3), ('male', 3), ('female', 3), ('race', 3), ('black', 3), ('asian', 3), ('white', 3),
        ('hispanic', 3), ('ethnic', 3), ('country', 3), ('site', 3), ('prospective', 3),
        ('gender', 5), ('gender', 5)]
    assert hits[-1]['context'] == 'Gender GENDER' and hits[-1]['match'] == 'GENDER'
    assert 'Predicate K980111' in hits[0]['context']


@pytest.mark.parametrize('options, state, reason', [
    ({'release': SAMPLES['K990001']['release'].replace('K990001', 'K990010')},
     'needs_review', 'release page'),
    ({'pages': ['510(k) Summary for K990010. Predicate K990001.']}, 'needs_review', 'number'),
    ({'pages': ['Re: K990001. 510(k) Statement.']}, 'needs_review', 'Statement'),
    ({'pages': ['510(k) Summary K990001. One clinical study.', '']}, 'partial_text', 'pages 2'),
    ({'pages': ['']}, 'needs_review', 'no readable'),
    ({'body': b'%PDF-1.4 broken file'}, 'needs_review', 'parsed'),
    ({'body': b'<html>access denied</html>'}, 'unavailable', 'not_a_pdf'),
    ({'body': b''}, 'unavailable', '404'),
])
def test_incomplete_documents(tmp_path: Path, options: dict[str, Any], state: str, reason: str) -> None:
    result = docs.collect(Offline('K990001', **options), 'K990001', tmp_path)
    assert result['document_status'] == state
    assert reason in result['reason']


def test_de_novo_fallback_is_not_a_granting_letter(tmp_path: Path) -> None:
    session = Offline('DEN990002', release='', pages=['Re: DEN990002. Review of your De Novo request.'])
    result = docs.collect(session, 'DEN990002', tmp_path)
    assert result['document_status'] == 'needs_review'
    assert result['document_type'] == 'de_novo_granting_letter'


def test_supplement_does_not_take_original_pma(tmp_path: Path) -> None:
    session = Offline('P990003/S002', pages=SAMPLES['P990003']['pages'])
    result = docs.collect(session, 'P990003/S002', tmp_path)
    assert result['document_status'] == 'needs_review'
    assert 'number' in result['reason']


def test_de_novo_alternate_number_needs_confirmation(tmp_path: Path) -> None:
    sn = 'DEN990002'
    session = Offline(sn)
    session.release = session.release.replace(b'reviews/DEN990002.pdf', b'reviews/K990003.pdf')
    session.pdf_url = session.pdf_url.replace(sn, 'K990003')
    # No matching PDF under the newer ID.
    result = docs.collect(session, sn, tmp_path)
    assert result['document_status'] == 'needs_review'
    assert result['document_url'] == session.pdf_url


def test_pdf_review_gate(tmp_path: Path) -> None:
    sn = 'K990001'
    result = docs.collect(Offline(sn), sn, tmp_path)
    digest = result['sha256']
    row = dict.fromkeys(update.COLUMNS, '')
    row.update(submission_number=sn, document_status='ready', sha256=digest, n_pages='3',
               whole_document_read='Y', sex_reported='Y', page_sex='3', quote_sex='10 male, 10 female',
               race_reported='N', ethnicity_reported='N', age_reported='N')
    row['Submission Number'] = sn
    assert check(row, tmp_path) == 1
    for override in (dict(page_sex='2'), dict(page_sex=''), dict(whole_document_read=''),
                     dict(document_status='partial_text'), dict(quote_sex='a ' * 41),
                     dict(sex_reported='partial', quote_sex=''), dict(quote_sex='10 Male, 10 Female')):
        with pytest.raises(ValueError):
            check({**row, **override}, tmp_path)
    update.write_json(tmp_path / sn / 'pages.json', ['changed'] * 3)
    with pytest.raises(ValueError, match='page text changed'):
        check(row, tmp_path)


def test_old_scan_predicate_before_letter() -> None:
    text = 'Predicate K980001.\nRe: K990001\nDevice'
    assert docs.names_submission(text, 'K990001')
    assert not docs.names_submission(text, 'K980001')
