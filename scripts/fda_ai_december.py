"""Offline replay of the December 11 list, original reviews and 95 pending IDs."""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import fda_ai_agreement as study
from scripts import fda_ai_rates as rates
from scripts import fda_ai_source_check as source
from scripts import fda_ai_update as update

SNAPSHOT = study.DATA / 'fda_source/aiml-devices-csv_20261211.csv'
SHA256 = '3fc7963e003a2fffaa27d23282fb757fb22d773c1cef3bd1b74b568ab5109f1e'
DOWNLOADED = date(2026, 12, 11)
INCREMENT = study.DATA / 'new_devices_astra_20261211_increment.csv'
COMBINED = 'new_devices_astra_20261211_all281.csv'
OUT = study.DOCS / 'december'


def queue(snapshot: Path, cache: Path) -> study.Group:
    """Run the monthly command in queue-only mode without inventing a list update date."""
    args = argparse.Namespace(snapshot=snapshot, expected_sha256=SHA256, downloaded_on=DOWNLOADED,
                              source_url=update.LIST_PAGE, last_updated=None, update_date_unknown=True,
                              out=cache, queue_only=True, baseline=update.BASELINE, limit=281,
                              completed=[], sample_existing=0, seed=None, texts=None)
    with requests.Session() as session:
        directory = update.run(args, session)
    return study.read(directory / 'queue.csv')


def measure(group: study.Group, field: str, strict: bool, denominator: str) -> study.Row:
    stats = study.proportion(group, field, strict)
    n = stats['assessed'] if denominator == 'assessed' else stats['total']
    pct, low, high = rates.interval(stats['reported'], n)
    return dict(reported=stats['reported'], n=n, unassessed=stats['unassessed'],
                pct=pct, low=low, high=high)


def comparisons(added: study.Group) -> list[study.Row]:
    """Retain both original and locked blind ratings. Vary denominators without recoding."""
    old, first, blind_old, blind_first, last = study.cohorts()
    results = []
    for coding, history, original in [('stored', old, first), ('blind', blind_old, blind_first)]:
        current = original | last | added
        for field in update.FIELDS:
            for definition in ('any', 'Y'):
                for denominator in ('assessed', 'all'):
                    a, b = (measure(g, field, definition == 'Y', denominator) for g in (current, history))
                    diff = study.gap(dict(a, assessed=a['n']), dict(b, assessed=b['n']))
                    results.append(dict(coding=coding, field=field, definition=definition,
                                        denominator=denominator,
                                        **{'new_' + k: v for k, v in a.items()},
                                        **{'existing_' + k: v for k, v in b.items()}, **diff))
    return results


def generate(out: Path, data: Path, *, figures: bool = True) -> None:
    with TemporaryDirectory() as directory:
        ordered = queue(SNAPSHOT, Path(directory))
    delta = source.compare(SNAPSHOT, DOWNLOADED)
    added = study.read(INCREMENT)
    previous = study.read(source.EXPANDED)
    if list(added) != [r['submission_number'] for r in delta.pop('new_to_review')]:
        raise ValueError('increment does not match submission-number diff')
    if previous.keys() & added.keys() or previous.keys() | added.keys() != ordered.keys():
        raise ValueError('cohort membership changed')
    rows = previous | added
    for sn, metadata in ordered.items():
        if any(rows[sn][k] != v for k, v in metadata.items()):
            raise ValueError(f'{sn}: review and current list metadata differ')
    # These IDs have no document evidence for this frozen review. A subsequent
    # review must supply its own evidence and must not inherit blind status.
    for sn, row in added.items():
        if not row['review_reason'] or any(row[f + '_reported'] for f in update.FIELDS):
            raise ValueError(f'{sn}: expected an explained, unrated submission')
    index = update.read_list(SNAPSHOT)
    dates = [r['decision_date'] for r in index.values()]
    audit = dict(source_page=update.LIST_PAGE, downloaded_on=DOWNLOADED.isoformat(),
                 fda_last_updated=None, rows=sum(r['n_source_rows'] for r in index.values()),
                 earliest_decision=min(dates), latest_decision=max(dates),
                 march_ids_absent_from_december=sorted(update.read_list(update.BASELINE).keys() - index.keys()),
                 added_by_month=dict(sorted(Counter(r['decision_date'][:7] for r in added.values()).items())),
                 added_by_panel=dict(sorted(Counter(r['panel'] for r in added.values()).items())),
                 added_uncoded=len(added), **delta)
    out.mkdir(parents=True, exist_ok=True)
    update.write_json(out / 'list_changes.json', audit)
    combined = data / COMBINED
    study.write(combined, [rows[sn] for sn in ordered])
    gaps = comparisons(added)
    study.write(out / 'comparisons.csv', gaps)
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
