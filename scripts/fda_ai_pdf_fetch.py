#!/usr/bin/env python3
"""Fetch FDA summaries for listed submissions and write a manifest of every request.

Only https://www.accessdata.fda.gov is contacted. The session refuses any other
scheme or host before a request is sent, and redirects are not followed
(scripts/fda_ai_documents.py requests with allow_redirects=False). For each
submission the release page is read first and the summary it links is fetched,
with FDA's pattern addresses on the same host as the fallback; this is the same
collect() the monthly update uses, with its 0.55 s spacing between requests.

The PDFs stay in a private, git-ignored folder (data/fda_pdfs/ by default). They
hold complete regulatory correspondence and are never committed. The manifest
records each request's URL, UTC time, HTTP status, outcome and the SHA-256 of
the bytes kept, so a later copy can be matched to the one reviewed. A rerun
reuses settled documents and retries only transient failures.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from devices import acquire
from scripts.fda_ai_documents import collect
from scripts.fda_ai_update import SUBMISSION, write_csv

HOST = 'www.accessdata.fda.gov'
LISTS = {
    'increment95': ROOT / 'data/new_devices_astra_20261211_increment.csv',
    'pdf_sample20': ROOT / 'docs/astra/original_pdf_sample.csv',
}
MANIFEST = ['submission_number', 'lists', 'kind', 'url', 'official_label', 'discovery', 'downloaded_at',
            'http_status', 'outcome', 'bytes', 'sha256', 'stored_as', 'selected']
STATUS = ['submission_number', 'lists', 'document_status', 'document_type', 'document_url', 'sha256',
          'n_pages', 'reason']
Row = dict[str, Any]


class OneHost(requests.Session):
    """A session that cannot reach anything but HTTPS on the FDA document host."""

    def request(self, method: str | bytes, url: str | bytes, *args: Any,  # type: ignore[override]
                **kwargs: Any) -> requests.Response:
        text = url.decode() if isinstance(url, bytes) else url
        parts = urlsplit(text)
        if parts.scheme != 'https' or parts.netloc.lower() != HOST:
            raise ValueError(f'refused a request outside https://{HOST}: {text}')
        return super().request(method, url, *args, **kwargs)


def read_ids(lists: dict[str, Path]) -> dict[str, list[str]]:
    """Submission numbers in list order, each with the names of the lists that hold it.

    A list can name a submission more than once (the PDF sample is one row per
    field), so repeats within a list collapse to one request.
    """
    ids: dict[str, list[str]] = {}
    for name, path in lists.items():
        with path.open(encoding='utf-8-sig', newline='') as f:
            numbers = [r['submission_number'].strip().upper() for r in csv.DictReader(f)]
        if not numbers:
            raise ValueError(f'{path}: no submissions')
        for sn in dict.fromkeys(numbers):
            if not SUBMISSION.fullmatch(sn):
                raise ValueError(f'{path}: invalid submission number {sn!r}')
            ids.setdefault(sn, []).append(name)
    return ids


def manifest_rows(sn: str, lists: list[str], result: Row, folder: Path, base: Path) -> list[Row]:
    """One row for the release page and one per document address, from the logs collect() keeps.

    The release page's sha256 is of the HTML as served; the file kept is its gzip.
    A document's sha256 is of the PDF bytes, which are stored under that name.
    A request that never received a response is absent from the release log; the
    status table records that reason instead.
    """
    common = dict(submission_number=sn, lists=' '.join(lists))
    rows: list[Row] = []
    page = acquire.ResponseLog(folder / 'release.jsonl').get(f'fda_page/{sn}')
    if page:
        html = folder / (sn.replace('/', '_') + '.html.gz')
        rows.append(dict(common, kind='release_page', url=page['url'] + '?' + urlencode(page['params']),
                         official_label='', discovery='', downloaded_at=page['fetched_at'],
                         http_status=page['http_status'], outcome=page['status'], bytes=page['bytes'],
                         sha256=page['sha256'], stored_as=html.relative_to(base).as_posix(), selected=''))
    for line in acquire.Manifest(folder / 'manifest.jsonl').latest().values():
        stored = folder / 'store' / f"{line['sha256']}.pdf" if line['sha256'] else None
        chosen = bool(line['sha256']) and (line['url'], line['sha256']) == (result['document_url'], result['sha256'])
        rows.append(dict(common, kind='document', url=line['url'], official_label=line['official_label'] or '',
                         discovery=line['discovery'], downloaded_at=line['retrieved_at'],
                         http_status='' if line['http_status'] is None else line['http_status'],
                         outcome=line['outcome'], bytes='' if line['bytes'] is None else line['bytes'],
                         sha256=line['sha256'] or '',
                         stored_as=stored.relative_to(base).as_posix() if stored else '',
                         selected='Y' if chosen else ''))
    for row in rows:
        parts = urlsplit(row['url'])
        if parts.scheme != 'https' or parts.netloc.lower() != HOST:
            raise ValueError(f"{sn}: logged request outside https://{HOST}: {row['url']}")
    return rows


def run(ids: dict[str, list[str]], directory: Path, session: requests.Session) -> tuple[list[Row], list[Row]]:
    """Collect every submission in order. Failures are recorded, never raised."""
    manifest: list[Row] = []
    status: list[Row] = []
    for sn, lists in ids.items():
        result = collect(session, sn, directory)
        manifest += manifest_rows(sn, lists, result, directory / sn.replace('/', '_'), directory)
        status.append(dict(submission_number=sn, lists=' '.join(lists), **{k: result[k] for k in STATUS[2:]}))
    return manifest, status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'data/fda_pdfs/documents',
                        help='private document folder (git-ignored under data/fda_pdfs/)')
    parser.add_argument('--manifest', type=Path, required=True, help='CSV of every request')
    parser.add_argument('--status', type=Path, required=True, help='CSV of one outcome per submission')
    args = parser.parse_args()
    ids = read_ids(LISTS)
    with OneHost() as session:
        session.headers['User-Agent'] = acquire.USER_AGENT
        manifest, status = run(ids, args.out, session)
    write_csv(args.manifest, manifest, MANIFEST)
    write_csv(args.status, status, STATUS)
    selected = sum(r['selected'] == 'Y' for r in manifest)
    print(f'{len(ids)} submissions, {len(manifest)} requests logged, {selected} summaries selected')


if __name__ == '__main__':
    main()
