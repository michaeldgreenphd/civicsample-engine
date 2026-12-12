#!/usr/bin/env python3
"""Acquire FDA's list, queue missing submissions, and prepare evidence for reading.

Run monthly with --out CACHE. Copy review_template.csv before annotating it.
Never infer a reporting status from a keyword or write to the source inventory.
See docs/astra/fda_ai_update.md for replay and review instructions.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import re
import subprocess
import sys
from collections import Counter
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from devices import acquire, documents, inventory, pdftext
from scripts.fda_ai_documents import collect, locate, names_submission

LIST_PAGE = ('https://www.fda.gov/medical-devices/artificial-intelligence-enabled-medical-devices/'
             'list-artificial-intelligence-enabled-medical-devices')
SUBMISSION = re.compile(r'(K|DEN)[0-9]{6}|P[0-9]{6}(/S[0-9]{3})?')
BASELINE = ROOT / 'data/ai-ml-enabled-devices-csv_20260305.csv'
FIELDS = ('sex', 'race', 'ethnicity', 'age')
QUEUE = [*inventory.LIST_COLUMNS, 'submission_number', 'decision_date', 'panel', 'product_code']
COLUMNS = [*QUEUE, 'pdf_url', 'local_pdf_path', 'document_url', 'document_type', 'document_status',
           'reason', 'sha256', 'n_pages', 'transcript_url', 'validation_n', 'sex_reported', 'sex_counts',
           'race_reported', 'race_categories_as_written', 'ethnicity_reported', 'ethnicity_categories_as_written',
           'age_reported', 'age_summary', 'n_sites', 'countries', 'data_type',
           *(label + field for field in FIELDS for label in ('quote_', 'page_')),
           'whole_document_read', 'review_reason', 'review_note']
Row = dict[str, Any]


class ListPage(HTMLParser):
    """Follow the labelled CSV link. Attachment IDs and page dates can change independently."""

    def __init__(self) -> None:
        super().__init__()
        self.words: list[str] = []
        self.urls: set[str] = set()
        self.link = ''
        self.start = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == 'a':
            self.link = dict(attrs).get('href') or ''
            self.start = len(self.words)

    def handle_data(self, data: str) -> None:
        self.words.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == 'a' and self.link:
            label = ' '.join(self.words[self.start:])
            url = urljoin(LIST_PAGE, self.link)
            if re.search(r'\bcsv\b', label, re.I) or urlsplit(url).path.lower().endswith('.csv'):
                self.urls.add(url)
            self.link = ''

    def source(self) -> tuple[str, date, str]:
        if len(self.urls) != 1:
            raise ValueError(f'expected one FDA CSV link, found {len(self.urls)}')
        url, = self.urls
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc != 'www.fda.gov':
            raise ValueError('unexpected FDA CSV host')
        words = ' '.join(' '.join(self.words).split())
        # Prefer an explicit update over the footer. Never substitute the newest
        # decision, our download date, or a server timestamp for FDA's label.
        for pattern in (r'last updated(?: on)?|date of last update', r'content current as of'):
            found = re.findall(r'\b(' + pattern + r')\s*:?\s*'
                               r'(\d{1,2}/\d{1,2}/\d{4}|[a-z]+ \d{1,2}, \d{4}|\d{4}-\d\d-\d\d)',
                               words, re.I)
            if found:
                if len({s for _, s in found}) != 1:
                    raise ValueError('ambiguous FDA update dates')
                label, value = found[0]
                for fmt in ('%m/%d/%Y', '%B %d, %Y', '%b %d, %Y', '%Y-%m-%d'):
                    try:
                        return url, datetime.strptime(value, fmt).date(), label
                    except ValueError:
                        continue
                break
        raise ValueError('FDA update date missing or unrecognized')


def download(session: requests.Session) -> tuple[bytes, bytes, str, date, str]:
    page = session.get(LIST_PAGE, timeout=60)
    page.raise_for_status()
    parser = ListPage()
    parser.feed(page.content.decode('utf-8-sig'))
    url, updated, label = parser.source()
    response = session.get(url, timeout=90)
    response.raise_for_status()
    return page.content, response.content, url, updated, label


def read_list(path: Path) -> dict[str, Row]:
    rows = inventory.read_rows(path, inventory.LIST_COLUMNS)
    if not rows:
        raise ValueError(f'{path}: empty FDA list')
    for row in rows:
        values = row['values']
        if None in values or not all(v and v.strip() for v in values.values()):
            raise ValueError(f"{path}: incomplete or ragged row {row['row_number']}")
        sn = values['Submission Number'].strip().upper()
        if not SUBMISSION.fullmatch(sn):
            raise ValueError(f'{path}: unsupported submission number {sn!r}')
        values['Submission Number'] = sn
    index = inventory.submissions(rows, inventory.LIST_COLUMNS)
    for sn, entry in index.items():
        if not entry['decision_date'] or entry['duplicate_class'] == 'substantive_conflict':
            raise ValueError(f'{sn}: unparsed date or conflicting rows {entry["conflicts"]}')
    return index


def queue_row(entry: Row) -> Row:
    first = entry['source_rows'][0]
    return {**{k: first[k] for k in inventory.LIST_COLUMNS},
            **{k: entry[k] for k in QUEUE if k in entry}}


def missing(current: dict[str, Row], known: set[str]) -> list[Row]:
    # Stable order even when FDA reorders rows or the cutoff splits a day.
    rows = [queue_row(r) for sn, r in current.items() if sn not in known]
    return sorted(rows, key=lambda r: (-date.fromisoformat(r['decision_date']).toordinal(),
                                       r['submission_number']))


def write_csv(path: Path, rows: list[Row], columns: list[str]) -> None:
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    acquire.write_atomic(path, buf.getvalue().encode())


def write_json(path: Path, data: Any) -> None:
    acquire.write_atomic(path, (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode())


def transcript(sn: str, texts: Path, directory: Path, base_url: str) -> Row:
    """Offline triage only. The original PDF and its pagination remain unverified."""
    stem = sn.replace('/', '_')
    path = texts / (stem + '.txt')
    if not path.is_file():
        return dict(document_status='unavailable', reason='no archived text for submission')
    raw = path.read_bytes()
    text = raw.decode('utf-8-sig')
    if not text.strip():
        return dict(document_status='unavailable', reason='empty archived text')
    # Preserve line anchors to find hits even where the archive lost page breaks.
    # A line number must never stand in for a page in a review.
    hits = []
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        for hit in locate([line]):
            before = ' '.join(lines[max(0, number-3):number-1])[-130:]
            after = ' '.join(lines[number:number+2])[:130]
            hit.update(page=None, line=number, context=' '.join((before, hit['context'], after)).strip())
            hits.append(hit)
    write_json(directory / stem / 'hits.json', hits)
    acquire.write_atomic(directory / stem / 'source.txt', raw)
    link = next(p for p in acquire.pattern_urls(sn)
                if p['official_label'] in ('', 'Decision Summary', 'Summary of Safety and Effectiveness'))
    kind = documents.classify([text], inventory.pathway(sn))['document_type']
    if not names_submission(text, sn):
        return dict(document_status='needs_review', reason='submission not confirmed in archived text',
                    document_type=kind, sha256=acquire.sha256(raw))
    return dict(document_type=kind, document_url=link['url'], pdf_url=link['url'], sha256=acquire.sha256(raw),
                transcript_url=base_url.rstrip('/') + '/' + path.name if base_url else '',
                document_status='archived_text', reason='FDA PDF not verified, URL inferred from submission')


def run(args: argparse.Namespace, session: requests.Session) -> Path:
    if args.snapshot:
        page, raw, url = b'', args.snapshot.read_bytes(), args.source_url
        updated, downloaded = args.last_updated, args.downloaded_on
        if not updated and not getattr(args, 'update_date_unknown', False):
            raise ValueError('missing list update date')
        label = 'supplied from archive' if updated else 'FDA update date not supplied'
    else:
        page, raw, url, updated, label = download(session)
        downloaded = datetime.fromisoformat(acquire.now()).date()
    if updated and updated > downloaded:
        raise ValueError('list update postdates download')
    digest = acquire.sha256(raw)
    if getattr(args, 'expected_sha256', None) and digest != args.expected_sha256:
        raise ValueError('FDA snapshot SHA-256 mismatch')
    mode = 'transcripts' if args.texts else 'queue' if args.queue_only else 'pdf'
    stamp = updated.isoformat() if updated else 'unknown'
    directory = args.out / f'downloaded_{downloaded}_updated_{stamp}_{digest[:12]}' / mode
    source = directory / 'list.csv'
    acquire.write_atomic(source, raw)
    if page:
        acquire.write_atomic(directory / 'list.html', page)
    existing, current = read_list(args.baseline), read_list(source)
    known = set(existing)
    # Prior approved increments are explicit inputs. A work queue is not an
    # approval ledger, and unreviewed backlog must stay eligible next month.
    for path in args.completed:
        with path.open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != ['submission_number']:
                raise ValueError(f'{path}: expected a one-column approved submission_number ledger')
            for row in reader:
                if None in row:
                    raise ValueError(f'{path}: extra column in approved ledger')
                sn = row['submission_number'].strip().upper()
                if not SUBMISSION.fullmatch(sn):
                    raise ValueError(f'{path}: invalid completed submission')
                known.add(sn)
    queue = missing(current, known)
    write_csv(directory / 'queue.csv', queue, QUEUE)
    write_csv(directory / 'remaining.csv', queue[args.limit:], QUEUE)
    # This comparator is drawn independently of availability or keyword hits.
    # Store the actual draw, so later Python versions need not recreate it.
    historical = []
    if args.sample_existing:
        ids = random.Random(args.seed).sample(sorted(existing), args.sample_existing)
        historical = [queue_row(existing[sn]) for sn in ids]
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True, capture_output=True)
    code = [Path(__file__), Path(__file__).with_name('fda_ai_documents.py'),
            Path(inventory.__file__), Path(documents.__file__), Path(acquire.__file__), Path(pdftext.__file__)]
    meta = dict(pipeline_commit=commit.stdout.strip() or None,
                code_sha256={p.name: inventory.sha256_file(p) for p in code},
                baseline_sample=len(historical), seed=args.seed, mode=mode,
                source_url=url, page_url=LIST_PAGE if page else None, downloaded_on=str(downloaded),
                last_updated=updated.isoformat() if updated else None, update_label=label, sha256=digest,
                source_rows=sum(x['n_source_rows'] for x in current.values()), unique=len(current),
                baseline_sha256=inventory.sha256_file(args.baseline), baseline_unique=len(existing),
                completed_sha256=[inventory.sha256_file(p) for p in args.completed],
                absent_from_current=sorted(known - current.keys()), missing=len(queue),
                selected=min(args.limit, len(queue)), extracted_at=acquire.now(),
                extractor=pdftext.extraction_version() if not args.texts else 'archived text',
                duplicates={k: r['duplicate_class'] for k, r in current.items() if r['duplicate_class']})
    write_json(directory / 'run.json', meta)
    docs = directory / 'documents'
    rows = []
    for row in queue + historical:
        sn = row['submission_number']
        if args.texts:
            result = transcript(sn, args.texts, docs, args.text_base_url)
        elif args.queue_only:
            result = dict(document_status='not_requested', reason='queue only')
        else:
            result = collect(session, sn, docs)
            if result['sha256']:
                stem = sn.replace('/', '_')
                result['pdf_url'] = result['document_url']
                result['local_pdf_path'] = f"documents/{stem}/store/{result['sha256']}.pdf"
        rows.append({**row, **result})
    write_csv(directory / 'documents.csv', rows[:len(queue)], COLUMNS)
    write_csv(directory / 'existing_template.csv', rows[len(queue):], COLUMNS)
    write_csv(directory / 'review_template.csv', rows[:min(args.limit, len(queue))], COLUMNS)
    meta['documents'] = dict(Counter(r['document_status'] for r in rows[:len(queue)]))
    write_json(directory / 'run.json', meta)
    return directory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='private working directory')
    parser.add_argument('--baseline', type=Path, default=BASELINE)
    parser.add_argument('--completed', action='append', type=Path, default=[], help='accepted increment CSV')
    parser.add_argument('--limit', type=int, default=150, help='review count, documents cover the full queue')
    parser.add_argument('--sample-existing', type=int, default=0, help='simple random baseline comparison')
    parser.add_argument('--seed', type=int, help='required when sampling existing submissions')
    parser.add_argument('--snapshot', type=Path, help='replay saved FDA CSV instead of downloading')
    stamp = parser.add_mutually_exclusive_group()
    stamp.add_argument('--last-updated', type=date.fromisoformat)
    stamp.add_argument('--update-date-unknown', action='store_true',
                       help='saved snapshot with a known download date but no FDA publication date')
    parser.add_argument('--expected-sha256', help='verify the exact list bytes before parsing or saving')
    parser.add_argument('--downloaded-on', type=date.fromisoformat)
    parser.add_argument('--source-url')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--queue-only', action='store_true')
    mode.add_argument('--texts', type=Path, help='local transcript directory for provisional review')
    parser.add_argument('--text-base-url', default='')
    args = parser.parse_args()
    if args.sample_existing < 0 or (args.sample_existing and args.seed is None):
        parser.error('use a nonnegative sample size and provide --seed for a sample')
    if args.limit < 0:
        parser.error('negative review count')
    if args.update_date_unknown and not args.snapshot:
        parser.error('--update-date-unknown is only for a saved snapshot')
    if args.snapshot and not ((args.last_updated or args.update_date_unknown)
                              and args.downloaded_on and args.source_url):
        parser.error('supply --downloaded-on, --source-url and either --last-updated or --update-date-unknown')
    with requests.Session() as session:
        session.headers['User-Agent'] = acquire.USER_AGENT
        print(run(args, session))


if __name__ == '__main__':
    main()
