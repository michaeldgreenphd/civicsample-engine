"""Retrieve a submission's own FDA summary and index its text for a reader.

The cache is private working material. It contains unredacted source pages.
A hit, even on a readable page, never establishes a reporting status.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests

from devices import acquire, documents, inventory, pdftext

# Keep case and inflection in the match, group under the requested search term.
_TERMS = {
    'sex': 'sex(?:es)?', 'gender': 'genders?', 'male': 'males?', 'female': 'females?',
    'race': 'races?|racial', 'ethnic': 'ethnic(?:ity|ities)?', 'black': 'blacks?',
    'asian': 'asians?', 'hispanic': 'hispanics?', 'white': 'whites?', 'age': 'age[sd]?',
    'years': 'years?', 'site': 'sites?', 'hospital': 'hospitals?', 'country': 'countr(?:y|ies)',
    'retrospective': 'retrospective(?:ly)?', 'prospective': 'prospective(?:ly)?',
}
_HIT = re.compile(r'\b(?:' + '|'.join(f'(?P<{k}>{v})' for k, v in _TERMS.items()) + r')\b', re.I)
_NUMBER = re.compile(r'\b(?:(?:K|DEN)\s*\d{6}|P\s*\d{6}(?:\s*[/\-]?\s*S\s*\d{3})?)\b', re.I)
_THROTTLE = acquire.Throttle()  # shared across submissions, including retries


def locate(pages: list[str]) -> list[dict[str, Any]]:
    """One row per match, including repeats. Context never crosses a PDF page."""
    hits = []
    for page, text in enumerate(pages, 1):
        line = ' '.join(text.split())
        for match in _HIT.finditer(line):
            hits.append({'page': page, 'keyword': match.lastgroup, 'match': match.group(),
                         'context': line[max(0, match.start() - 140):match.end() + 140]})
    return hits


def _transport(session: requests.Session) -> acquire.Get:
    """Adapt the monthly session to acquire's bounded, throttled request interface."""
    def get(url: str, params: dict[str, Any] | None) -> acquire.Response:
        try:
            with session.get(url, params=params, timeout=90, stream=True, allow_redirects=False) as r:
                body = bytearray()
                for chunk in r.iter_content(65536):
                    body.extend(chunk)
                    if len(body) > acquire.MAX_DOCUMENT_BYTES:
                        return r.status_code, dict(r.headers), b'', 'too_large'
                return r.status_code, dict(r.headers), bytes(body), None
        except requests.RequestException as exc:
            return None, {}, b'', type(exc).__name__
    return get


def _candidate(sn: str, item: dict[str, Any]) -> bool:
    """Skip approval orders, labeling, statements and other submissions' files.

    FDA sometimes links an original SSED on a supplement's page. Match the
    complete ID in the filename too, including the supplement suffix.
    """
    path = inventory.pathway(sn)
    kind = documents.label_type(path, item['official_label'])
    if item['scope'] != 'this_submission' or (kind and not documents.DOCUMENT_TYPES[kind][1]):
        return False
    flat = sn.replace('/', '')
    filename = Path(urlsplit(item['url']).path).name.upper()
    if sn.startswith('P'):
        # Only older original PMAs bundled the SSED in a bare-number PDF.
        bundled = '/' not in sn and acquire.cdrh_docs_dir(sn) == 'pdf'
        return filename == flat + 'B.PDF' or (bundled and filename == flat + '.PDF')
    if sn.startswith('DEN'):
        # FDA sometimes files a De Novo review under the original K number.
        # Only its verified database page can establish that association.
        return kind == 'de_novo_decision_summary' and (
            filename == flat + '.PDF' or item['discovery'] == 'fda_database_page')
    return filename == flat + '.PDF'


def _read(folder: Path, digest: str) -> tuple[list[str], str]:
    """Isolate the parser, and use only extraction bound to this version of the PDF."""
    version = pdftext.extraction_version()
    target = documents.text_file(folder, digest, version)
    cached = documents.read_text(folder, digest, version)
    if cached is None:
        pdf = folder / 'store' / f'{digest}.pdf'
        try:
            proc = subprocess.run([sys.executable, '-I', pdftext.__file__, str(pdf), str(target)],
                                  capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            return [], 'PDF text extraction timed out'
        if proc.returncode:
            return [], f'PDF text extraction exited {proc.returncode}'
        cached = documents.read_text(folder, digest, version)
    if cached is None:
        return [], 'extracted text does not match the PDF digest'
    if cached['status'] == 'failed':
        return [], 'PDF could not be parsed'
    # Keep the original page positions even when the text layer is unusable.
    return ['' if documents.garbled(p) else p for p in cached['pages']], ''


def names_submission(text: str, sn: str) -> bool:
    # Older scans sometimes put the decision letter *after* the summary and
    # the first number in the text is then the predicate. Prefer a labelled ID.
    ref = re.search(r'^\s*Re:\s*(' + _NUMBER.pattern + ')', text, re.I | re.M)
    match = ref or _NUMBER.search(text)
    if not match:
        return False
    found = ref.group(1) if ref else match.group()
    return re.sub(r'[\s/-]', '', found).upper() == sn.replace('/', '')


def _assess(sn: str, item: dict[str, Any], pages: list[str]) -> tuple[str, str, str]:
    """Check document type and leading number, never any occurrence of an ID.

    Predicate numbers can occur in the body of a different submission's PDF.
    A missing or unexpected leading number needs manual inspection.
    """
    label = item['official_label'] if item['discovery'] == 'fda_database_page' else None
    info = documents.classify(pages, inventory.pathway(sn), label)
    kind = info['document_type']
    status = pdftext.status_of(pages)
    if status == 'image_only':
        return 'needs_review', 'no readable text layer', kind
    ok, why = documents.demographic_summary_candidate(kind, status, item['scope'], info['basis'])
    if not ok or info['basis'] != 'text':
        return 'needs_review', why if not ok else 'summary type unconfirmed in PDF text', kind
    if not names_submission('\n'.join(pages[:2]), sn):
        return 'needs_review', 'leading PDF submission number missing or different', kind
    if sn.startswith('DEN') and Path(urlsplit(item['url']).path).stem.upper() != sn:
        return 'needs_review', 'FDA links a differently numbered decision summary', kind
    if status == 'partial':
        unread = [str(i) for i, p in enumerate(pages, 1) if pdftext.status_of([p]) != 'text']
        return 'partial_text', 'check unread PDF pages ' + ', '.join(unread), kind
    return 'ready', '', kind


def collect(session: requests.Session, submission_number: str, directory: Path) -> dict[str, Any]:
    """Find and store a summary, retaining failures and the evidence for each attempt.

    Use a separate directory per list vintage to retry older 404s. The engine
    records URL guesses as such when FDA's database page does not supply a link.
    """
    sn = submission_number.strip().upper()
    if not re.fullmatch(r'(?:K|DEN)\d{6}|P\d{6}(?:/S\d{3})?', sn):
        raise ValueError(f'invalid submission number: {sn}')
    folder = directory / sn.replace('/', '_')
    get = _transport(session)
    log = acquire.ResponseLog(folder / 'release.jsonl')
    acquire.fetch_database_pages([sn], log, folder, get, _THROTTLE)
    page = log.get(f'fda_page/{sn}')
    manifest = acquire.Manifest(folder / 'manifest.jsonl')
    result: dict[str, Any] = {'document_url': '', 'document_status': 'unavailable',
                              'reason': '', 'sha256': '', 'n_pages': '', 'document_type': ''}
    selected: list[str] = []
    failures = []
    for item in acquire.document_plan(sn, page):
        if not _candidate(sn, item):
            continue
        acquire.fetch_documents([item], manifest, folder / 'store', get, _THROTTLE)
        record = manifest.latest()[item['document_id']]
        if record['outcome'] != 'retrieved':
            failures.append(f"{record['outcome']} ({record['http_status'] or record['error']})")
            continue
        pages, error = _read(folder, record['sha256'])
        status, reason, kind = _assess(sn, item, pages)
        if error:
            reason = error
        if page and page['status'] == acquire.NOT_THE_RECORD:
            status, reason = 'needs_review', 'FDA release page did not confirm submission number'
        if status == 'needs_review' and result['document_status'] != 'unavailable':
            continue
        selected = pages
        result.update(document_url=item['url'], document_status=status, reason=reason,
                      sha256=record['sha256'], n_pages=len(pages) or '', document_type=kind)
        if status == 'ready':
            break
    if result['document_status'] == 'unavailable':
        if not acquire.database_page_answered(page):
            failures.insert(0, f"release page {page['status'] if page else 'no response'}")
        result['reason'] = ', '.join(failures) or 'no matching summary link for this submission'
    for name, value in [('pages', selected), ('hits', locate(selected))]:
        acquire.write_atomic(folder / f'{name}.json', (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode())
    return result
