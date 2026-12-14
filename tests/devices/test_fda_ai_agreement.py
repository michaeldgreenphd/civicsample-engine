"""Offline checks of agreement, missingness and the frozen December sample."""
from __future__ import annotations

import csv
import math
import re
from pathlib import Path

import numpy as np
import pytest

from scripts import fda_ai_agreement as study


def test_kappa_and_missing_pairs() -> None:
    # 70% observed, 50% expected. One double blank and one unmatched pair.
    pairs = [('Y', 'Y')] * 4 + [('N', 'N')] * 3 + [('N', 'Y')] * 2 + [
        ('Y', 'N'), ('', ''), ('', 'N')]
    result = study.agreement(pairs, 'graded', 13)
    assert (result['pairs'], result['agree'], result['disagree']) == (10, 7, 3)
    assert result['blind_only'] == result['both_unassessed'] == 1
    assert result['kappa'] == pytest.approx(.4)
    assert result['low'] < .4 < result['high']
    assert result == study.agreement(pairs, 'graded', 13)
    assert study.agreement(pairs, 'including_unassessed', 13)['agree'] == 8
    assert study.agreement([('Y', 'partial'), ('N', 'N')], 'any', 1)['kappa'] == 1
    assert study.agreement([('Y', 'partial'), ('N', 'N')], 'graded', 1)['agree'] == 1
    assert study.agreement([('N', 'N')], 'graded', 1)['kappa'] is None
    assert study.agreement([('', 'N')], 'graded', 1)['low'] is None
    assert math.isclose(float(study.kappa(np.array([[0, 4], [4, 0]]))), -1)


def test_denominators_and_gap() -> None:
    cohort = {str(n): {'age_reported': v} for n, v in enumerate(['Y', '', 'partial', 'N'])}
    any_age = study.proportion(cohort, 'age')
    full = study.proportion(cohort, 'age', True)
    assert (any_age['assessed'], any_age['reported'], any_age['missing_as_no_pct']) == (3, 2, 50)
    assert (full['reported'], full['missing_as_no_pct']) == (1, 25)
    diff = study.gap(any_age, full)
    assert diff['gap_pp'] == pytest.approx(33.3334)
    assert diff['low_pp'] < 0 < diff['high_pp']
    assert diff['low_pp'] == -study.gap(full, any_age)['high_pp']
    assert study.gap(full, study.proportion({}, 'age'))['gap_pp'] is None


def test_blind_lock_and_evidence() -> None:
    old, new, old2, new2, last = study.cohorts()
    assert list(old) == list(old2) and list(new) == list(new2)
    for r in (old2 | new2 | last).values():
        assert r['submission_number'] == r['Submission Number']
        for field in study.FIELDS:
            value = r[field + '_reported']
            quote, page = r['quote_' + field], r['page_' + field]
            if value in ('Y', 'partial'):
                assert 1 <= len(quote.split()) <= 40 and re.search('[1-9]', page)
                assert r['document_url'] and r['transcript_url']
                assert re.fullmatch('[0-9a-f]{64}', r['sha256'])
            else:
                assert not quote and not page
                if value == 'N':
                    assert r['whole_document_read'] == 'Y' and r['sha256']
                else:
                    assert not value and r['review_reason'] and r['category'] in study.REASONS


def test_tables_replay(tmp_path: Path) -> None:
    study.generate(tmp_path, tmp_path)
    for path in tmp_path.iterdir():
        directory = study.DATA if path.name == study.COMBINED else study.STUDY
        assert path.read_bytes() == (directory / path.name).read_bytes()
    combined = study.read(tmp_path / study.COMBINED)
    first = study.read(study.ORIGINAL)
    assert list(combined) == list(first) + list(study.read(study.REST))
    assert all(combined[sn] == r for sn, r in first.items())
    blind, old = study.read(study.STUDY / 'blind_reviews.csv'), study.read(study.HISTORY)
    with (tmp_path / 'disagreements.csv').open(encoding='utf-8', newline='') as f:
        diffs = list(csv.DictReader(f))
    expected = {(sn, field) for sn in old for field in study.FIELDS
                if old[sn][field + '_reported'] != blind[sn][field + '_reported']}
    assert {(r['submission_number'], r['field']) for r in diffs} == expected
    assert len(diffs) == len(expected)
    assert all(r['stored_quote'] or r['blind_quote'] or r['context_quote'] for r in diffs)
    pending = study.read(tmp_path / 'unassessed.csv')
    assert sum(sn in old for sn in pending) == 18
    assert sum(sn in first for sn in pending) == 25


def test_audit_samples_and_counts() -> None:
    import random

    _, first, _, _, last = study.cohorts()
    samples = {'remaining36': last, 'new186': first | last,
               'blind336': study.read(study.STUDY / 'blind_reviews.csv')}
    with (study.STUDY / 'recheck.csv').open(encoding='utf-8', newline='') as f:
        log = list(csv.DictReader(f))
    for name, group in samples.items():
        selected = random.Random(study.SEED).sample(list(group), math.ceil(len(group) / 10))
        lines = [r for r in log if r['sample'] == name]
        assert selected == [r['submission_number'] for r in lines]
        for row in lines:
            source = group[row['submission_number']]
            assert int(row['positives_checked']) == sum(
                source[k + '_reported'] in ('Y', 'partial') for k in study.FIELDS)
            assert row['result'] and row['corrections'] == '0'
