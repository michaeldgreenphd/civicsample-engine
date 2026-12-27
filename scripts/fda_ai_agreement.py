"""Reproduce the December agreement study from frozen reviews. No network I/O."""
from __future__ import annotations

import argparse
import csv
import hashlib
import math
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.fda_ai_rates import FIELDS, interval

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
DOCS = ROOT / 'docs/astra'
STUDY = DOCS / 'agreement'
ORIGINAL = DATA / 'new_devices_astra_20261211.csv'
REST = DATA / 'new_devices_astra_20261211_remaining.csv'
HISTORY = DOCS / 'existing_sample_20261211.csv'
COMBINED = 'new_devices_astra_20261211_all186.csv'
REASONS = ('no summary document', 'unreadable', 'out of scope', 'other')
LABELS = ('N', 'partial', 'Y')
SEED = 20261211
DRAWS = 20000
Row = dict[str, Any]
Group = dict[str, Row]


def read(path: Path) -> Group:
    with path.open(newline='', encoding='utf-8-sig') as stream:
        rows = list(csv.DictReader(stream))
    group = {r['submission_number']: r for r in rows}
    if not rows or not all(group) or len(group) != len(rows):
        raise ValueError(f'{path}: empty table, missing or duplicate ID')
    return group


def write(path: Path, rows: list[Row]) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def cohorts() -> tuple[Group, Group, Group, Group, Group]:
    path = STUDY / 'blind_reviews.csv'
    if hashlib.sha256(path.read_bytes()).hexdigest() != path.with_suffix('.sha256').read_text().split()[0]:
        raise ValueError('blinded file differs from lock')
    blind = read(path)
    history, new, rest = read(HISTORY), read(ORIGINAL), read(REST)
    source = history | new | rest
    if len(source) != 336 or len(history) != 150 or len(new) != 150 or len(rest) != 36:
        raise ValueError('unexpected or overlapping cohorts')
    sequence = sorted(source)
    random.Random(531991).shuffle(sequence)
    if sequence != list(blind):
        raise ValueError('blind order or membership changed')
    for sn, r in source.items():
        for key in ('decision_date', 'panel', 'product_code', 'sha256', 'transcript_url'):
            if blind[sn][key] != r[key]:
                raise ValueError(f'{sn}: {key} mismatch')
    return history, new, *({sn: blind[sn] for sn in group} for group in (history, new, rest))


def kappa(table: np.ndarray) -> np.ndarray:
    """Cohen's unweighted kappa for one square count table or a stack."""
    n = table.sum(axis=(-2, -1))
    expected = (table.sum(axis=-1) * table.sum(axis=-2)).sum(axis=-1)
    observed = np.trace(table, axis1=-2, axis2=-1)
    den = n * n - expected
    return np.divide(n * observed - expected, den, where=den != 0,
                     out=np.full(np.shape(den), np.nan))


def agreement(pairs: list[tuple[str, str]], mode: str, seed: int) -> Row:
    """Bootstrap the paired empirical joint distribution, one submission per draw."""
    if mode not in ('graded', 'any', 'including_unassessed'):
        raise ValueError(mode)
    labels = LABELS + ('',) if mode == 'including_unassessed' else LABELS
    table = np.zeros((len(labels), len(labels)), dtype=np.int64)
    for a, b in pairs:
        if a not in LABELS + ('',) or b not in LABELS + ('',):
            raise ValueError('unknown rating')
        if a not in labels or b not in labels:
            continue
        if mode == 'any':
            a, b = ('Y' if x == 'partial' else x for x in (a, b))
        table[labels.index(a), labels.index(b)] += 1
    n = int(table.sum())
    point = float(kappa(table))
    valid = np.array([])
    if n and math.isfinite(point):
        rng = np.random.default_rng(seed)
        draws = rng.multinomial(n, table.ravel() / n, size=DRAWS)
        values = kappa(draws.reshape((DRAWS, *table.shape)))
        valid = values[np.isfinite(values)]
    lo, hi = np.quantile(valid, [.025, .975]) if valid.size else (None, None)
    return dict(labels=mode, pairs=n, agree=int(table.trace()), disagree=n-int(table.trace()),
                kappa=round(point, 5) if math.isfinite(point) else None,
                low=round(float(lo), 5) if lo is not None else None,
                high=round(float(hi), 5) if hi is not None else None,
                valid_draws=len(valid), seed=seed,
                both_unassessed=pairs.count(('', '')),
                stored_only=sum(bool(a) and not b for a, b in pairs),
                blind_only=sum(bool(b) and not a for a, b in pairs))


def proportion(group: Group, field: str, strict: bool = False) -> Row:
    counts = Counter(row[field + '_reported'] for row in group.values())
    if set(counts) - set(LABELS) - {''}:
        raise ValueError('unknown rating')
    hits = counts['Y'] + (0 if strict else counts['partial'])
    n = len(group) - counts['']
    pct, lo, hi = interval(hits, n)
    return dict(reported=hits, assessed=n, pct=pct, low=lo, high=hi,
                unassessed=counts[''], total=len(group), missing_as_no_pct=interval(hits, len(group))[0])


def gap(new: Row, old: Row) -> Row:
    """Newcombe's independent-proportions interval using the Wilson limits."""
    if not new['assessed'] or not old['assessed']:
        return dict(gap_pp=None, low_pp=None, high_pp=None)
    p, q = new['pct'], old['pct']
    d = p - q
    low = d - math.hypot(p - new['low'], old['high'] - q)
    high = d + math.hypot(new['high'] - p, q - old['low'])
    return dict(gap_pp=round(d, 4), low_pp=round(low, 4), high_pp=round(high, 4))


def disagreement(sn: str, field: str, stored: Row, blind: Row, context: Row | None) -> Row:
    entry = dict(submission_number=sn, field=field)
    for key, r in [('stored', stored), ('blind', blind)]:
        entry[key] = r[field + '_reported'] or 'unassessed'
        entry[key + '_page'] = r['page_' + field]
        entry[key + '_quote'] = r['quote_' + field]
        entry[key + '_reason'] = r['review_reason'] or r['review_note']
    needs_context = not (entry['stored_quote'] or entry['blind_quote'])
    if needs_context and not context:
        raise ValueError(f'{sn}: supply a passage for the availability discrepancy')
    return dict(**entry, context_page=context['page'] if needs_context else '',
                context_quote=context['quote'] if needs_context else '',
                transcript_url=stored['transcript_url'])


def generate(out: Path, data: Path) -> None:
    old, first, blind_old, blind_first, last = cohorts()
    context = read(STUDY / 'context.csv')
    reasons = read(STUDY / 'reason_codes.csv')
    columns = list(next(iter(first.values())))
    new = first | last
    write(data / COMBINED, [{k: r[k] for k in columns} for r in new.values()])
    agreement_rows, discrepancies, missing = [], [], []
    for i, field in enumerate(FIELDS):
        key = field + '_reported'
        pairs = [(r[key], blind_old[sn][key]) for sn, r in old.items()]
        for mode in ('graded', 'any', 'including_unassessed'):
            agreement_rows.append(dict(field=field, **agreement(pairs, mode, SEED + i)))
        for sn, r in old.items():
            if r[key] != blind_old[sn][key]:
                discrepancies.append(disagreement(sn, field, r, blind_old[sn], context.get(sn)))
    write(out / 'agreement.csv', agreement_rows)
    write(out / 'disagreements.csv', discrepancies)
    for group, rows in [('new150', first), ('existing150', old), ('remaining36', last)]:
        for sn, r in rows.items():
            blanks = [f for f in FIELDS if not r[f + '_reported']]
            if blanks:
                reason = r['category'] if group == 'remaining36' else reasons[sn]['category']
                if reason not in REASONS or not r['review_reason']:
                    raise ValueError(f'{sn}: incomplete reason')
                missing.append(dict(group=group, submission_number=sn, category=reason,
                                    fields=' '.join(blanks), reason=r['review_reason'],
                                    transcript_url=r['transcript_url']))
    if set(reasons) != {r['submission_number'] for r in missing if r['group'] != 'remaining36'}:
        raise ValueError('incorrect set of unassessed IDs')
    write(out / 'unassessed.csv', missing)
    groups = dict(new150=first, existing150=old, remaining36=last, new186=new,
                  blind_existing150=blind_old, blind_new150=blind_first, blind_new186=blind_first | last)
    rates, comparisons = [], []
    for field in FIELDS:
        for strict in (False, True):
            definition = 'Y' if strict else 'any'
            stats = {g: proportion(rows, field, strict) for g, rows in groups.items()}
            for group, values in stats.items():
                rates.append(dict(field=field, definition=definition, group=group, **values))
            for size in ('150', '186'):
                for prefix, ref in [('', 'existing150'), ('', 'blind_existing150'),
                                    ('blind_', 'blind_existing150')]:
                    cohort = prefix + 'new' + size
                    a, b = stats[cohort], stats[ref]
                    comparisons.append(dict(field=field, definition=definition, new=cohort, existing=ref,
                                            new_n=a['reported'], new_d=a['assessed'], new_pct=a['pct'],
                                            existing_n=b['reported'], existing_d=b['assessed'],
                                            existing_pct=b['pct'], **gap(a, b)))
    write(out / 'sensitivity.csv', rates)
    write(out / 'comparisons.csv', comparisons)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=STUDY)
    parser.add_argument('--data', type=Path, default=DATA)
    args = parser.parse_args()
    generate(args.out, args.data)
