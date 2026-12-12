"""Offline, fictional inventories and reviews."""
from pathlib import Path

import pytest

from scripts.fda_ai_rates import rates

HEADER = 'submission_number,decision_date,panel,sex_reported,race_reported,ethnicity_reported,age_reported\n'
RAW = ('Date of Final Decision,Submission Number,Device,Company,Panel (Lead),Primary Product Code\n'
       '3/1/25,K250001,Zoom,a,Radiology,AAA\n'
       '3/1/25,K250001,Zoom,A,Radiology,AAA\n'
       '3/1/25,K250002,Zoom,A,Radiology,AAA\n')
REVIEW = 'K250001,2025-03-01,Radiology,Y,N,partial,N\n'


@pytest.fixture()
def inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    existing, new, reviewed = (tmp_path / name for name in ('raw.csv', 'new.csv', 'old.csv'))
    existing.write_text(RAW)
    new.write_text(HEADER)
    reviewed.write_text(HEADER + REVIEW)
    return existing, new, reviewed


def test_unavailable_cohort_and_unassessed_baseline(inputs: tuple[Path, Path, Path]) -> None:
    rows = rates(*inputs)
    assert len(rows) == 3 * 2 * 4
    for r in rows:
        if r['cohort'] == 'new':
            assert r['total'] is r['reviewed'] is r['N'] is r['any_pct'] is None
        else:
            assert r['total'] == 2 and r['reviewed'] == r['unassessed'] == 1
            if r['field'] == 'ethnicity':
                assert r['partial'] == 1 and r['any_pct'] == 100 and r['strict_pct'] == 0
                assert r['strict_high95'] == pytest.approx(79.3451, abs=.001)
    assert all(r['any_pct'] is None for r in rates(*inputs[:2]))


def test_field_denominators_and_grouping(inputs: tuple[Path, Path, Path]) -> None:
    inputs[1].write_text(HEADER + 'K260003,2026-04-01,Radiology,Y,N,partial,N\n'
                         'K260004,2026-04-01,Radiology,N,,N,N\n'
                         'K260005,2026-04-01,Neurology,,,,\n')
    data = {(r['group'], r['field']): r for r in rates(*inputs) if r['cohort'] == 'new'}
    for group in ('All', '2026', 'Radiology'):
        r = data[group, 'sex']
        assert r['any_pct'] == r['strict_pct'] == 50
        assert r['reviewed'] == 2 and data[group, 'race']['reviewed'] == 1
        assert r['any_low95'] == pytest.approx(9.4531, abs=.001)
        assert r['any_high95'] == pytest.approx(90.5469, abs=.001)
    assert data['2025', 'sex']['total'] == 0
    assert data['Neurology', 'age']['total'] == 1
    assert data['Neurology', 'age']['any_pct'] is None


@pytest.mark.parametrize('index,text,reason', [
    (0, RAW.replace('Zoom,a,Radiology', 'Zoom,a,Neurology'), 'conflicting'),
    (1, HEADER + REVIEW, 'both cohorts'),
    (2, HEADER + REVIEW * 2, 'duplicate'),
    (2, HEADER + REVIEW.replace('2025', '2026'), 'mismatch'),
    (2, HEADER + REVIEW.replace('partial', 'unknown'), 'invalid'),
])
def test_bad_input(inputs: tuple[Path, Path, Path], index: int, text: str, reason: str) -> None:
    inputs[index].write_text(text)
    with pytest.raises(ValueError, match=reason):
        rates(*inputs)
