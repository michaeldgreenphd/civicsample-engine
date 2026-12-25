"""The sponsor_comparison block of industry_sponsors.json
(scripts/generate_industry_sponsors.py): each top sponsor's average trial
against other sponsors' trials in the same therapeutic areas.

Fictional sponsors and trials throughout. Expected values are worked out by
hand in the comments, not read back from the code."""
from __future__ import annotations

import json
import math
import os
import pathlib
import sys
from typing import Any

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import generate_industry_sponsors as gis  # noqa: E402

BLACK = gis.RACE_CATS.index("black_african_american")


def _trial(company: str, primary: str, black: float | None = None, *, pf: float | None = None,
           hispanic: float | None = None, secondary: str = "Any", lead: bool = True,
           log_enroll: float | None = 4.0, scope: str = "us_only") -> dict[str, Any]:
    race = None
    if black is not None:
        race = [0.0] * len(gis.RACE_CATS)
        race[BLACK], race[0] = black, 100.0 - black
    return {"company": company, "primary": primary, "secondary": secondary, "via_lead": lead,
            "race_shares": race, "eth_shares": None if hispanic is None else [hispanic, 100.0 - hispanic],
            "pf": pf, "log_enroll": log_enroll, "pcd_year": 2015, "phase": "Phase 2", "n_countries": 1,
            "scope": scope}


def test_the_difference_holds_the_area_mix_fixed_by_hand() -> None:
    mine = {"Oncology": [4.0] * 6 + [6.0] * 6, "Infectious Disease": [18.0, 22.0, 18.0, 22.0]}
    others = {"Oncology": [5.0, 7.0], "Infectious Disease": [10.0, 20.0, 30.0]}
    got = gis.matched_difference(mine, others)
    # 16 trials, 12 in oncology (others average 6) and 4 in infectious disease
    # (others average 20). Sponsor (60 + 80) / 16 = 8.75; others
    # .75 * 6 + .25 * 20 = 9.5; difference -0.75.
    assert (got["n"], got["n_unmatched"], got["mean"], got["others"], got["diff"]) == (16, 0, 8.75, 9.5, -0.75)
    # The sponsor's trials around the others' area averages: -2 six times, 0
    # six times, -2, 2, -2, 2. Sum of squares 40, less 16 * .75**2 = 31.
    # Others' averages: .75**2 * 2 / 2 + .25**2 * 100 / 3.
    se = math.sqrt(31 / 15 / 16 + 0.75 ** 2 * 2 / 2 + 0.25 ** 2 * 100 / 3)
    assert got["lo"] == round(-0.75 - 1.96 * se, 3) and got["hi"] == round(-0.75 + 1.96 * se, 3)
    assert got["status"] == "unclear"


def test_a_sponsor_with_the_same_averages_but_another_mix_shows_no_difference() -> None:
    # Every sponsor averages 5 in oncology and 20 in infectious disease. This
    # one runs mostly oncology, so its plain average (6.5) is far below theirs.
    mine = {"Oncology": [4.0, 6.0] * 9, "Infectious Disease": [19.0, 21.0]}
    others = {"Oncology": [4.0, 6.0] * 5, "Infectious Disease": [19.0, 21.0] * 45}
    got = gis.matched_difference(mine, others)
    assert got["mean"] == got["others"] == 6.5
    assert got["diff"] == 0.0 and got["status"] == "unclear"


def test_status_is_read_before_rounding() -> None:
    # 1.96 - 1.96 * 0.9999 = 0.000196: published as 0.0, and still above zero.
    got = gis._interval(1.96, 0.9999)
    assert got["lo"] == 0.0 and got["status"] == "higher"
    assert gis._interval(-1.96, 0.9999)["status"] == "lower"
    assert gis._interval(1.96, 1.0)["status"] == "unclear"


def test_an_area_no_other_sponsor_reports_in_is_counted_and_left_out() -> None:
    mine = {"Oncology": [5.0] * 12, "Pain": [90.0] * 3, "Dermatology": [50.0]}
    others = {"Oncology": [5.0, 5.0, 5.0], "Pain": [10.0]}       # one trial is no comparison
    got = gis.matched_difference(mine, others)
    assert (got["n"], got["n_unmatched"]) == (12, 4)
    assert got["mean"] == 5.0


def test_too_few_trials_gives_the_count_and_no_average() -> None:
    got = gis.matched_difference({"Oncology": [5.0] * (gis.MIN_CELL - 1)}, {"Oncology": [1.0, 2.0]})
    assert got == {"n": gis.MIN_CELL - 1, "n_unmatched": 0, "mean": None, "others": None,
                   "diff": None, "lo": None, "hi": None, "status": "too_few"}


def test_each_measure_reads_its_own_share_and_none_when_not_reported() -> None:
    m = gis.COMPARISON_MEASURES
    row = _trial("Alpha", "Oncology", 12.5, pf=48.0, hispanic=20.0, secondary="Lung Cancer")
    assert [m[k](row) for k in ("black_african_american", "hispanic_latino", "female")] == [12.5, 20.0, 48.0]
    none = _trial("Alpha", "Oncology")
    assert [m[k](none) for k in m] == [None, None, None]
    # A reported zero stays a zero.
    assert m["black_african_american"](_trial("Alpha", "Oncology", 0.0)) == 0.0
    # Sex-specific conditions leave the female measure only.
    breast = _trial("Alpha", "Oncology", 12.5, pf=99.0, hispanic=20.0, secondary="Breast Cancer")
    assert m["female"](breast) is None
    assert m["black_african_american"](breast) == 12.5 and m["hispanic_latino"](breast) == 20.0


def test_areas_and_sponsors_by_area() -> None:
    rows = ([_trial("Alpha", "Oncology", 4.0) for _ in range(12)]
            + [_trial("Alpha", "Pain", 8.0) for _ in range(3)]
            + [_trial("Beta", "Oncology", 7.0) for _ in range(10)]
            # Two people the individual-sponsor rule lists in one pooled entry.
            + [_trial("Person One", "Pain", 10.0) for _ in range(6)]
            + [_trial("Person Two", "Pain", 20.0) for _ in range(6)]
            + [_trial("Beta", "Other", 1.0) for _ in range(40)]
            + [_trial("Beta", "No disease area", 1.0) for _ in range(40)]
            + [_trial("Beta", "Oncology")])                      # race not reported
    shown = {"Alpha": 1, "Beta": 0, "Person One": 2, "Person Two": 2}
    areas = {"Oncology": 0, "Pain": 1, "Other": 2, "No disease area": 3}
    got = gis.compare_measure(rows, gis.COMPARISON_MEASURES["black_african_american"], ["Beta", "Alpha"], shown, areas)
    assert got["n"] == 117
    # Largest first; ties by name, so "No disease area" is before "Other".
    assert got["areas"] == [[3, 40, 1.0], [2, 40, 1.0], [0, 22, round((12 * 4 + 10 * 7) / 22, 1)],
                            [1, 15, round((3 * 8 + 6 * 10 + 6 * 20) / 15, 1)]]
    # The catch-all categories are never in the site's default list.
    assert got["areas_shown"] == [0, 1]
    assert got["by_area"] == [[0, 0, 10, 7.0], [0, 2, 40, 1.0], [0, 3, 40, 1.0],
                              [1, 0, 12, 4.0], [1, 1, 3, None],       # 3 trials: the count only
                              [2, 1, 12, 15.0]]                       # the pooled entry
    assert sum(r[2] for r in got["by_area"]) == got["n"]
    assert "Person" not in json.dumps(got)


def test_the_adjusted_model_is_the_one_the_other_contrasts_use() -> None:
    from test_condition_placements import _records
    rows = gis.build_cohort(_records())
    for r in rows:
        r["bucket"] = "Alpha" if r["company"] == "Alpha" else "Other Industry"
    # In those records every Alpha trial is Phase 2 or Phase 4 and no Beta trial
    # is, so the sponsor cannot be told from the phase and there is no contrast.
    assert gis.ols_contrast(rows, "Alpha") is None
    for i, r in enumerate(rows):
        r["phase"] = ("Phase 1", "Phase 2", "Phase 3", "Phase 4")[i // 2 % 4]
    # The value ols_contrast gave before sponsor_effect was split out of it.
    assert gis.ols_contrast(rows, "Alpha") == {"sponsor": "Alpha", "n": 120, "beta": -0.22,
                                               "lo": -3.78, "hi": 3.35, "p": 0.9051}
    # With one other sponsor, "every other sponsor" and "Other Industry" are the
    # same trials, and both models tell the three areas here apart, so both
    # routes must give the same difference.
    got = gis.compare_measure(rows, lambda r: r["pf"], ["Alpha"], {"Alpha": 0, "Beta": 1},
                              {p: i for i, p in enumerate(sorted({r["primary"] for r in rows}))})
    adjusted = got["sponsors"][0]["adjusted"]
    assert (round(adjusted["diff"], 2), round(adjusted["lo"], 2), round(adjusted["hi"], 2)) == (-0.22, -3.78, 3.35)
    assert (adjusted["n"], adjusted["n_model"], adjusted["status"]) == (60, 120, "unclear")


def test_the_adjusted_difference_is_null_when_it_cannot_be_fitted() -> None:
    value = gis.COMPARISON_MEASURES["black_african_american"]
    shown, areas = {"Alpha": 0, "Beta": 1}, {"Oncology": 0}
    few = [_trial("Alpha", "Oncology", 4.0 + i % 3) for i in range(20)] + [_trial("Beta", "Oncology", 5.0 + i % 3) for i in range(20)]
    assert len(few) < gis.MIN_MODEL_TRIALS
    assert gis.compare_measure(few, value, ["Alpha"], shown, areas)["sponsors"][0]["adjusted"] is None
    # Trials with no enrollment count stay in the comparison and leave the model.
    unknown_size = [_trial("Alpha", "Oncology", 4.0 + i % 3, log_enroll=None) for i in range(20)]
    beta = [_trial("Beta", "Oncology", 5.0 + i % 3, log_enroll=3.0 + i % 5) for i in range(60)]
    entry = gis.compare_measure(unknown_size + beta, value, ["Alpha"], shown, areas)["sponsors"][0]
    assert entry["n"] == 20 and entry["adjusted"] is None


def test_the_adjusted_difference_is_null_with_nobody_to_compare_against() -> None:
    value = gis.COMPARISON_MEASURES["black_african_american"]
    areas = {"Oncology": 0, "Pain": 1}
    # Only one sponsor reports the measure. Its indicator is then the intercept
    # over again, and least squares would call a constant 10% share "higher".
    alone = [_trial("Alpha", "Oncology", 10.0, log_enroll=3.0 + i % 4) for i in range(60)]
    assert gis.sponsor_effect(alone, [10.0] * 60, [True] * 60, []) is None
    assert gis.compare_measure(alone, value, ["Alpha"], {"Alpha": 0}, areas)["sponsors"][0]["adjusted"] is None
    # Others report it, but in another area: the indicator is the area flag.
    apart = ([_trial("Alpha", "Pain", 10.0 + i % 3, log_enroll=3.0 + i % 4) for i in range(30)]
             + [_trial("Beta", "Oncology", 20.0 + i % 3, log_enroll=3.0 + i % 4) for i in range(30)])
    held = [value(r) for r in apart]
    assert gis.sponsor_effect(apart, held, [r["company"] == "Alpha" for r in apart], ["Pain"]) is None
    entry = gis.compare_measure(apart, value, ["Alpha"], {"Alpha": 0, "Beta": 1}, areas)["sponsors"][0]
    assert entry["status"] == "too_few" and entry["n_unmatched"] == 30 and entry["adjusted"] is None


def test_the_adjusted_difference_flags_every_area_not_only_seven() -> None:
    # Both sponsors average 10 in Pain and 50 in Dermatology, two areas with no
    # flag of their own in the older contrasts; only the mix differs. Shares
    # are 8 and 12, or 48 and 52, so the areas are the only thing to tell apart.
    def trials(company: str, pain: int, dermatology: int) -> list[dict[str, Any]]:
        return ([_trial(company, "Pain", 8.0 + 4 * (i % 2)) for i in range(pain)]
                + [_trial(company, "Dermatology", 48.0 + 4 * (i % 2)) for i in range(dermatology)])

    rows = trials("Alpha", 90, 10) + trials("Beta", 10, 90)
    value = gis.COMPARISON_MEASURES["black_african_american"]
    assert not {"Pain", "Dermatology"} & set(gis.AREA_BY_PRIMARY)
    # With the seven flags the two areas are one, and the mix reads as a
    # difference between the sponsors: 14 against 46.
    legacy = gis.sponsor_effect(rows, [value(r) for r in rows], [r["company"] == "Alpha" for r in rows], gis.AREA_BY_PRIMARY)
    assert legacy is not None and legacy[0] == pytest.approx(-32.0)
    entry = gis.compare_measure(rows, value, ["Alpha"], {"Alpha": 0, "Beta": 1}, {"Pain": 0, "Dermatology": 1})["sponsors"][0]
    assert entry["diff"] == pytest.approx(0.0, abs=1e-9) and entry["status"] == "unclear"
    assert entry["adjusted"]["diff"] == pytest.approx(0.0, abs=1e-9) and entry["adjusted"]["status"] == "unclear"


def test_a_trial_is_grouped_by_where_it_ran() -> None:
    assert gis.location_scope({"United States"}) == "us_only"
    # The registry lists the territories as countries; they are the US here.
    assert gis.location_scope({"United States", "Puerto Rico"}) == "us_only"
    assert gis.location_scope({"Guam"}) == "us_only"
    assert gis.location_scope({"United States", "Japan"}) == "us_and_other"
    assert gis.location_scope({"Japan", "Germany"}) == "outside_us"
    # No country listed is not a trial outside the US.
    assert gis.location_scope(set()) == "none"
    assert gis.LOCATION_SCOPES == ("us_only", "us_and_other", "outside_us", "none")


def test_the_adjusted_difference_holds_the_location_fixed() -> None:
    # Both sponsors average 20 in trials run only in the US and 4 in trials run
    # outside it, each in one country, so the number of countries says nothing.
    # Alpha runs 90 of 100 trials abroad and Beta 10 of 100.
    def trials(company: str, us: int, abroad: int) -> list[dict[str, Any]]:
        return ([_trial(company, "Oncology", 18.0 + 4 * (i % 2)) for i in range(us)]
                + [_trial(company, "Oncology", 2.0 + 4 * (i % 2), scope="outside_us") for i in range(abroad)])

    rows = trials("Alpha", 10, 90) + trials("Beta", 90, 10)
    value = gis.COMPARISON_MEASURES["black_african_american"]
    held = [value(r) for r in rows]
    # Without the location, Alpha is 5.6 against 18.4.
    without = gis.sponsor_effect(rows, held, [r["company"] == "Alpha" for r in rows], [])
    assert without is not None and without[0] == pytest.approx(-12.8)
    got = gis.compare_measure(rows, value, ["Alpha"], {"Alpha": 0, "Beta": 1}, {"Oncology": 0})
    entry = got["sponsors"][0]
    # The plain difference still shows the gap; the adjusted one shows its cause.
    assert entry["diff"] == pytest.approx(-12.8) and entry["status"] == "lower"
    assert entry["adjusted"]["diff"] == pytest.approx(0.0, abs=1e-9) and entry["adjusted"]["status"] == "unclear"
    assert got["tally"]["lower"] == 1 and got["tally"]["lower_adjusted_too"] == 0
    # The averages behind it, in the order of LOCATION_SCOPES; none is a null.
    assert got["scopes"] == [["us_only", 100, 20.0], ["us_and_other", 0, None], ["outside_us", 100, 4.0], ["none", 0, None]]


def test_the_adjusted_difference_is_null_when_the_location_is_the_sponsor() -> None:
    # Alpha runs every trial abroad and nobody else does: nothing tells the two apart.
    rows = ([_trial("Alpha", "Oncology", 4.0 + i % 3, log_enroll=3.0 + i % 4, scope="outside_us") for i in range(30)]
            + [_trial("Beta", "Oncology", 20.0 + i % 3, log_enroll=3.0 + i % 4) for i in range(30)])
    entry = gis.compare_measure(rows, gis.COMPARISON_MEASURES["black_african_american"], ["Alpha"],
                                {"Alpha": 0, "Beta": 1}, {"Oncology": 0})["sponsors"][0]
    assert entry["status"] == "lower" and entry["adjusted"] is None


def test_the_older_contrasts_do_not_read_the_location() -> None:
    from test_condition_placements import _records
    rows = gis.build_cohort(_records())
    for i, r in enumerate(rows):
        r["bucket"] = "Alpha" if r["company"] == "Alpha" else "Other Industry"
        r["phase"] = ("Phase 1", "Phase 2", "Phase 3", "Phase 4")[i // 2 % 4]
    before = gis.ols_contrast(rows, "Alpha")
    for i, r in enumerate(rows):
        r["scope"] = gis.LOCATION_SCOPES[i % 3]
    assert before is not None and gis.ols_contrast(rows, "Alpha") == before


def test_lead_only_keeps_lead_trials_on_both_sides() -> None:
    rows = ([_trial("Alpha", "Oncology", 4.0) for _ in range(12)] + [_trial("Alpha", "Oncology", 40.0, lead=False) for _ in range(5)]
            + [_trial("Beta", "Oncology", 6.0) for _ in range(12)] + [_trial("Beta", "Oncology", 60.0, lead=False) for _ in range(5)])
    got = gis.sponsor_comparison(rows, ["Alpha"], {"Alpha": 0, "Beta": 1}, {"Oncology": 0})["measures"]["black_african_american"]
    assert (got["any"]["n"], got["lead"]["n"]) == (34, 24)
    lead = got["lead"]["sponsors"][0]
    assert (lead["n"], lead["mean"], lead["others"], lead["diff"]) == (12, 4.0, 6.0, -2.0)


def test_the_tally_counts_the_statuses_and_which_hold_after_adjustment() -> None:
    # Alpha is far below the others, Gamma far above; Delta has too few trials.
    # Size varies within each sponsor and says nothing about the share, so the
    # adjusted difference agrees.
    def trials(company: str, base: float, n: int) -> list[dict[str, Any]]:
        return [_trial(company, "Oncology", base + i % 3, log_enroll=3.0 + i % 4) for i in range(n)]

    rows = trials("Alpha", 1.0, 60) + trials("Beta", 20.0, 200) + trials("Gamma", 40.0, 60) + trials("Delta", 20.0, 3)
    got = gis.compare_measure(rows, gis.COMPARISON_MEASURES["black_african_american"], ["Alpha", "Gamma", "Delta"],
                              {"Alpha": 0, "Beta": 1, "Gamma": 2, "Delta": 3}, {"Oncology": 0})
    assert [s["status"] for s in got["sponsors"]] == ["lower", "higher", "too_few"]
    assert got["tally"] == {"lower": 1, "higher": 1, "unclear": 0, "too_few": 1,
                            "lower_adjusted_too": 1, "higher_adjusted_too": 1}


def test_the_generator_publishes_the_block(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_condition_placements import _records
    records = _records()
    for i, r in enumerate(records):
        r["race"] = {"reported": True, "omb_totals": {"white": 60, "black_african_american": 5 + i % 7, "asian": 3}}
        r["ethnicity"] = {"reported": i % 2 == 0, "omb_totals": {"hispanic_latino": 8 + i % 5, "not_hispanic_latino": 50}}
    monkeypatch.setattr(gis, "load_records", lambda p: ("2026-11-08T00:00:00Z", "abc1234", records))
    gis.main([str(tmp_path), "--no-placements"])
    out = json.loads((tmp_path / "industry_sponsors.json").read_text())
    block = out["sponsor_comparison"]
    assert block["version"] == 2 and block["min_cell"] == out["min_cell"]
    assert set(block["measures"]) == {"black_african_american", "hispanic_latino", "female"}
    for measure, by_role in block["measures"].items():
        assert set(by_role) == {"any", "lead"}
        for held in by_role.values():
            assert [s["sponsor"] for s in held["sponsors"]] == out["companies"][:out["top_n"]]
            for s in held["sponsors"]:
                assert list(s) == block["sponsor_fields"]
            assert sum(held["tally"][k] for k in ("lower", "higher", "unclear", "too_few")) == len(held["sponsors"])
            assert {c for c, *_ in held["by_area"]} <= set(range(len(out["companies"])))
            assert {a for a, *_ in held["areas"]} <= set(range(len(out["primaries"])))
            assert [s for s, *_ in held["scopes"]] == list(gis.LOCATION_SCOPES)
            assert sum(n for _, n, _ in held["scopes"]) == held["n"]
    # Counts agree with the trial rows published in the same file.
    race = block["measures"]["black_african_american"]["any"]
    assert race["n"] == sum(t[8] is not None for t in out["trials"]) == 120
    assert block["measures"]["hispanic_latino"]["any"]["n"] == sum(t[9] is not None for t in out["trials"]) == 60
