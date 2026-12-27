"""Reporting among assessed submissions. Run after checking the source quotes.

Header-only new input means no cohort supplied. Unknown rates are blank.
The CSV is long by cohort, stratum and field. Percentages run from 0 to 100.
Only rendering needs matplotlib, which can be installed separately.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from datetime import date
from math import sqrt
from pathlib import Path
from statistics import NormalDist
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from devices import inventory

FIELDS = ('sex', 'race', 'ethnicity', 'age')
KEYS = ('submission_number', 'decision_date', 'panel')
Row = dict[str, Any]


def load(path: Path, *, inventory_ok: bool = False) -> dict[str, Row]:
    """Collapse inventory aliases only. Review files must have one row per ID."""
    result = {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames and len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f'{path}: repeated column')
        raw = inventory_ok and reader.fieldnames in (inventory.LIST_COLUMNS, inventory.ENRICHED_COLUMNS)
        required = [*KEYS, *(f'{field}_reported' for field in FIELDS)]
        if not raw and not set(required).issubset(reader.fieldnames or []):
            raise ValueError(f'{path}: expected {required}')
        for line, record in enumerate(reader, 2):
            if None in record or None in record.values():
                raise ValueError(f'{path}:{line}: ragged input')
            if raw:
                decision = inventory.parse_decision_date(record['Date of Final Decision'])
                sn, panel = record['Submission Number'], record['Panel (Lead)']
            else:
                sn, when, panel = (record[key] for key in KEYS)
                decision = date.fromisoformat(when)
            sn = sn.strip().upper()
            if not sn or not decision or not panel.strip():
                raise ValueError(f'{path}:{line}: missing ID, decision date or panel')
            row = {'panel': panel.strip(), 'year': str(decision.year), 'date': decision.isoformat()}
            for field in FIELDS:
                status = '' if raw else record[f'{field}_reported']
                if status not in ('Y', 'partial', 'N', ''):
                    raise ValueError(f'{sn}: invalid {field} status {status!r}')
                row[field] = status
            if sn in result and (not raw or result[sn] != row):
                raise ValueError(f'{sn}: duplicate review or conflicting date/panel')
            result[sn] = row
    return result


def interval(count: int, n: int) -> tuple[float | None, ...]:
    """Wilson 95% interval for a binomial fraction, in percentage points."""
    if not n:
        return None, None, None
    z = NormalDist().inv_cdf(0.975)
    p = count / n
    center = (count + z*z/2) / (n + z*z)
    half = z * sqrt(count*(1-p) + z*z/4) / (n + z*z)
    return tuple(round(x*100, 4) for x in (p, max(0, center-half), min(1, center+half)))


def rates(existing: Path, new: Path, baseline_reviews: Path | None = None) -> list[Row]:
    old = load(existing, inventory_ok=True)
    if not old:
        raise ValueError('empty baseline inventory')
    if baseline_reviews:
        for sn, review in load(baseline_reviews).items():
            if sn not in old or any(old[sn][k] != review[k] for k in ('date', 'panel')):
                raise ValueError(f'{sn}: baseline metadata mismatch')
            if any(old[sn][field] for field in FIELDS):
                raise ValueError(f'{sn}: existing review already present')
            old[sn] = review
    added = load(new)
    if old.keys() & added.keys():
        raise ValueError('submission present in both cohorts')
    rows = []
    for by in ('overall', 'panel', 'year'):
        groups = ['All'] if by == 'overall' else sorted({r[by] for r in (*old.values(), *added.values())})
        for group in groups:
            for cohort, data in (('existing', old), ('new', added)):
                subset = [r for r in data.values() if by == 'overall' or r[by] == group]
                for field in FIELDS:
                    c = Counter(r[field] for r in subset)
                    # A field can be unassessed even when other fields were verified.
                    n = len(subset) - c['']
                    any_count = c['Y'] + c['partial']
                    measures = dict(total=len(subset), reviewed=n, unassessed=c[''],
                                    Y=c['Y'], partial=c['partial'], N=c['N'], any_count=any_count)
                    for key, count in (('any', any_count), ('strict', c['Y'])):
                        for suffix, value in zip(('pct', 'low95', 'high95'), interval(count, n)):
                            measures[f'{key}_{suffix}'] = value
                    # No rows supplied is different from a known cohort missing a panel.
                    rows.append(dict(by=by, group=group, cohort=cohort, field=field,
                                     **(measures if data else dict.fromkeys(measures))))
    return rows


def plot(rows: list[Row], by: str, target: Path) -> None:
    """Show field rates only where reviewed. Keep the unassessed inventory visible."""
    import matplotlib.pyplot as plt

    colors = {'existing': '#1b4332', 'new': '#2d6a4f'}
    dark, muted = '#212529', '#6c757d'
    groups: dict[tuple[str, str], dict[str, Row]] = {}
    for r in rows:
        if r['by'] == by and r['total']:
            groups.setdefault((r['group'], r['cohort']), {})[r['field']] = r
    totals = {key: fields['age']['total'] for key, fields in groups.items()}
    ordered = sorted(groups, key=lambda k: (-int(k[0]), k[1]) if by == 'year'
                     else (-sum(totals.get((k[0], c), 0) for c in colors), *k))
    seen = [k for k in ordered if any(r['reviewed'] for r in groups[k].values())]
    pending = [k for k in ordered if k not in seen]
    height = 2.0 + max(len(seen), 1)*.40 + (1 + len(pending)*.29 if pending else 0)
    fig = plt.figure(figsize=(14, height), facecolor='white')

    def label(x: float, y: float, text: str, color: str = dark,
              size: int = 10, weight: str = 'normal', ha: str = 'left') -> None:
        fig.text(x/14, 1-y/height, text, size=size, color=color, weight=weight, ha=ha, va='center')

    def left(k: tuple[str, str], y: float) -> None:
        group, cohort = k
        label(.35, y, group)
        label(2.6, y, cohort.title(), colors[cohort], 9, 'bold')
        label(3.7, y, f"{totals[k]:,}", ha='right')

    dim = 'Lead panel' if by == 'panel' else 'Decision year'
    label(.35, .33, f'Demographic reporting by {dim.lower()}', colors['existing'], 18, 'bold')
    new = any(r['cohort'] == 'new' and r['total'] for r in rows)
    label(.35, .70, 'Each rate includes full and partial reporting among assessed submissions. '
          'Lines show 95% Wilson intervals.' + ('' if new else '   New cohort unavailable.'))
    label(.35, 1.18, dim, muted, 10, 'bold')
    label(2.6, 1.18, 'Cohort', muted, 10, 'bold')
    label(3.7, 1.18, 'Total', muted, 10, 'bold', 'right')
    for i, k in enumerate(seen):
        left(k, 1.8 + .4*i)
    if not seen:
        label(.35, 1.8, 'No assessed fields', muted)
    for i, field in enumerate(FIELDS):
        x = 4 + i*2.45
        label(x, 1.05, field.title(), colors['existing'], 12, 'bold')
        ax = fig.add_axes((x/14, 1-(1.6+.4*max(len(seen), 1))/height, 1.1/14,
                           .4*max(len(seen), 1)/height), xlim=(-5, 105), ylim=(max(len(seen), 1)-.5, -.5))
        ax.set_axis_off()
        for tick in (0, 50, 100):
            ax.axvline(tick, lw=.7, color='#d8e6e0')
            label(x+.05+tick/100, 1.4, f'{tick}%', muted, 8, ha='center')
        for j, k in enumerate(seen):
            r = groups[k][field]
            value = 'Unassessed'
            if r['reviewed']:
                ax.hlines(j, r['any_low95'], r['any_high95'], color='#52b788', lw=2.5)
                ax.plot(r['any_pct'], j, 'o', color=colors[k[1]], ms=6)
                pct = f"{r['any_pct']:.1f}".removesuffix('.0')
                value = f"{pct}%  {r['any_count']}/{r['reviewed']}"
            label(x+1.17, 1.8+j*.4, value, colors[k[1]], 8 if len(value) > 13 else 9)
    if pending:
        top = 2.25 + .4*max(len(seen), 1)
        label(.35, top, 'No field assessed', colors['existing'], 12, 'bold')
        label(4, top, 'Submissions in groups without an assessment', muted, 10, 'bold')
        ax = fig.add_axes((4/14, 1-(top+.27+.29*len(pending))/height, 9.4/14, .29*len(pending)/height))
        ax.set_axis_off()
        ax.barh(range(len(pending)), [totals[k] for k in pending], color='#95d5b2', height=.5)
        ax.set_ylim(len(pending)-.5, -.5)
        for j, k in enumerate(pending):
            left(k, top+.415+.29*j)
    fig.savefig(target, dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--existing', required=True, type=Path)
    parser.add_argument('--baseline-reviews', type=Path)
    parser.add_argument('--new', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    rows = rates(args.existing, args.new, args.baseline_reviews)
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / 'rates.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    for by in ('panel', 'year'):
        plot(rows, by, args.out / f'{by}.png')


if __name__ == '__main__':
    main()
