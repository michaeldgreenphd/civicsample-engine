"""Join the PDF review of the 95 December additions to the frozen 186 and recompute all 281.

Offline: reads committed files only. The 95 were coded from FDA's original PDFs
(data/fda_source/pdf_manifest_20261212.csv) under docs/astra/fda_ai_update.md#evidence-rules,
and their quotes and pages were checked against the PDF text with
scripts/check_fda_ai_reviews.py. That check needs the private PDFs; this script
checks only what the committed review can show by itself.

No existing review row changes. The frozen increment, the 186 stored reviews, the
blinded second reading and the December outputs are inputs. The 95 have one
reading, used in both the stored and the blinded comparison, as the appended 36
were. Everything written here is a new file.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import fda_ai_agreement as study
from scripts import fda_ai_december as dec
from scripts import fda_ai_rates as rates
from scripts import fda_ai_update as update

REVIEW = study.DATA / 'new_devices_astra_20261212_increment_review.csv'
STATUS = study.DATA / 'fda_source/pdf_status_20261212.csv'
COMBINED = 'new_devices_astra_20261212_all281.csv'
OUT = study.DOCS / 'pdf_review'
# Committed inputs beside the outputs: the reason category of each unassessed
# submission, and the letter date read from each PDF next to FDA's list date.
REASON_CODES = OUT / 'reason_codes.csv'
LETTERS = OUT / 'decision_dates.csv'
COLUMNS = [*update.COLUMNS, 'pages_read_as_images']
# Copied from the fetch's status table; a review row cannot claim another document.
DOCUMENT = ('document_status', 'document_type', 'document_url', 'sha256', 'n_pages')
# The September list's newest decision (the March inventory plus the 186). An
# addition decided on or before it would be an older device FDA added late.
SEPTEMBER_LATEST = date(2026, 6, 29)
Row = dict[str, Any]


def validate(review: study.Group, frozen: study.Group, status: study.Group) -> None:
    """Refuse a review that is not the frozen queue or does not follow the evidence rules."""
    if list(review) != list(frozen):
        raise ValueError('review IDs or order differ from the frozen increment')
    for sn, row in review.items():
        if list(row) != COLUMNS:
            raise ValueError(f'{sn}: unexpected columns')
        if any(row[k] != frozen[sn][k] for k in update.QUEUE):
            raise ValueError(f'{sn}: list metadata differs from the frozen increment')
        if any(row[k] != status[sn][k] for k in DOCUMENT):
            raise ValueError(f'{sn}: document fields differ from the fetch status table')
        blanks = []
        for field in update.FIELDS:
            value, quote, page = (row[k] for k in (field + '_reported', 'quote_' + field, 'page_' + field))
            if value in ('Y', 'partial'):
                if not quote or len(quote.split()) > 40 or not re.fullmatch(r'[1-9][0-9]*', page):
                    raise ValueError(f'{sn} {field}: a positive needs a quote of at most 40 words and a PDF page')
                if row['document_status'] not in ('ready', 'partial_text'):
                    raise ValueError(f'{sn} {field}: positive without a readable PDF')
            elif value == 'N':
                if row['whole_document_read'] != 'Y' or row['document_status'] not in ('ready', 'partial_text'):
                    raise ValueError(f'{sn} {field}: N without a complete reading of a readable PDF')
            elif value == '':
                blanks.append(field)
            else:
                raise ValueError(f'{sn} {field}: invalid rating {value!r}')
            if value in ('N', '') and (quote or page):
                raise ValueError(f'{sn} {field}: evidence on a field without a positive rating')
        if blanks and not row['review_reason']:
            raise ValueError(f'{sn}: blank fields need a review_reason')


def unassessed(review: study.Group, codes: study.Group) -> list[Row]:
    """One row per submission with a blank field, in the agreement study's four categories."""
    rows = []
    for sn, row in review.items():
        blanks = [f for f in update.FIELDS if not row[f + '_reported']]
        if blanks:
            category = codes.get(sn, {}).get('category')
            if category not in study.REASONS:
                raise ValueError(f'{sn}: unassessed without a reason category')
            rows.append(dict(group='increment95', submission_number=sn, category=category,
                             fields=' '.join(blanks), reason=row['review_reason'],
                             document_url=row['document_url']))
    if set(codes) != {r['submission_number'] for r in rows}:
        raise ValueError('reason categories do not match the unassessed submissions')
    return rows


def totals(groups: dict[str, study.Group]) -> list[Row]:
    """Ratings by field for each group, with any and full reporting among assessed."""
    rows = []
    for name, group in groups.items():
        for field in update.FIELDS:
            counts = Counter(r[field + '_reported'] for r in group.values())
            rows.append(dict(group=name, field=field, total=len(group), Y=counts['Y'],
                             partial=counts['partial'], N=counts['N'], blank=counts['']))
    return rows


def change(before: list[Row], after: list[Row]) -> list[Row]:
    """Pair the December estimates (95 blank) with the same estimates after the PDF review."""
    keys = ('coding', 'field', 'definition', 'denominator')
    old = {tuple(r[k] for k in keys): r for r in before}
    paired = []
    for row in after:
        prior = old[tuple(row[k] for k in keys)]
        paired.append({**{k: row[k] for k in keys},
                       **{f'before_{k}': prior[k] for k in ('new_reported', 'new_n', 'gap_pp', 'low_pp', 'high_pp')},
                       **{f'after_{k}': row[k] for k in ('new_reported', 'new_n', 'gap_pp', 'low_pp', 'high_pp')}})
    return paired


def decision_dates(review: study.Group, letters: study.Group) -> Row:
    """Decision months of the 95 and agreement of FDA's list date with the letter in each PDF."""
    when = {sn: date.fromisoformat(r['decision_date']) for sn, r in review.items()}
    if set(letters) != set(review):
        raise ValueError('decision-date table must cover the 95')
    disagree = sorted(sn for sn, r in letters.items() if r['letter_date'] and r['letter_date'] != r['decision_date'])
    return dict(earliest=min(when.values()).isoformat(), latest=max(when.values()).isoformat(),
                by_month=dict(sorted(Counter(d.strftime('%Y-%m') for d in when.values()).items())),
                september_list_latest_decision=SEPTEMBER_LATEST.isoformat(),
                decided_on_or_before_september_list=sorted(sn for sn, d in when.items() if d <= SEPTEMBER_LATEST),
                letter_dates_read=sum(bool(r['letter_date']) for r in letters.values()),
                letter_differs_from_list=disagree)


def write_rows(path: Path, rows: list[Row], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, columns, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def generate(out: Path, data: Path, *, figures: bool = True) -> None:
    frozen = study.read(dec.INCREMENT)
    review = study.read(REVIEW)
    validate(review, frozen, study.read(STATUS))
    previous = study.read(dec.source.EXPANDED)
    if previous.keys() & review.keys() or len(previous) != 186:
        raise ValueError('cohort membership changed')
    combined = data / COMBINED
    write_rows(combined, [*review.values(), *({**r, 'pages_read_as_images': ''} for r in previous.values())],
               COLUMNS)
    old, first, blind_old, blind_first, last = study.cohorts()
    gaps = dec.comparisons(review)
    study.write(out / 'comparisons.csv', gaps)
    study.write(out / 'change.csv', change(dec.comparisons(frozen), gaps))
    study.write(out / 'totals.csv', totals({
        'increment95': review, 'stored186': first | last, 'stored281': first | last | review,
        'blind281': blind_first | last | review, 'historical150': old, 'blind_historical150': blind_old}))
    study.write(out / 'unassessed.csv', unassessed(review, study.read(REASON_CODES)))
    update.write_json(out / 'decision_dates.json', decision_dates(review, study.read(LETTERS)))
    strata = rates.rates(update.BASELINE, combined, study.HISTORY)
    study.write(out / 'rates.csv', strata)
    if figures:
        from scripts.fda_ai_gap_plot import plot
        plot(gaps, out / 'gaps.png')
        for by in ('panel', 'year'):
            rates.plot(strata, by, out / f'{by}.png')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--data', type=Path, default=study.DATA)
    parser.add_argument('--no-figures', action='store_true')
    args = parser.parse_args()
    generate(args.out, args.data, figures=not args.no_figures)
