"""dashboard-summary.json's firstView block: the Overview as it opens.

The site's desktop Overview opens on study type Interventional, results from
2009 on, every other filter at All; every other key of the summary counts all
study types. firstView (src/first_view.py, written last by
scripts/generate_mobile_data.py from the full records) holds that view's
numbers, so the site can paint the Overview from the summary before the study
records arrive. These tests pin:

- the rules, case by case, where they part from the obvious Python: the
  site's JavaScript truthiness for reported, ASCII digits for the results
  year, the study type compared strictly, the newest results year taken over
  every study type, and what the view leaves out counted in not_counted;
- the generator writes the block last, with the summary's own stamps, and
  stops on a record the site's code would throw on;
- parity: scripts/first_view_parity.mjs runs the site's own Overview code
  (tests/fixtures/site_overview/, an excerpt of the site's app.js and
  index.html copied unchanged) over the same records and finds every number
  of the block equal to what the site computes and paints, on records that
  carry every edge the rules decide, in files written as the weekly job
  writes them and compactly;
- the parity check fails when the block is wrong: a count moved between
  years, another filter, another run's stamps, or the block counted with
  Python's truthiness or Python's idea of a digit;
- a site change that adds a call from the Overview to a function app.js
  declares elsewhere runs it as an inert stub: a pass that names it when the
  numbers agree, exit 2 (could not run faithfully), never a mismatch, when
  they do not; every stub, the fixed ones included, also answers true in a
  second run, and the stubs whose answer the Overview reads are flipped in
  combination, so a rule that uses stubs' answers, alone or together, never
  passes.

The parity tests run node; the CI job sets node up before the Python suite.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "tests", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import split_helpers as h  # noqa: E402
from src import first_view as fv  # noqa: E402

PARITY = ROOT / "scripts" / "first_view_parity.mjs"
EXCERPT = ROOT / "tests" / "fixtures" / "site_overview"
DELETE = object()      # a change that removes the key

SUMMARY_KEYS = ["extracted_at", "pipeline_commit", "totalStudies", "cards", "raceDistribution",
                "ethnicityDistribution", "sexDistribution", "genderDistribution", "raceSubcategories",
                "ethnicitySubcategories", "byYear", "fda", "recentStudies", "sexGender", "sexGenderAnalysis"]


# ── the rules ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("value,truthy", [
    (None, False), (False, False), (True, True), (0, False), (0.0, False), (-0.0, False),
    (float("nan"), False), (1, True), (-1, True), (0.5, True), ("", False), ("0", True),
    ("false", True), ([], True), ({}, True), ([0], True), ({"reported": False}, True),
])
def test_reported_is_read_with_the_sites_javascript_truthiness(value: Any, truthy: bool) -> None:
    assert fv.js_truthy(value) is truthy
    assert fv.reports({"race": {"reported": value}}, "race") is truthy


@pytest.mark.parametrize("block", [DELETE, None, "reported", [], [{"reported": True}], 1, True, {}])
def test_a_missing_or_malformed_dimension_block_does_not_report(block: Any) -> None:
    """The site's race?.reported is undefined unless race is an object with the member."""
    record: dict[str, Any] = {} if block is DELETE else {"race": block}
    assert fv.reports(record, "race") is False


@pytest.mark.parametrize("results_date,key", [
    (DELETE, None), (None, None), ("", None), ("2024-05-01", "2024"), ("2009", "2009"),
    ("20150101", "2015"), ("201", None), ("abcd-01-01", None), (" 2015-01-01", None),
    ("+2015-01-01", None), ("0999-01-01", "0999"),
    ("\uff12\uff10\uff12\uff14-01-01", None),     # fullwidth digits: Python's isdigit and int take them
    ("\u0662\u0660\u0662\u0664-01-01", None),     # Arabic-Indic digits: so do these; JavaScript's parseInt does not
])
def test_the_results_year_is_four_ascii_digits(results_date: Any, key: str | None) -> None:
    record: dict[str, Any] = {} if results_date is DELETE else {"results_date": results_date}
    assert fv.results_year(record) == key


def _study(nct: str, results_date: Any = "2020-03-01", study_type: Any = "INTERVENTIONAL",
           race: Any = True, ethnicity: Any = False) -> dict[str, Any]:
    return {"nct_id": nct, "results_date": results_date, "study_type": study_type,
            "race": {"reported": race}, "ethnicity": {"reported": ethnicity}}


def test_the_block_counts_the_default_view_and_says_what_it_left_out() -> None:
    records = [
        _study("NCT00000001", "2009-01-05", race=True, ethnicity=True),
        _study("NCT00000002", "2009-11-30", race=True, ethnicity=False),
        _study("NCT00000003", "2010-02-01", race=False, ethnicity=True),
        _study("NCT00000004", "2010-02-01", race=False, ethnicity=False),
        _study("NCT00000005", "2026-07-01", race=True, ethnicity=True),
        _study("NCT00000006", "2027-01-15", study_type="OBSERVATIONAL"),   # the newest year, any type
        _study("NCT00000007", "2026-07-01", study_type=None),
        _study("NCT00000008", None),
        _study("NCT00000009", ""),
        _study("NCT00000010", "2008-12-31"),
        _study("NCT00000011", "n/a"),
    ]
    block = fv.first_view(records, "2026-10-04T12:09:21.454200+00:00", "d853532")
    assert block["extracted_at"] == "2026-10-04T12:09:21.454200+00:00" and block["pipeline_commit"] == "d853532"
    assert block["filter"] == {"study_type": "INTERVENTIONAL", "results_year_from": 2009,
                               "results_year_to": None, "other_filters": "none"}
    assert block["newest_results_year"] == 2027
    assert (block["trials"], block["trials_reporting_race"], block["trials_reporting_ethnicity"],
            block["trials_reporting_race_and_ethnicity"]) == (5, 3, 3, 2)
    assert block["by_results_year"] == {
        "2009": {"trials": 2, "trials_reporting_race": 2, "trials_reporting_ethnicity": 1,
                 "trials_reporting_race_and_ethnicity": 1},
        "2010": {"trials": 2, "trials_reporting_race": 0, "trials_reporting_ethnicity": 1,
                 "trials_reporting_race_and_ethnicity": 0},
        "2026": {"trials": 1, "trials_reporting_race": 1, "trials_reporting_ethnicity": 1,
                 "trials_reporting_race_and_ethnicity": 1},
    }
    assert list(block["by_results_year"]) == sorted(block["by_results_year"])
    assert "2027" not in block["by_results_year"], "a year with no interventional trial is no point on the chart"
    assert block["not_counted"] == {"no_results_date": 2, "results_year_not_from_2009": 2, "not_interventional": 2}
    assert block["trials"] + sum(block["not_counted"].values()) == len(records)
    assert block["denominators"] == {k: "trials" for k in fv.RACE_ETHNICITY}, "no parser row: no sex/gender counts"
    assert not any(k in block for k in fv.SEX_GENDER)
    assert block["about"] and all(isinstance(s, str) for s in block["about"])


def test_with_no_results_year_from_2009_the_newest_year_is_null() -> None:
    block = fv.first_view([_study("NCT00000001", "2008-05-01"), _study("NCT00000002", None)], None, None)
    assert block["newest_results_year"] is None
    assert block["trials"] == 0 and block["by_results_year"] == {}
    assert block["not_counted"] == {"no_results_date": 1, "results_year_not_from_2009": 1, "not_interventional": 0}


@pytest.mark.parametrize("results_date", [2024, 2024.0, True, False, 0, ["2024-01-01"], {"date": "2024-01-01"}])
def test_a_results_date_the_site_cannot_read_stops_the_block(results_date: Any) -> None:
    """app.js calls results_date?.substring: anything but a string or null throws there."""
    records = [_study("NCT00000001"), _study("NCT00000002", results_date)]
    with pytest.raises(fv.FirstViewError, match=r"record 2 \(NCT00000002\): results_date is a"):
        fv.first_view(records, None, None)


@pytest.mark.parametrize("record", [None, "NCT00000001", 7, []])
def test_a_record_that_is_not_an_object_stops_the_block(record: Any) -> None:
    with pytest.raises(fv.FirstViewError, match="record 1 is a"):
        fv.first_view([record], None, None)


# ── fixture records, files and runs ─────────────────────────────────────────

PATTERNS = [(True, True), (True, False), (False, True), (False, False), (True, True), (True, False)]

# One record for each edge the rules decide, on top of an ordinary counted
# record (results 2021, interventional, race reported, ethnicity not).
EDGES: list[dict[str, Any]] = [
    {"results_date": None}, {"results_date": ""}, {"results_date": DELETE},
    {"results_date": "2008-12-31"}, {"results_date": "abcd-01-01"}, {"results_date": "201"},
    {"results_date": " 2015-01-01"}, {"results_date": "0999-01-01"},
    {"results_date": "\uff12\uff10\uff12\uff14-01-01"},
    {"results_date": "20150101"}, {"results_date": "2016"},
    {"results_date": "2027-03-01", "study_type": "OBSERVATIONAL"},      # the newest year is not interventional
    {"study_type": None}, {"study_type": DELETE}, {"study_type": "interventional"},
    {"study_type": "EXPANDED_ACCESS"},
    # (A race block that is a non-empty string or list is in the unit tests only:
    # the summary's older keys already stop on one, before the block is counted.)
    {"race": DELETE}, {"race": None}, {"race": []}, {"race": {}},
    {"race": {"reported": None}}, {"race": {"reported": []}}, {"race": {"reported": {}}},
    {"race": {"reported": "false"}}, {"race": {"reported": ""}}, {"race": {"reported": 0}},
    {"race": {"reported": 1}},
    {"ethnicity": {"reported": []}}, {"ethnicity": DELETE}, {"ethnicity": {"reported": "0"}},
    # brackets, braces, commas, quotes and backslashes inside strings, for the item reader
    {"brief_title": 'He said "[x]" {y}, \\ then ] } , [ {', "official_title": "\\\"]},"},
]


def _records(n_counted: int) -> list[dict[str, Any]]:
    """Whole records (the extractor's own output, h.whole_records): n_counted in the
    default view across 2009-2026 with a mix of reporting, then one per edge."""
    base = h.whole_records(h.ids(4))
    out: list[dict[str, Any]] = []

    def add(changes: dict[str, Any]) -> None:
        r = copy.deepcopy(base[len(out) % len(base)])
        r["nct_id"] = f"NCT{30000000 + len(out):08d}"
        for key, value in changes.items():
            if value is DELETE:
                r.pop(key, None)
            else:
                r[key] = value
        out.append(r)

    for i in range(n_counted):
        race, eth = PATTERNS[(i + i // 18) % len(PATTERNS)]
        b = base[len(out) % len(base)]
        add({"results_date": f"{2009 + (i * 5) % 18}-{1 + i % 12:02d}-15", "study_type": "INTERVENTIONAL",
             "race": dict(b["race"], reported=race), "ethnicity": dict(b["ethnicity"], reported=eth)})
    for edge in EDGES:
        b = base[len(out) % len(base)]
        add({"results_date": "2021-06-01", "study_type": "INTERVENTIONAL",
             "race": dict(b["race"], reported=True), "ethnicity": dict(b["ethnicity"], reported=False), **edge})
    return out


def _write_compact(path: pathlib.Path, records: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps({"data": records, **h.STAMPS}, separators=(",", ":"), ensure_ascii=False),
                    encoding="utf-8")


def _summarise(tmp: pathlib.Path, records_file: pathlib.Path) -> pathlib.Path:
    """scripts/generate_mobile_data.py on the full records, as the weekly job runs it."""
    out = tmp / "dashboard-summary.json"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_mobile_data.py"),
                        "--demographics", str(records_file), "--table", str(tmp / "absent.csv.gz"),
                        "--out", str(out)], cwd=tmp, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    return out


def _node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.fail("node is not on PATH: the first-view parity runs the site's own JavaScript "
                    "(CI sets node up before the Python suite)")
    return node


def _parity(records_file: pathlib.Path, summary_file: pathlib.Path, *extra: str) -> tuple[int, dict[str, Any]]:
    r = subprocess.run([_node(), str(PARITY), "--records", str(records_file), "--summary", str(summary_file), *extra],
                       capture_output=True, text=True)
    assert r.returncode in (0, 1), f"the parity check could not run:\n{r.stderr[-3000:]}"
    return r.returncode, json.loads(r.stdout)


def _case(tmp: pathlib.Path, records: list[dict[str, Any]], compact: bool = False) -> tuple[pathlib.Path, pathlib.Path]:
    tmp.mkdir(parents=True, exist_ok=True)
    if compact:
        records_file = tmp / "demographics.json"
        _write_compact(records_file, records)
    else:
        records_file = tmp / "demographics.json.gz"
        h.write_full(records_file, records)              # indent=2, gzipped: the release's form
    return records_file, _summarise(tmp, records_file)


@pytest.fixture(scope="module")
def counted(tmp_path_factory: pytest.TempPathFactory) -> tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]:
    """The main case: over 100 trials in the view, every edge, written as the release is."""
    records = _records(120)
    records_file, summary_file = _case(tmp_path_factory.mktemp("first_view"), records)
    return records_file, summary_file, records


# ── the generator ───────────────────────────────────────────────────────────

def test_the_generator_writes_the_block_last_with_the_summarys_stamps(counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    _, summary_file, records = counted
    summary = json.loads(summary_file.read_text())
    assert list(summary) == SUMMARY_KEYS + ["firstView"], "the existing keys keep their order; firstView comes last"
    block = summary["firstView"]
    assert (block["extracted_at"], block["pipeline_commit"]) == (summary["extracted_at"], summary["pipeline_commit"]) \
        == (h.STAMPS["extracted_at"], h.STAMPS["pipeline_commit"])
    assert block == json.loads(json.dumps(fv.first_view(records, h.STAMPS["extracted_at"], h.STAMPS["pipeline_commit"])))
    assert block["trials"] + sum(block["not_counted"].values()) == summary["totalStudies"] == len(records)
    assert block["newest_results_year"] == 2027
    assert block["not_counted"] == {"no_results_date": 3, "results_year_not_from_2009": 6, "not_interventional": 5}


def test_the_race_distribution_carries_the_ethnicity_rows_part_of_unknown(tmp_path: pathlib.Path) -> None:
    """raceDistribution.unknown_ethnicity_only sums race.unknown_ethnicity_only
    over the trials that report race. It is a part of unknown_not_reported,
    which keeps its whole sum; a record without the field adds 0."""
    records = [r for r in _records(40) if isinstance(r.get("race"), dict)
               and isinstance(r["race"].get("omb_totals"), dict)][:12]
    assert len(records) == 12
    parts = [5, 0, 3, 0, 7, 0, 0, 2, 0, 0, 0, 0]
    for r, part in zip(records, parts):
        r["race"] = dict(r["race"], omb_totals=dict(r["race"]["omb_totals"]))
        if part:
            r["race"]["unknown_ethnicity_only"] = part
            r["race"]["omb_totals"]["unknown_not_reported"] = (r["race"]["omb_totals"].get("unknown_not_reported") or 0) + part
        else:
            r["race"].pop("unknown_ethnicity_only", None)
    for r in records:
        r["race"]["reported"] = True
    records[4]["race"]["reported"] = False            # a trial that does not report race adds nothing
    _, summary_file = _case(tmp_path, records)
    dist = json.loads(summary_file.read_text())["raceDistribution"]
    reporting = [r for r in records if r["race"].get("reported")]
    assert dist["unknown_ethnicity_only"] == sum(r["race"].get("unknown_ethnicity_only", 0) for r in reporting) == 10
    assert dist["unknown_not_reported"] == sum(r["race"]["omb_totals"].get("unknown_not_reported") or 0 for r in reporting)
    assert dist["unknown_ethnicity_only"] <= dist["unknown_not_reported"]
def test_summary_rows_carry_the_ethnicity_rows_part_of_race_unknown(tmp_path: pathlib.Path) -> None:
    """A recent-study row's race block carries race.unknown_ethnicity_only
    when the record has it, so the site's phone pop-up can split unknown; an
    older record's row has no such key, and a row not reporting race has
    only reported False."""
    records = [r for r in _records(40) if isinstance(r.get("race"), dict)
               and isinstance(r["race"].get("omb_totals"), dict)][:6]
    for i, r in enumerate(records):
        r["race"] = dict(r["race"], reported=True)
        # This test is about unknown_ethnicity_only alone; mena_in_white rides
        # the same way (test_summary_rows_carry_the_mena_part_of_white).
        r["race"].pop("mena_in_white", None)
        if i < 2:
            r["race"]["unknown_ethnicity_only"] = 4 - i
        else:
            r["race"].pop("unknown_ethnicity_only", None)
        r["results_date"] = f"2024-0{i + 1}-15"       # every one inside the recent list
    records[5]["race"]["reported"] = False
    _, summary_file = _case(tmp_path, records)
    rows = {row["nct_id"]: row["race"] for row in json.loads(summary_file.read_text())["recentStudies"]}
    by_id = {r["nct_id"]: r for r in records}
    for nct, race in rows.items():
        src = by_id[nct]["race"]
        if not src.get("reported"):
            assert race == {"reported": False}
        elif "unknown_ethnicity_only" in src:
            assert race == {"reported": True, "omb_totals": src["omb_totals"],
                            "unknown_ethnicity_only": src["unknown_ethnicity_only"]}
        else:
            assert race == {"reported": True, "omb_totals": src["omb_totals"]}
    assert sum("unknown_ethnicity_only" in r for r in rows.values()) == 2


def test_the_race_distribution_carries_the_mena_part_of_white(tmp_path: pathlib.Path) -> None:
    """raceDistribution.mena_in_white sums race.mena_in_white over the trials
    that report race. It is a part of white, which keeps its whole sum; a
    record without the field adds 0."""
    records = [r for r in _records(40) if isinstance(r.get("race"), dict)
               and isinstance(r["race"].get("omb_totals"), dict)][:10]
    assert len(records) == 10
    parts = [4, 0, 9, 0, 6, 0, 0, 1, 0, 0]
    for r, part in zip(records, parts):
        r["race"] = dict(r["race"], omb_totals=dict(r["race"]["omb_totals"]), reported=True)
        if part:
            r["race"]["mena_in_white"] = part
            r["race"]["omb_totals"]["white"] = (r["race"]["omb_totals"].get("white") or 0) + part
        else:
            r["race"].pop("mena_in_white", None)
    records[4]["race"]["reported"] = False            # a trial that does not report race adds nothing
    _, summary_file = _case(tmp_path, records)
    dist = json.loads(summary_file.read_text())["raceDistribution"]
    reporting = [r for r in records if r["race"].get("reported")]
    assert dist["mena_in_white"] == sum(r["race"].get("mena_in_white", 0) for r in reporting) == 14
    assert dist["white"] == sum(r["race"]["omb_totals"].get("white") or 0 for r in reporting)
    assert dist["mena_in_white"] <= dist["white"]


def test_summary_rows_carry_the_mena_part_of_white(tmp_path: pathlib.Path) -> None:
    """A recent-study row's race block carries race.mena_in_white when the
    record has it; an older record's row has no such key."""
    records = [r for r in _records(40) if isinstance(r.get("race"), dict)
               and isinstance(r["race"].get("omb_totals"), dict)][:4]
    for i, r in enumerate(records):
        r["race"] = dict(r["race"], reported=True)
        r["race"].pop("unknown_ethnicity_only", None)
        if i < 2:
            r["race"]["mena_in_white"] = i
        else:
            r["race"].pop("mena_in_white", None)
        r["results_date"] = f"2024-0{i + 1}-15"
    _, summary_file = _case(tmp_path, records)
    rows = {row["nct_id"]: row["race"] for row in json.loads(summary_file.read_text())["recentStudies"]}
    by_id = {r["nct_id"]: r for r in records}
    for nct, race in rows.items():
        src = by_id[nct]["race"]
        if "mena_in_white" in src:
            assert race["mena_in_white"] == src["mena_in_white"]
        else:
            assert "mena_in_white" not in race
    assert sum("mena_in_white" in r for r in rows.values()) == 2


def test_the_generator_stops_on_a_results_date_the_site_cannot_read(tmp_path: pathlib.Path) -> None:
    records = _records(4)
    records[2]["results_date"] = 20200301
    records_file = tmp_path / "demographics.json"
    h.write_full(records_file, records)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_mobile_data.py"),
                        "--demographics", str(records_file), "--table", str(tmp_path / "absent.csv.gz"),
                        "--out", str(tmp_path / "summary.json")], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode != 0
    assert "results_date is a int" in r.stderr
    assert not (tmp_path / "summary.json").exists()


# ── parity with the site's own code ─────────────────────────────────────────

def _assert_parity(code: int, report: dict[str, Any], block: dict[str, Any]) -> None:
    assert code == 0 and report["ok"], json.dumps(report["mismatches"], indent=1)[:4000]
    site = report["site"]
    # The sex/gender counts are checked only on a site that paints them; the
    # vendored excerpt (site main) does not yet, and says so.
    checked = report["sex_gender_checked"]
    names = [*fv.RACE_ETHNICITY, *(fv.SEX_GENDER if checked else ())]
    for k in ["trials", *names]:
        assert site[k] == block[k]
    assert site["newest_results_year"] == block["newest_results_year"]
    for year, c in block["by_results_year"].items():
        assert {k: site["by_results_year"][year][k] for k in ["trials", *names]} == {k: c[k] for k in ["trials", *names]}
    # 40 checks of the view, and one for each year it shows; on a site that
    # paints sex/gender, 4 counts, 8 rows painted twice, its Sex and Gender
    # trend lines, and one more per year.
    per_year = 2 if checked else 1
    assert report["checked"] == 40 + (4 + 16 + 2 if checked else 0) + per_year * len(block["by_results_year"])


def test_the_block_is_what_the_sites_own_code_counts_and_paints(counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    records_file, summary_file, _ = counted
    block = json.loads(summary_file.read_text())["firstView"]
    code, report = _parity(records_file, summary_file)
    _assert_parity(code, report, block)
    assert report["site_code"].startswith("michaeldgreenphd/clinical-trial-populations@")
    painted = report["site"]["painted"]
    assert "</strong> of these trials report race" in painted["finding-headline"]
    assert "-point gap" in painted["finding-context"]
    assert painted["stat-sub-total"] == "results posted 2009\u20132027", "the window ends at the newest year of any study type"
    assert "<b>interventional</b>" in painted["filter-summary-text"]


@pytest.mark.parametrize("case,finding", [
    ("under_100_trials", "Too few trials to state a rate"),
    ("no_trials", "Widen the year range or clear a filter"),
    ("no_results_year_from_2009", "Widen the year range or clear a filter"),
    ("compact_plain_file", "-point gap"),
])
def test_parity_holds_on_every_branch_the_overview_paints(tmp_path: pathlib.Path, case: str, finding: str) -> None:
    builders: dict[str, Callable[[], list[dict[str, Any]]]] = {
        "under_100_trials": lambda: _records(20),
        "no_trials": lambda: [dict(r, study_type="OBSERVATIONAL") for r in _records(30)],
        "no_results_year_from_2009": lambda: [dict(r, results_date="2008-01-01") for r in _records(10)],
        "compact_plain_file": lambda: _records(120),
    }
    records_file, summary_file = _case(tmp_path, builders[case](), compact=case == "compact_plain_file")
    block = json.loads(summary_file.read_text())["firstView"]
    code, report = _parity(records_file, summary_file)
    assert code == 0 and report["ok"], json.dumps(report["mismatches"], indent=1)[:4000]
    for k in ["trials", *fv.RACE_ETHNICITY]:
        assert report["site"][k] == block[k]
    assert finding in report["site"]["painted"]["finding-context"]
    if case == "no_results_year_from_2009":
        assert block["newest_results_year"] is None and report["site"]["newest_results_year"] is None


# ── the parity check fails when the block is wrong ──────────────────────────

def _mutated(tmp: pathlib.Path, summary_file: pathlib.Path, change: Callable[[dict[str, Any]], None]) -> pathlib.Path:
    summary = json.loads(summary_file.read_text())
    change(summary)
    out = tmp / "dashboard-summary.json"
    out.write_text(json.dumps(summary, separators=(",", ":")))
    return out


def _move_one_race_trial(s: dict[str, Any]) -> None:
    """2016's race count down one and 2017's up one: totals and sums still agree."""
    years = s["firstView"]["by_results_year"]
    years["2016"]["trials_reporting_race"] -= 1
    years["2017"]["trials_reporting_race"] += 1


@pytest.mark.parametrize("change,expected", [
    (_move_one_race_trial, {"counts in 2016", "counts in 2017", "painted: the trend chart's Race series"}),
    (lambda s: s["firstView"]["filter"].update(study_type="OBSERVATIONAL"), {"filter: study type"}),
    (lambda s: s["firstView"]["filter"].update(results_year_to=2026), {"filter: the year window"}),
    (lambda s: s["firstView"]["filter"].update(other_filters="sponsor INDUSTRY"),
     {"filter: every other control is at no filter"}),
    (lambda s: s["firstView"].update(newest_results_year=2026),
     {"filter: the newest results year", "filter: the slider shows results_year_from to newest_results_year"}),
    (lambda s: s["firstView"].update(extracted_at="2026-09-27T11:49:53+00:00"),
     {"stamps: the records, the block and the summary are one run"}),
    (lambda s: s["firstView"]["not_counted"].update(no_results_date=0, not_interventional=8),
     {"absence: no results date", "absence: not interventional, by the site's filter with study type All"}),
])
def test_the_parity_check_names_what_the_block_gets_wrong(tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]],
                                                          change: Callable[[dict[str, Any]], None], expected: set[str]) -> None:
    records_file, summary_file, _ = counted
    code, report = _parity(records_file, _mutated(tmp_path, summary_file, change))
    assert code == 1 and not report["ok"]
    assert {m["check"] for m in report["mismatches"]} == expected


def test_the_fixture_catches_the_block_counted_with_pythons_truthiness(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch,
                                                                       counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """reported: [] or {} or "false" counts on the site; Python's bool says no."""
    records_file, summary_file, records = counted
    monkeypatch.setattr(fv, "js_truthy", bool)
    block = json.loads(json.dumps(fv.first_view(records, h.STAMPS["extracted_at"], h.STAMPS["pipeline_commit"])))
    code, report = _parity(records_file, _mutated(tmp_path, summary_file, lambda s: s.update(firstView=block)))
    assert code == 1
    failed = {m["check"] for m in report["mismatches"]}
    assert {"counts: trials_reporting_race", "counts: trials_reporting_ethnicity", "counts in 2021"} <= failed


def test_the_fixture_catches_the_block_counted_with_pythons_digits(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch,
                                                                   counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """Fullwidth digits are digits to str.isdigit and int(); parseInt reads NaN."""
    records_file, summary_file, records = counted

    def unicode_year(record: dict[str, Any], where: str = "") -> str | None:
        head = (record.get("results_date") or "")[:4]
        return str(int(head)) if len(head) == 4 and head.isdigit() else None

    monkeypatch.setattr(fv, "results_year", unicode_year)
    block = json.loads(json.dumps(fv.first_view(records, h.STAMPS["extracted_at"], h.STAMPS["pipeline_commit"])))
    code, report = _parity(records_file, _mutated(tmp_path, summary_file, lambda s: s.update(firstView=block)))
    assert code == 1
    failed = {m["check"] for m in report["mismatches"]}
    assert {"counts: trials", "counts in 2024"} <= failed


# ── the vendored site code ──────────────────────────────────────────────────

def test_the_vendored_excerpt_is_the_sites_code_unchanged(tmp_path: pathlib.Path) -> None:
    """The excerpt is the pieces the check slices, written by its --excerpt mode and
    nothing else: writing it again from itself gives the same bytes. Its first line
    names the site commit it was copied from."""
    app = (EXCERPT / "app_overview.js").read_text(encoding="utf-8")
    source = re.search(r"^// Copied unchanged from (.+?):$", app, re.M)
    assert source and re.fullmatch(r"michaeldgreenphd/clinical-trial-populations@[0-9a-f]{40}", source.group(1))
    r = subprocess.run([_node(), str(PARITY), "--excerpt", "--app", str(EXCERPT / "app_overview.js"),
                        "--index", str(EXCERPT / "index_overview.html"), "--source", source.group(1),
                        "--out-dir", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    for name in ("app_overview.js", "index_overview.html"):
        assert (tmp_path / name).read_bytes() == (EXCERPT / name).read_bytes(), name


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pins() -> dict[str, Any]:
    return json.loads((EXCERPT / "SOURCE.json").read_text(encoding="utf-8"))


def test_the_vendored_excerpt_is_what_its_pins_say(tmp_path: pathlib.Path) -> None:
    """SOURCE.json, written by --excerpt with the excerpt, pins the excerpt's bytes:
    an edit to either file, however it keeps the pieces sliceable, fails here
    unless SOURCE.json is changed too, in plain sight."""
    pins = _pins()
    header = re.search(r"^// Copied unchanged from (.+?):$", (EXCERPT / "app_overview.js").read_text(encoding="utf-8"), re.M)
    assert header and header.group(1) == pins["source"], "the excerpt and SOURCE.json name different site commits"
    for name, digest in pins["excerpt"].items():
        assert _sha256((EXCERPT / name).read_bytes()) == digest, f"{name} is not the excerpt SOURCE.json pins"


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as resp:      # noqa: S310 (a fixed https host)
        return resp.read()


def test_the_vendored_excerpt_is_the_site_at_the_commit_it_names(tmp_path: pathlib.Path) -> None:
    """The authoritative check: the site's own app.js and index.html at the pinned
    commit (the site repository is public) have the pinned digests, and --excerpt
    run on them writes the vendored excerpt byte for byte. CI must reach GitHub;
    offline, outside CI, the test is skipped."""
    pins = _pins()
    repo, commit = pins["source"].split("@")
    assert re.fullmatch(r"michaeldgreenphd/clinical-trial-populations", repo) and re.fullmatch(r"[0-9a-f]{40}", commit)
    site = tmp_path / "site"
    site.mkdir()
    for name in ("app.js", "index.html"):
        try:
            data = _fetch(f"https://raw.githubusercontent.com/{repo}/{commit}/{name}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if os.environ.get("CI"):
                pytest.fail(f"cannot fetch the site's {name} at {commit} to check the excerpt: {e}")
            pytest.skip(f"offline: cannot fetch the site's {name} at {commit} ({e})")
        assert _sha256(data) == pins["site_files"][name], f"the site's {name} at {commit} is not the file SOURCE.json pins"
        (site / name).write_bytes(data)
    out = tmp_path / "excerpt"
    r = subprocess.run([_node(), str(PARITY), "--excerpt", "--app", str(site / "app.js"), "--index", str(site / "index.html"),
                        "--source", pins["source"], "--out-dir", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    for name in ("app_overview.js", "index_overview.html", "SOURCE.json"):
        assert (out / name).read_bytes() == (EXCERPT / name).read_bytes(), f"{name} is not what the site's commit gives"


def test_the_check_reads_a_weeks_file_item_by_item(tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """A week's full records are ~1.3 GB, over V8's string limit: the check never
    holds the file as one string, and reads the same records either way it is written."""
    _, summary_file, records = counted
    reordered = tmp_path / "demographics.json.gz"
    with gzip.open(reordered, "wt", encoding="utf-8") as f:     # data first, stamps after, other members around it
        json.dump({"note": ["[", "{"], "data": records, **h.STAMPS, "tail": {"data": []}}, f, indent=1)
    code, report = _parity(reordered, summary_file)
    assert code == 0 and report["ok"], json.dumps(report["mismatches"], indent=1)[:2000]
    assert report["records"]["count"] == len(records)
    assert (report["records"]["extracted_at"], report["records"]["pipeline_commit"]) == \
        (h.STAMPS["extracted_at"], h.STAMPS["pipeline_commit"])


# ── the records cut to what the block reads (the publish gate's recount) ────

def test_the_cut_records_count_as_the_whole_ones(counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """scripts/check_site_contract.py holds a week's records cut to fv.READS:
    every edge the rules decide counts the same cut as whole."""
    _, _, records = counted
    cut = [fv.essentials(r) for r in records]
    assert fv.first_view(cut, "a", "b") == fv.first_view(records, "a", "b")
    assert all(set(c) <= {p.split(".")[0] for p in fv.READS} for c in cut)


@pytest.mark.parametrize("record,cut", [
    ({"nct_id": "NCT1", "results_date": None, "study_type": "X", "phase": "P1"},
     {"nct_id": "NCT1", "results_date": None, "study_type": "X"}),
    ({}, {}),
    ({"race": {"reported": [], "omb_totals": {}}, "ethnicity": {"omb_totals": {}}},
     {"race": {"reported": []}, "ethnicity": {}}),
    ({"race": "reported", "ethnicity": [{"reported": True}]}, {"race": "reported", "ethnicity": [{"reported": True}]}),
    ({"race": None}, {"race": None}),
])
def test_the_cut_keeps_absence_and_shape(record: dict[str, Any], cut: dict[str, Any]) -> None:
    assert fv.essentials(record) == cut
    assert fv.reports(fv.essentials(record), "race") is fv.reports(record, "race")
    assert fv.reports(fv.essentials(record), "ethnicity") is fv.reports(record, "ethnicity")


@pytest.mark.parametrize("record", [None, "NCT00000001", 7, []])
def test_a_record_that_is_not_an_object_is_cut_to_itself_and_still_refused(record: Any) -> None:
    assert fv.essentials(record) is record
    with pytest.raises(fv.FirstViewError, match="record 1 is a"):
        fv.first_view([fv.essentials(record)], None, None)


# ── a site change the parity does not run: stubbed, and said so ─────────────

# Where a routine site PR adds one more call: the summary path, the desktop
# path, and initFilters. Each anchor is a line the excerpt has once.
_NEW_CALLS = {
    "summary_path": ("        sgAfterRender(stub);\n", "        sgAfterRender(stub);\n        {call}(stub);\n"),
    "desktop_path": ("    renderReportingTrends(filtered);\n", "    renderReportingTrends(filtered);\n    {call}(filtered);\n"),
    "init_filters": ("function initFilters() {\n", "function initFilters() {\n    {call}();\n"),
}
# The helper, declared elsewhere in app.js, in each form the scan recognises.
_NEW_HELPERS = {
    "function": "function {call}(rows) {{\n    return rows ? rows.length : 0;\n}}\n",
    "async_function": "async function {call}(rows) {{\n    return rows;\n}}\n",
    "arrow_const": "const {call} = (rows) => rows;\n",
    "bare_arrow_let": "let {call} = rows => rows;\n",
    "function_expression_const": "const {call} = function (rows) {{\n    return rows;\n}};\n",
}
_DESKTOP_RACE = "    const raceCount = filtered.filter(s => s.race?.reported).length;\n"


def _excerpt_app() -> str:
    return (EXCERPT / "app_overview.js").read_text(encoding="utf-8")


def _write_app(tmp: pathlib.Path, app: str) -> pathlib.Path:
    tmp.mkdir(parents=True, exist_ok=True)
    out = tmp / "app.js"
    out.write_text(app, encoding="utf-8")
    return out


def _with_call(app: str, where: str, call: str) -> str:
    anchor, replacement = _NEW_CALLS[where]
    assert app.count(anchor) == 1, f"the excerpt no longer has one {anchor!r}"
    return app.replace(anchor, replacement.replace("{call}", call))


def _site_with_a_new_call(tmp: pathlib.Path, where: str, helper: str | None,
                          call: str = "renderTrialPhaseMix") -> pathlib.Path:
    """The vendored excerpt with one more call in a function the parity slices,
    and (unless helper is None) that function declared elsewhere in app.js."""
    app = _with_call(_excerpt_app(), where, call)
    if helper is not None:
        app += "\n" + _NEW_HELPERS[helper].format(call=call)
    return _write_app(tmp, app)


def _run_parity(records_file: pathlib.Path, summary_file: pathlib.Path,
                app: pathlib.Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([_node(), str(PARITY), "--records", str(records_file), "--summary", str(summary_file),
                           "--app", str(app), "--index", str(EXCERPT / "index_overview.html")],
                          capture_output=True, text=True)


@pytest.mark.parametrize("helper", sorted(_NEW_HELPERS))
@pytest.mark.parametrize("where", sorted(_NEW_CALLS))
def test_a_new_call_to_a_helper_defined_elsewhere_in_app_js_passes_and_is_named(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]],
        where: str, helper: str) -> None:
    """A site PR that adds a chart to the Overview adds one more call, from a
    function the parity runs, to a function app.js declares elsewhere. Until
    2026-10 that stopped the weekly push (exit 2, "is not defined") though the
    numbers agreed. The helper now runs as an inert stub; the numbers still
    agree, so the check passes and names what it stubbed."""
    records_file, summary_file, _ = counted
    r = _run_parity(records_file, summary_file, _site_with_a_new_call(tmp_path, where, helper))
    assert r.returncode == 0, r.stderr[-3000:]
    report = json.loads(r.stdout)
    _assert_parity(0, report, json.loads(summary_file.read_text())["firstView"])
    assert report["site_functions_stubbed"] == ["renderTrialPhaseMix"] and report["could_not_run"] is None
    assert ("first_view_parity: note: the Overview now calls renderTrialPhaseMix, which the parity does not run; "
            "it ran as an inert stub, and the numbers agree whether it returns nothing or true.") in r.stderr


def test_the_sites_code_unchanged_stubs_nothing_and_says_nothing(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """The excerpt as vendored, and the excerpt with functions declared
    elsewhere that the Overview does not call (as the site's whole app.js
    has hundreds): nothing is stubbed that runs, and nothing is printed."""
    records_file, summary_file, _ = counted
    block = json.loads(summary_file.read_text())["firstView"]
    unused = "".join(h.format(call=f"unused{i}") for i, h in enumerate(_NEW_HELPERS.values()))
    for app in (EXCERPT / "app_overview.js", _write_app(tmp_path, _excerpt_app() + "\n" + unused)):
        r = _run_parity(records_file, summary_file, app)
        assert r.returncode == 0 and r.stderr == "", r.stderr[-3000:]
        report = json.loads(r.stdout)
        _assert_parity(0, report, block)
        assert report["site_functions_stubbed"] == [] and report["could_not_run"] is None
        # The fixed stubs the default view always calls ran, tracked, and
        # their answers were flipped without changing the Overview.
        assert {"sgApplyMode", "sgAfterRender", "updateActiveFilters", "populateConditionsDropdown",
                "renderRaceDistribution"} <= set(report["predeclared_stubs_run"])
        assert report["answer_matters_for"] == []
        # Every call the excerpt makes to a stub throws the answer away, so
        # no stub is flipped in combination: the weekly run costs two runs.
        assert report["answer_read_from"] == []


# A stub that changes a number: the helper decides what the Overview paints,
# so with it inert the site's own two paths disagree.
_NUMBER_CHANGES = {
    # the race count's test moved into a helper of its own
    "counts_the_race_tile": (
        lambda app: app.replace(_DESKTOP_RACE, "    const raceCount = filtered.filter(s => reportsRace(s)).length;\n"),
        "function reportsRace(study) {\n    return !!study.race?.reported;\n}\n",
        "reportsRace"),
    # #race-reporting rewritten from what a helper returns
    "rewrites_race_reporting": (
        lambda app: _with_call(app, "desktop_path", "renderTrialPhaseMix").replace(
            "    renderTrialPhaseMix(filtered);\n",
            "    document.getElementById('race-reporting').textContent = formatRaceTile(raceCount, filtered.length);\n"),
        "const formatRaceTile = (n, total) => `${((n / total) * 100).toFixed(1)}%`;\n",
        "formatRaceTile"),
}


@pytest.mark.parametrize("change", sorted(_NUMBER_CHANGES))
def test_a_stub_that_changes_a_number_is_could_not_run_never_a_mismatch(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]], change: str) -> None:
    """With the helper inert the numbers differ, but the block is right: the
    difference is the stub's. That is exit 2, naming the helper, never exit 1,
    which would say the engine's numbers are wrong. The push is blocked
    either way."""
    records_file, summary_file, _ = counted
    edit, helper, name = _NUMBER_CHANGES[change]
    app = edit(_excerpt_app())
    assert app != _excerpt_app()
    r = _run_parity(records_file, summary_file, _write_app(tmp_path, app + "\n" + helper))
    assert r.returncode == 2, r.stdout[-2000:] + r.stderr[-2000:]
    report = json.loads(r.stdout)
    assert not report["ok"] and report["mismatches"] and report["site_functions_stubbed"] == [name]
    assert report["could_not_run"].startswith(f"the Overview now calls {name}, which the parity does not run: ")
    assert f"first_view_parity: could not run faithfully: the Overview now calls {name}," in r.stderr
    assert any(m["check"].startswith(("counts", "painted")) for m in report["mismatches"])


def test_a_site_error_after_a_stub_ran_names_the_stub(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """The site code using what the stub returned (undefined) throws: exit 2,
    and the message says which stub stood in."""
    records_file, summary_file, _ = counted
    app = _with_call(_excerpt_app(), "desktop_path", "renderTrialPhaseMix").replace(
        "    renderTrialPhaseMix(filtered);\n", "    renderTrialPhaseMix(filtered).forEach(() => {});\n")
    r = _run_parity(records_file, summary_file, _write_app(tmp_path, app + "\n" + _NEW_HELPERS["function"].format(
        call="renderTrialPhaseMix")))
    assert r.returncode == 2 and r.stdout == ""
    assert ("first_view_parity: could not run faithfully: the Overview now calls renderTrialPhaseMix, which the "
            "parity does not run, and the site code then threw: ") in r.stderr


# A new rule in the counting path, written through a helper declared
# elsewhere in app.js. Stubbed to return nothing, the helper's answer is a
# no-op (nothing is excluded, nothing suppressed), so the site's numbers would
# match a block that never applied the rule. Each is [anchor, the rule inline,
# the rule through the helper, the helper's name]. The inline rule leaves out
# the trials whose NCT number ends in an even digit, so it changes the numbers.
_YEAR_TEST = "        if (isNaN(year) || year < yearStart || year > yearEnd) return false;\n"
_RULES = {
    # a default-view exclusion in getFilteredData
    "excluded_in_getFilteredData": (
        _YEAR_TEST,
        _YEAR_TEST + "        if (/[02468]$/.test(String(study.nct_id))) return false;\n",
        _YEAR_TEST + "        if (isWithdrawnStudy(study)) return false;\n",
        "isWithdrawnStudy"),
    # a suppression in renderDashboard's desktop race count
    "suppressed_in_the_race_count": (
        _DESKTOP_RACE,
        "    const raceCount = filtered.filter(s => s.race?.reported && !/[02468]$/.test(String(s.nct_id))).length;\n",
        "    const raceCount = filtered.filter(s => s.race?.reported && !isSuppressed(s)).length;\n",
        "isSuppressed"),
}


@pytest.mark.parametrize("rule", sorted(_RULES))
def test_a_new_rule_through_a_helper_whose_inert_answer_is_a_no_op_never_passes(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]], rule: str) -> None:
    """The defect the gate exists to catch, written through a helper: the
    inline rule is a mismatch (exit 1); the same rule through a helper must
    not pass on the stub's undefined. The parity reruns the site code with
    the stubs answering true, the Overview changes, so it could not run
    faithfully (exit 2, naming the helper). Until this the helper form exited
    0 and the weekly push went ahead with numbers the page would not draw."""
    records_file, summary_file, _ = counted
    anchor, inline, via_helper, name = _RULES[rule]
    app = _excerpt_app()
    assert app.count(anchor) == 1, f"the excerpt no longer has one {anchor!r}"
    r = _run_parity(records_file, summary_file, _write_app(tmp_path / "inline", app.replace(anchor, inline)))
    assert r.returncode == 1, r.stderr[-2000:]
    helper = f"\nfunction {name}(study) {{\n    return /[02468]$/.test(String(study.nct_id));\n}}\n"
    r = _run_parity(records_file, summary_file, _write_app(tmp_path / "helper", app.replace(anchor, via_helper) + helper))
    assert r.returncode == 2, r.stdout[-2000:] + r.stderr[-2000:]
    report = json.loads(r.stdout)
    assert not report["ok"] and report["site_functions_stubbed"] == [name]
    assert report["mismatches"] == [] and report["answer_matters_for"] == [name], "named alone, not the fixed stubs"
    assert report["could_not_run"].startswith(
        f"the Overview now calls {name}, which the parity does not run: the numbers agree with it stubbed to "
        "return nothing, but the Overview changes when it returns true instead (first difference: ")
    assert f"first_view_parity: could not run faithfully: the Overview now calls {name}," in r.stderr


def test_a_new_rule_that_keeps_on_a_true_answer_never_passes_either(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """The other polarity, `if (!helper(study)) return false;`: on the stub's
    undefined every record is left out, so the numbers differ and it could
    not run faithfully (exit 2), as before the rerun was added."""
    records_file, summary_file, _ = counted
    app = _excerpt_app().replace(_YEAR_TEST, _YEAR_TEST + "        if (!studyMatchesPhaseScope(study)) return false;\n")
    app += "\nfunction studyMatchesPhaseScope(study) {\n    return true;\n}\n"
    r = _run_parity(records_file, summary_file, _write_app(tmp_path, app))
    assert r.returncode == 2, r.stdout[-2000:] + r.stderr[-2000:]
    report = json.loads(r.stdout)
    assert report["site_functions_stubbed"] == ["studyMatchesPhaseScope"] and report["mismatches"]
    assert report["could_not_run"].startswith("the Overview now calls studyMatchesPhaseScope, which the parity "
                                              "does not run: with it stubbed inert, ")


# The same rule written through a function the parity stubs by name
# (ELSEWHERE), not one it finds in app.js: Codex's reproduction. The fixed
# stubs answer nothing, as the site's own functions do where the Overview
# calls them, but a site change can start using one's answer.
_PREDECLARED_RULES = {
    "excludes_on_a_true_answer": "        if (updateActiveFilters(study)) return false;\n",
    "keeps_on_a_true_answer": "        if (!updateActiveFilters(study)) return false;\n",
}


@pytest.mark.parametrize("rule", sorted(_PREDECLARED_RULES))
def test_a_rule_through_a_predeclared_stub_never_passes(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]], rule: str) -> None:
    """`if (updateActiveFilters(study)) return false;` in getFilteredData,
    with the site's real updateActiveFilters returning true: the fixed stub
    stood in untracked and answered undefined, so the parity passed (exit 0,
    nothing named) and the push would have published a block the page does
    not draw. Every stub the parity supplies is now call-tracked and takes
    part in the run with the answers flipped: exit 2, naming the one stub
    whose answer changes the Overview, never exit 1 and never a pass."""
    records_file, summary_file, _ = counted
    app = _excerpt_app()
    assert app.count(_YEAR_TEST) == 1
    app = app.replace(_YEAR_TEST, _YEAR_TEST + _PREDECLARED_RULES[rule])
    app += "\nfunction updateActiveFilters(study) {\n    return true;\n}\n"
    r = _run_parity(records_file, summary_file, _write_app(tmp_path, app))
    assert r.returncode == 2, r.stdout[-2000:] + r.stderr[-2000:]
    report = json.loads(r.stdout)
    assert not report["ok"] and report["site_functions_stubbed"] == []
    assert report["answer_matters_for"] == ["updateActiveFilters"]
    assert "updateActiveFilters" in report["predeclared_stubs_run"]
    assert report["could_not_run"].startswith(
        "the Overview uses what updateActiveFilters returns, which the parity stubs to return nothing (ELSEWHERE): ")
    assert "the Overview changes when it returns true instead (first difference: " in report["could_not_run"]
    assert ("first_view_parity: could not run faithfully: the Overview uses what updateActiveFilters returns, "
            "which the parity stubs") in r.stderr
    # Named alone: the other fixed stubs ran too, and their answers do not matter.
    assert "sgAfterRender" in report["predeclared_stubs_run"]
    assert "sgAfterRender" not in report["could_not_run"]


def test_a_predeclared_stub_called_as_a_statement_still_passes_quietly(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """A call to a fixed stub whose value is thrown away, here one more in
    the filter loop, cannot change the Overview whatever it answers: the run
    with the answers flipped sees the same, so it passes, with no note (the
    fixed stubs always run), and the report lists the fixed stubs that ran."""
    records_file, summary_file, _ = counted
    app = _excerpt_app().replace(_YEAR_TEST, _YEAR_TEST + "        updateActiveFilters(study);\n")
    r = _run_parity(records_file, summary_file, _write_app(tmp_path, app))
    assert r.returncode == 0 and r.stderr == "", r.stdout[-2000:] + r.stderr[-2000:]
    report = json.loads(r.stdout)
    _assert_parity(0, report, json.loads(summary_file.read_text())["firstView"])
    assert report["site_functions_stubbed"] == [] and report["answer_matters_for"] == []
    assert "updateActiveFilters" in report["predeclared_stubs_run"]


# A rule that combines stub answers of opposite polarity: with every stub
# answering nothing, and again with every one answering true, it excludes
# nothing (`undefined && ...`, `true && !true`), so the two runs match. The
# real helpers answer differently from each other and the page drops records.
# Each is [the rule, the helpers declared in app.js (None: fixed stubs), the
# names the parity must blame].
_COMBINED_RULES: dict[str, tuple[str, str | None, list[str]]] = {
    # the verifier's reproduction: a mode switch gating a test
    "gated_by_a_mode": (
        "if (strictModeOn() && !passesStrict(study)) return false;",
        "function strictModeOn() {\n    return true;\n}\nfunction passesStrict(s) {\n    return s.race?.reported;\n}\n",
        ["strictModeOn"]),
    # the same through two fixed stubs (Codex's premise: the site makes them answer)
    "two_fixed_stubs": (
        "if (updateActiveFilters(study) && !refreshStudiesTab(study)) return false;",
        None,
        ["updateActiveFilters"]),
    # one of app.js's and one fixed
    "one_of_each": (
        "if (isWithdrawnStudy(study) && !refreshStudiesTab(study)) return false;",
        "function isWithdrawnStudy(s) {\n    return true;\n}\n",
        ["isWithdrawnStudy"]),
    # the other way round, and as a conditional expression
    "conditional": (
        "if (hasPostedResults(study) ? false : isWithdrawnStudy(study)) return false;",
        "function hasPostedResults(s) {\n    return false;\n}\nfunction isWithdrawnStudy(s) {\n    return true;\n}\n",
        ["isWithdrawnStudy"]),
    # two that must both answer true, against a third that must not
    "two_against_one": (
        "if (isA(study) && isB(study) && !isC(study)) return false;",
        "".join(f"function is{x}(s) {{\n    return true;\n}}\n" for x in "ABC"),
        ["isA", "isB"]),
    # four against one: more than the parity tries every combination of
    "four_against_one": (
        "if (isA(study) && isB(study) && isC(study) && isD(study) && !isE(study)) return false;",
        "".join(f"function is{x}(s) {{\n    return true;\n}}\n" for x in "ABCDE"),
        ["isA", "isB", "isC", "isD"]),
}


@pytest.mark.parametrize("rule", sorted(_COMBINED_RULES))
def test_a_rule_combining_stub_answers_never_passes(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]], rule: str) -> None:
    """`if (strictModeOn() && !passesStrict(study)) return false;`: with every
    stub answering nothing and again with every one answering true, nothing
    is excluded, so both runs saw the same and the parity passed (exit 0,
    nothing named) while the page drops every record that does not report
    race. The stubs whose answers the Overview reads are now also flipped in
    combination, so the rule is exit 2, naming the stubs whose answer
    changes the Overview, never a pass."""
    records_file, summary_file, _ = counted
    text, helpers, blamed = _COMBINED_RULES[rule]
    app = _excerpt_app()
    assert app.count(_YEAR_TEST) == 1
    app = app.replace(_YEAR_TEST, _YEAR_TEST + "        " + text + "\n") + ("\n" + helpers if helpers else "")
    r = _run_parity(records_file, summary_file, _write_app(tmp_path, app))
    assert r.returncode == 2, r.stdout[-2000:] + r.stderr[-2000:]
    report = json.loads(r.stdout)
    assert not report["ok"] and report["mismatches"] == []
    assert report["answer_matters_for"] == blamed
    named = set(re.findall(r"\b(?:is[A-E]|strictModeOn|passesStrict|isWithdrawnStudy|hasPostedResults|"
                           r"updateActiveFilters|refreshStudiesTab)\b", text))
    assert report["answer_read_from"] == sorted(named)
    rest = sorted(named - set(blamed))
    one = len(blamed) == 1
    assert (f"the Overview changes when {'it returns' if one else 'they return'} true instead and "
            f"{', '.join(rest)} still return{'s' if len(rest) == 1 else ''} nothing (first difference: "
            ) in report["could_not_run"]
    assert "first_view_parity: could not run faithfully: " in r.stderr


def _answer_read_from(names: list[str], code: str) -> list[str]:
    script = ("globalThis.FIRST_VIEW_PARITY_NO_MAIN = true;"
              f"const {{ answerReadFrom }} = await import({json.dumps(PARITY.as_uri())});"
              f"console.log(JSON.stringify(answerReadFrom({json.dumps(names)}, {json.dumps(code)})));")
    r = subprocess.run([_node(), "--input-type=module", "-e", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    result: list[str] = json.loads(r.stdout)
    return result


# Lines that throw the stub's answer away, each after a line that ends a
# statement: a lone call, perhaps under if or else, perhaps awaited, with a
# string argument holding a semicolon or a parenthesis, or guarded by typeof.
_ANSWER_THROWN_AWAY = [
    "    f(rows);",
    "    f();  // repaint",
    "    if (rows.length > 0) f(rows);",
    "    if (typeof f === 'function') f();",
    "    } else f(rows);",
    "    else f('a;b)', \"c(\");",
    "    } else if (rows.length) f(rows);",
    "    await f(rows);",
    "    if (typeof f !== 'undefined') console.log('ok');",
    "    // f(rows) is called below",
]
# Lines that may use the answer, or read so that the scan cannot tell.
_ANSWER_MAY_BE_READ = [
    "    if (f(study)) return false;",
    "    const n = f(rows);",
    "    return f(rows);",
    "    rows.filter(f);",
    "    f(rows) && g();",
    "    el.textContent = `${f(rows)}%`;",
    "    f(g(rows));",
    "    f(rows)",
    "    x = cond ? f(rows) : 0;",
    "    if (!f(study) || g(study)) return false;",
    "    f(rows), g(rows);",
    "    f?.(rows);",
]


@pytest.mark.parametrize("line", _ANSWER_THROWN_AWAY)
def test_a_call_that_throws_the_answer_away_is_not_flipped_in_combination(line: str) -> None:
    code = "function piece() {\n    const rows = [];\n" + line + "\n}\n"
    assert _answer_read_from(["f", "g"], code) == []


@pytest.mark.parametrize("line", _ANSWER_MAY_BE_READ)
def test_any_other_mention_of_a_stub_is_flipped_in_combination(line: str) -> None:
    code = "function piece() {\n    const rows = [];\n" + line + "\n}\n"
    assert "f" in _answer_read_from(["f", "g"], code)


@pytest.mark.parametrize("before", ["    const ok = cond &&", "    const n = rows.length +", "    x = cond ?",
                                    "    run(a,", "    const n = await"])
def test_a_call_that_continues_the_line_before_may_be_read(before: str) -> None:
    code = "function piece() {\n" + before + "\n        f(rows);\n}\n"
    assert _answer_read_from(["f"], code) == ["f"]


def test_a_site_error_only_when_the_stub_answers_true_names_the_stub(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """Code that uses the helper's answer only when there is one: inert on
    undefined, it throws on true. Its answer matters, so exit 2, naming it."""
    records_file, summary_file, _ = counted
    app = _with_call(_excerpt_app(), "desktop_path", "renderTrialPhaseMix").replace(
        "    renderTrialPhaseMix(filtered);\n",
        "    const phaseMix = renderTrialPhaseMix(filtered);\n    if (phaseMix) phaseMix.forEach(() => {});\n")
    r = _run_parity(records_file, summary_file, _write_app(tmp_path, app + "\n" + _NEW_HELPERS["function"].format(
        call="renderTrialPhaseMix")))
    assert r.returncode == 2 and r.stdout == "", r.stdout[-2000:]
    assert ("first_view_parity: could not run faithfully: the Overview now calls renderTrialPhaseMix, which the "
            "parity does not run, and with it stubbed to return true the site code threw: ") in r.stderr


def test_a_wrong_block_with_no_stub_run_is_still_a_mismatch_and_a_stamp_one_always_is(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """Exit 1 stays what it was: a wrong block with nothing stubbed run, and a
    check of the files alone (here, another run's stamps), which no stub can
    change, even when a stub ran."""
    records_file, summary_file, _ = counted
    wrong = _mutated(tmp_path, summary_file, _move_one_race_trial)
    code, report = _parity(records_file, wrong, "--app", str(EXCERPT / "app_overview.js"),
                           "--index", str(EXCERPT / "index_overview.html"))
    assert code == 1 and report["could_not_run"] is None and report["site_functions_stubbed"] == []
    assert {m["check"] for m in report["mismatches"]} == {"counts in 2016", "counts in 2017",
                                                         "painted: the trend chart's Race series"}
    (tmp_path / "stamps").mkdir()
    other_run = _mutated(tmp_path / "stamps", summary_file,
                         lambda s: s["firstView"].update(extracted_at="2026-09-27T11:49:53+00:00"))
    r = _run_parity(records_file, other_run, _site_with_a_new_call(tmp_path / "site", "desktop_path", "function"))
    assert r.returncode == 1, r.stderr[-2000:]
    report = json.loads(r.stdout)
    assert report["could_not_run"] is None and report["site_functions_stubbed"] == ["renderTrialPhaseMix"]
    assert {m["check"] for m in report["mismatches"]} == {"stamps: the records, the block and the summary are one run"}


def test_a_call_to_a_function_app_js_never_declares_still_cannot_run(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """A call the site's own page would throw on (app.js declares no such
    function) is still a check that cannot run: the stubs come from app.js,
    not from whatever the sliced code happens to call."""
    records_file, summary_file, _ = counted
    r = _run_parity(records_file, summary_file, _site_with_a_new_call(tmp_path, "desktop_path", None, call="renderNowhere"))
    assert r.returncode == 2 and r.stdout == ""
    assert "renderNowhere is not defined" in r.stderr


def _auto_stubs(app: str) -> dict[str, bool]:
    script = ("globalThis.FIRST_VIEW_PARITY_NO_MAIN = true;"
              f"const {{ autoStubs }} = await import({json.dumps(PARITY.as_uri())});"
              f"console.log(JSON.stringify(autoStubs({json.dumps(app)})));")
    r = subprocess.run([_node(), "--input-type=module", "-e", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return {s["name"]: s["async"] for s in json.loads(r.stdout)}


def test_what_is_stubbed_never_replaces_a_piece_a_guard_or_a_value() -> None:
    """Stubbed: every top-level function app.js declares, in each form.
    Never: the pieces the check runs (their declarations are the site's
    code), the filters that must throw on the default view, the fixed list,
    what the check itself provides, a value computed by an arrow called on
    the spot, any other value, and anything nested."""
    app = _excerpt_app() + "\n" + "".join([
        "function isAIStudy() {\n    return false;\n}\n",            # a guard
        "function sgActive() {\n    return true;\n}\n",              # provided by the check
        "function sgAfterRender() {\n}\n",                           # the fixed list
        "function renderTrialPhaseMix(rows) {\n    function nested() {}\n}\n",
        "async function loadPhases() {\n}\n",
        "function* phaseRows() {\n}\n",
        "const capitalize = text => text.charAt(0).toUpperCase() + text.slice(1);\n",
        "let pick = async (a, b) => a;\n",
        "var legacy = function () {};\n",
        "const isMobileDevice = (() => {\n    return false;\n})();\n",   # a value, not a function
        "const PHASES = ['1', '2'];\n",
        "class PhaseChart {\n}\n",
    ])
    assert _auto_stubs(app) == {"capitalize": False, "legacy": False, "loadPhases": True, "phaseRows": False,
                                "pick": True, "renderTrialPhaseMix": False}


def test_a_guard_declared_in_app_js_still_throws_on_the_default_view(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """isAIStudy is declared in the site's app.js; the default view calling it
    is still a site change the check refuses (exit 2), not an inert stub."""
    records_file, summary_file, _ = counted
    app = _with_call(_excerpt_app(), "desktop_path", "isAIStudy") + "\nfunction isAIStudy(s) {\n    return false;\n}\n"
    r = _run_parity(records_file, summary_file, _write_app(tmp_path, app))
    assert r.returncode == 2 and "isAIStudy ran in the Overview's default view" in r.stderr


# ── the staged parts as the records (the weekly publish) ────────────────────

def _write_parts(folder: pathlib.Path, records: list[dict[str, Any]], n: int,
                 stamps: list[dict[str, Any]] | None = None) -> list[pathlib.Path]:
    """The records as the site's parts: n gzipped containers, each with the
    run's stamps and its own data array (scripts/split_data.py's shape)."""
    folder.mkdir(parents=True, exist_ok=True)
    size = -(-len(records) // n)
    paths = []
    for k in range(n):
        path = folder / f"demographics.part{k + 1}.json.gz"
        body = {**((stamps or [])[k] if stamps else h.STAMPS), "part": k + 1, "total_parts": n,
                "data": records[k * size:(k + 1) * size]}
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(body, f, separators=(",", ":"))
        paths.append(path)
    return paths


def test_the_parity_reads_the_staged_parts_as_one_set_of_records(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    records_file, summary_file, records = counted
    parts = _write_parts(tmp_path, records, 4)
    r = subprocess.run([_node(), str(PARITY), *[a for p in parts for a in ("--records", str(p))],
                        "--summary", str(summary_file)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    report = json.loads(r.stdout)
    block = json.loads(summary_file.read_text())["firstView"]
    _assert_parity(r.returncode, report, block)
    assert report["records"]["file"] == [str(p) for p in parts] and report["records"]["count"] == len(records)
    # One file is still reported as one path, as before.
    _, one = _parity(records_file, summary_file)
    assert one["records"]["file"] == str(records_file)


def test_the_parity_on_parts_still_finds_a_wrong_block(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    _, summary_file, records = counted
    parts = _write_parts(tmp_path / "parts", records, 3)
    wrong = _mutated(tmp_path, summary_file, _move_one_race_trial)
    r = subprocess.run([_node(), str(PARITY), *[a for p in parts for a in ("--records", str(p))],
                        "--summary", str(wrong)], capture_output=True, text=True)
    assert r.returncode == 1
    assert {m["check"] for m in json.loads(r.stdout)["mismatches"]} == \
        {"counts in 2016", "counts in 2017", "painted: the trend chart's Race series"}


def test_parts_from_two_runs_are_an_input_error(tmp_path: pathlib.Path,
                                                counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    _, summary_file, records = counted
    other = {**h.STAMPS, "pipeline_commit": "abc1234"}
    parts = _write_parts(tmp_path, records, 2, stamps=[h.STAMPS, other])
    r = subprocess.run([_node(), str(PARITY), "--records", str(parts[0]), "--records", str(parts[1]),
                        "--summary", str(summary_file)], capture_output=True, text=True)
    assert r.returncode == 2 and r.stdout == ""
    assert f"first_view_parity: {parts[1]} is from another run" in r.stderr and "abc1234" in r.stderr


def test_the_parity_holds_on_the_split_layouts_core_parts(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """Under the split layout the publish step passes the core parts, which
    carry the site's core class only: cut by scripts/split_data.py with the
    site's own contract, they must still give the site's code every field the
    Overview reads on the default view."""
    _, summary_file, records = counted
    dataset = h.split(tmp_path / "engine", records, h.site_contract(enabled=True))
    parts = sorted(dataset.glob("demographics.part*.json.gz"), key=lambda p: int(re.search(r"part(\d+)", p.name).group(1)))
    assert len(parts) > 1 and "layout" in h.read_gz(parts[0])
    r = subprocess.run([_node(), str(PARITY), *[a for p in parts for a in ("--records", str(p))],
                        "--summary", str(summary_file)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    report = json.loads(r.stdout)
    _assert_parity(r.returncode, report, json.loads(summary_file.read_text())["firstView"])
    assert report["records"]["count"] == len(records)


# ── sex and gender: the manuscript parser's flags ────────────────────────────

def _sg(record: dict[str, Any], sex: Any = DELETE, gender: Any = DELETE) -> dict[str, Any]:
    """record with a parser row whose reported_sex / reported_gender are these
    (DELETE: the key is left out of the row)."""
    row = {"sex_report_status": "reported"}
    for key, value in (("reported_sex", sex), ("reported_gender", gender)):
        if value is not DELETE:
            row[key] = value
    return dict(record, sex_gender=row)


@pytest.mark.parametrize("value,counted", [
    (True, True), (False, False), (None, False), (DELETE, False), ("true", False), (1, False), ([True], False),
])
def test_sex_and_gender_count_only_when_the_parsers_flag_is_exactly_true(value: Any, counted: bool) -> None:
    """The site reads every parser flag with === true; a truthy string, number
    or list is not a reported flag (unlike race.reported, read by truthiness)."""
    sex = fv.first_view([_sg(_study("NCT1"), sex=value, gender=False)], None, None)
    gender = fv.first_view([_sg(_study("NCT1"), sex=False, gender=value)], None, None)
    assert sex["trials_reporting_sex"] == int(counted) and sex["trials_reporting_gender"] == 0
    assert gender["trials_reporting_gender"] == int(counted) and gender["trials_reporting_sex"] == 0


def test_the_combined_counts_need_every_dimension_they_name() -> None:
    records = [
        _sg(_study("NCT1", race=True, ethnicity=True), sex=True, gender=True),     # all four
        _sg(_study("NCT2", race=True, ethnicity=False), sex=True, gender=True),    # sex and gender only
        _sg(_study("NCT3", race=True, ethnicity=True), sex=True, gender=False),    # no gender
        _sg(_study("NCT4", race=False, ethnicity=False), sex=False, gender=True),  # gender only
    ]
    block = fv.first_view(records, None, None)
    assert {k: block[k] for k in fv.SEX_GENDER} == {
        "trials_reporting_sex": 3, "trials_reporting_gender": 3, "trials_reporting_sex_and_gender": 2,
        "trials_reporting_race_ethnicity_sex_and_gender": 1}
    assert block["by_results_year"]["2020"] == {k: block[k] for k in ["trials", *fv.NUMERATORS]}
    assert block["denominators"] == {k: "trials" for k in fv.NUMERATORS}


@pytest.mark.parametrize("row", [DELETE, None, [], "reported"])
def test_a_counted_trial_without_the_parser_row_leaves_the_sex_and_gender_counts_absent(row: Any) -> None:
    """Absence, not zero: one counted trial with no parser row and the view has
    no sex/gender numbers, in the block or in any year."""
    lacking = _study("NCT2", "2021-01-01")
    if row is not DELETE:
        lacking["sex_gender"] = row
    block = fv.first_view([_sg(_study("NCT1"), sex=True, gender=True), lacking], None, None)
    assert not any(k in block for k in fv.SEX_GENDER)
    assert not any(k in block["by_results_year"]["2021"] for k in fv.SEX_GENDER)
    assert block["by_results_year"]["2020"]["trials_reporting_sex"] == 1, "a year whose trials all have the row keeps its counts"
    assert block["denominators"] == {k: "trials" for k in fv.RACE_ETHNICITY}
    assert block["trials_reporting_race"] == 2


def test_a_trial_outside_the_view_without_the_parser_row_does_not_withdraw_the_counts() -> None:
    outside = _study("NCT2", "2021-01-01", study_type="OBSERVATIONAL")
    block = fv.first_view([_sg(_study("NCT1"), sex=True, gender=False), outside], None, None)
    assert block["trials_reporting_sex"] == 1 and block["trials_reporting_gender"] == 0


@pytest.mark.parametrize("record,cut", [
    ({"sex_gender": {"reported_sex": True, "reported_gender": None, "n_female": 3}},
     {"sex_gender": {"reported_sex": True, "reported_gender": None}}),
    ({"sex_gender": {"n_female": 3}}, {"sex_gender": {}}),
    ({"sex_gender": None}, {"sex_gender": None}),
    ({"sex": {"reported": True}}, {}),
])
def test_the_cut_keeps_the_parsers_flags_and_their_absence(record: dict[str, Any], cut: dict[str, Any]) -> None:
    assert fv.essentials(record) == cut
    for dim in fv.PARSER_FLAGS:
        assert fv.parser_reports(fv.essentials(record), dim) is fv.parser_reports(record, dim)
    assert fv.has_parser_row(fv.essentials(record)) is fv.has_parser_row(record)
    assert "sex_gender.reported_sex" in fv.READS and "sex_gender.reported_gender" in fv.READS


# A mix of parser flags over the main case's records, in the view and out of it.
SG_PATTERNS = [(True, False), (True, True), (False, False), (True, False), (False, True), (None, None), ("true", True)]


def _sg_records(n_counted: int = 120) -> list[dict[str, Any]]:
    out = []
    for i, r in enumerate(_records(n_counted)):
        sex, gender = SG_PATTERNS[i % len(SG_PATTERNS)]
        row = dict(r.get("sex_gender") or {}, reported_sex=sex, reported_gender=gender)
        out.append(dict(r, sex_gender=row))
    return out


def test_the_summary_carries_the_parsers_counts_over_every_study(tmp_path: pathlib.Path) -> None:
    """Summary mode (phones before firstView, aggregate archives) paints the
    sex/gender rows from cards and byYear, over every study as its race cards."""
    records = _sg_records()
    _, summary_file = _case(tmp_path, records)
    s = json.loads(summary_file.read_text())

    def reported(r: dict[str, Any], dim: str) -> bool:
        return bool((r.get(dim) or {}).get("reported"))

    flags = [(reported(r, "race"), reported(r, "ethnicity"), fv.parser_reports(r, "sex"), fv.parser_reports(r, "gender"))
             for r in records]
    assert {k: s["cards"][k] for k in ("sgSexCount", "sgGenderCount", "sgSexGenderCount", "allFourCount")} == {
        "sgSexCount": sum(f[2] for f in flags), "sgGenderCount": sum(f[3] for f in flags),
        "sgSexGenderCount": sum(f[2] and f[3] for f in flags), "allFourCount": sum(all(f) for f in flags)}
    for key in ("sg_sex_reported", "sg_gender_reported", "sg_sex_gender_reported", "all_four_reported"):
        assert all(key in y for y in s["byYear"].values())
    assert sum(y["sg_sex_reported"] for y in s["byYear"].values()) == sum(
        f[2] for f, r in zip(flags, records) if (r.get("results_date") or "")[:4])
    # The cards' older keys come first and keep their order.
    assert list(s["cards"])[:5] == ["raceCount", "ethCount", "sexCount", "genderCount", "bothCount"]


def test_the_summary_has_no_parser_counts_when_a_record_lacks_the_row(tmp_path: pathlib.Path) -> None:
    records = _sg_records(30)
    records[-1] = {k: v for k, v in records[-1].items() if k != "sex_gender"}
    _, summary_file = _case(tmp_path, records)
    s = json.loads(summary_file.read_text())
    assert not any(k in s["cards"] for k in ("sgSexCount", "sgGenderCount", "sgSexGenderCount", "allFourCount"))
    assert not any(k.startswith(("sg_", "all_four")) for y in s["byYear"].values() for k in y)


# (drug, device) as the sponsor answered, by the FDA block's five groups.
FDA_ANSWERS = {"drug": (True, False), "device": (False, True), "both": (True, True),
               "none": (False, False), "unreported": (None, None)}


def _fda_records(n: int = 100) -> tuple[list[dict[str, Any]], list[str]]:
    """Studies in every FDA group. The older sex record and the parser's flag
    disagree in both directions, as they do in the published records."""
    records, groups = [], []
    for i, r in enumerate(_sg_records(n)):
        # 5 groups and 7 patterns of the parser's flags: each group meets each.
        group = list(FDA_ANSWERS)[i % len(FDA_ANSWERS)]
        drug, device = FDA_ANSWERS[group]
        records.append(dict(r, sex={"reported": i % 3 != 0, "totals": {}}, is_fda_regulated_drug=drug,
                            is_fda_regulated_device=device, is_unapproved_device=None))
        groups.append(group)
    return records, groups


def test_the_fda_block_counts_sex_by_the_parsers_flag(tmp_path: pathlib.Path) -> None:
    """The FDA tab on a phone and in an archive reads this block; its share of
    studies reporting sex follows the rule of the Overview's own row."""
    records, groups = _fda_records()

    def share(names: tuple[str, ...], reports: Callable[[dict[str, Any]], bool]) -> float:
        mine = [r for r, g in zip(records, groups) if g in names]
        return round(sum(reports(r) for r in mine) / len(mine) * 100, 1)

    def older(r: dict[str, Any], dim: str = "sex") -> bool:
        return bool((r.get(dim) or {}).get("reported"))

    def parser(r: dict[str, Any]) -> bool:
        return fv.parser_reports(r, "sex")

    fda = json.loads(_case(tmp_path / "parser", records)[1].read_text())["fda"]
    each = [(g,) for g in FDA_ANSWERS]
    assert fda["classes"]["order"] == list(FDA_ANSWERS)
    assert fda["classes"]["reporting"]["sex"] == [share(g, parser) for g in each]
    assert fda["classes"]["reporting"]["sex"] != [share(g, older) for g in each], "the two rules agree here; the test proves nothing"
    # The four older groups: drug and device each hold the studies of both, none here is not yet approved.
    legacy = [("drug", "both"), ("device", "both"), None, ("none", "unreported")]
    assert fda["reporting"]["sex"] == [share(g, parser) if g else 0.0 for g in legacy]
    for dim in ("race", "ethnicity"):
        assert fda["classes"]["reporting"][dim] == [share(g, lambda r, dim=dim: older(r, dim)) for g in each]

    # One record without the parser's row: no count follows the parser, here as in the cards.
    records[-1] = {k: v for k, v in records[-1].items() if k != "sex_gender"}
    fda = json.loads(_case(tmp_path / "older", records)[1].read_text())["fda"]
    assert fda["classes"]["reporting"]["sex"] == [share(g, older) for g in each]


# ── the parity on the site's sex/gender rows ────────────────────────────────

# Site main (the vendored excerpt) paints the rows (renderOverviewSexGender,
# site PR #274). A site from before it is the same code with that function
# renamed away: the parity then stubs it like any helper it does not run,
# paints no sex/gender row and says it checked none.
def _site_without_the_sex_gender_painter(tmp: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    app = _excerpt_app()
    assert app.count("function renderOverviewSexGender(") == 1
    return (_write_app(tmp, app.replace("renderOverviewSexGender", "renderOverviewSexGenderElsewhere")),
            EXCERPT / "index_overview.html")


def _parity_on(records_file: pathlib.Path, summary_file: pathlib.Path,
               site: tuple[pathlib.Path, pathlib.Path] | None = None) -> tuple[int, dict[str, Any]]:
    if site is None:
        return _parity(records_file, summary_file)
    return _parity(records_file, summary_file, "--app", str(site[0]), "--index", str(site[1]))


@pytest.fixture(scope="module")
def sg_counted(tmp_path_factory: pytest.TempPathFactory) -> tuple[pathlib.Path, pathlib.Path, None]:
    tmp = tmp_path_factory.mktemp("first_view_sg")
    records_file, summary_file = _case(tmp, _sg_records())
    return records_file, summary_file, None


def test_site_main_paints_sex_and_gender_and_is_checked_against_the_block(
        sg_counted: tuple[pathlib.Path, pathlib.Path, None]) -> None:
    records_file, summary_file, site = sg_counted
    block = json.loads(summary_file.read_text())["firstView"]
    assert block["trials_reporting_gender"] > block["trials_reporting_sex_and_gender"] > 0
    code, report = _parity_on(records_file, summary_file, site)
    assert report["sex_gender_checked"] is True
    _assert_parity(code, report, block)
    assert report["site"]["painted"]["sex-reporting"].endswith("%")
    assert report["site"]["painted"]["stat-sub-all-four"].endswith(f"of {block['trials']:,} trials")


def test_a_site_without_the_painter_is_not_checked_for_sex_and_gender_and_says_so(
        tmp_path: pathlib.Path, sg_counted: tuple[pathlib.Path, pathlib.Path, None]) -> None:
    records_file, summary_file, _ = sg_counted
    code, report = _parity_on(records_file, summary_file, _site_without_the_sex_gender_painter(tmp_path))
    assert code == 0 and report["sex_gender_checked"] is False, json.dumps(report["mismatches"])[:3000]
    assert report["site_functions_stubbed"] == ["renderOverviewSexGenderElsewhere"]


def _move_one_gender_trial(s: dict[str, Any]) -> None:
    years = s["firstView"]["by_results_year"]
    years["2016"]["trials_reporting_gender"] -= 1
    years["2017"]["trials_reporting_gender"] += 1


def _drop_sex_and_gender(s: dict[str, Any]) -> None:
    for c in (s["firstView"], *s["firstView"]["by_results_year"].values()):
        for k in fv.SEX_GENDER:
            c.pop(k)
    for k in fv.SEX_GENDER:
        s["firstView"]["denominators"].pop(k)


@pytest.mark.parametrize("change,expected", [
    (_move_one_gender_trial, {"sex/gender counts in 2016", "sex/gender counts in 2017"}),
    (_drop_sex_and_gender, {f"counts: {k}" for k in fv.SEX_GENDER}),
])
def test_the_parity_names_what_the_block_gets_wrong_about_sex_and_gender(
        tmp_path: pathlib.Path, sg_counted: tuple[pathlib.Path, pathlib.Path, None],
        change: Callable[[dict[str, Any]], None], expected: set[str]) -> None:
    records_file, summary_file, site = sg_counted
    code, report = _parity_on(records_file, _mutated(tmp_path, summary_file, change), site)
    assert code == 1 and not report["ok"]
    assert expected <= {m["check"] for m in report["mismatches"]}


def test_a_week_without_the_parser_row_passes_on_a_site_that_shows_none(tmp_path: pathlib.Path) -> None:
    records = _sg_records()
    records[0] = {k: v for k, v in records[0].items() if k != "sex_gender"}
    records_file, summary_file = _case(tmp_path, records)
    block = json.loads(summary_file.read_text())["firstView"]
    assert fv.first_view(records, None, None)["trials"] and not any(k in block for k in fv.SEX_GENDER)
    code, report = _parity_on(records_file, summary_file)
    assert code == 0 and report["sex_gender_checked"] is True, json.dumps(report["mismatches"])[:3000]
    assert report["site"]["painted"]["sex-reporting"] == "—"


def test_a_block_with_some_sex_and_gender_counts_is_malformed(
        tmp_path: pathlib.Path, sg_counted: tuple[pathlib.Path, pathlib.Path, None]) -> None:
    records_file, summary_file, site = sg_counted
    code, report = _parity_on(records_file, _mutated(tmp_path, summary_file,
                                                     lambda s: s["firstView"].pop("trials_reporting_gender")), site)
    assert code == 1
    detail = next(m for m in report["mismatches"] if m["check"] == "the block is well formed")["detail"]
    assert "firstView has some of the sex/gender counts, not all" in detail


def test_a_block_whose_years_lack_the_counts_it_has_is_malformed(
        tmp_path: pathlib.Path, sg_counted: tuple[pathlib.Path, pathlib.Path, None]) -> None:
    records_file, summary_file, site = sg_counted

    def drop_2016(s: dict[str, Any]) -> None:
        for k in fv.SEX_GENDER:
            s["firstView"]["by_results_year"]["2016"].pop(k)
    code, report = _parity_on(records_file, _mutated(tmp_path, summary_file, drop_2016), site)
    assert code == 1
    detail = next(m for m in report["mismatches"] if m["check"] == "the block is well formed")["detail"]
    assert "firstView.by_results_year.2016 has no sex/gender counts, but the block has" in detail


def test_the_excerpt_carries_the_helpers_its_pieces_call_so_it_runs_as_app_js_does(
        tmp_path: pathlib.Path, counted: tuple[pathlib.Path, pathlib.Path, list[dict[str, Any]]]) -> None:
    """A site PR that adds a call from a piece to a helper declared elsewhere in
    app.js (site PRs #255 and #259 did) must leave an excerpt the parity can run:
    the --excerpt writer copies the helper's declaration after the pieces, so
    the excerpt declares it and the parity stubs it there as in app.js. Before,
    the refreshed excerpt called a name it never declared and stopped the check."""
    records_file, summary_file, _ = counted
    site_app = _site_with_a_new_call(tmp_path / "site", "desktop_path", "function")
    out = tmp_path / "excerpt"
    r = subprocess.run([_node(), str(PARITY), "--excerpt", "--app", str(site_app),
                        "--index", str(EXCERPT / "index_overview.html"),
                        "--source", "michaeldgreenphd/clinical-trial-populations@" + "0" * 40,
                        "--out-dir", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["helpers"] == ["renderTrialPhaseMix"]
    excerpt = (out / "app_overview.js").read_text(encoding="utf-8")
    assert excerpt.count("function renderTrialPhaseMix(rows) {") == 1
    # Written again from itself, the same bytes: the helper slices back out too.
    again = tmp_path / "again"
    r = subprocess.run([_node(), str(PARITY), "--excerpt", "--app", str(out / "app_overview.js"),
                        "--index", str(out / "index_overview.html"),
                        "--source", "michaeldgreenphd/clinical-trial-populations@" + "0" * 40,
                        "--out-dir", str(again)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (again / "app_overview.js").read_bytes() == (out / "app_overview.js").read_bytes()
    # And the parity runs on it as on the site's app.js: the helper stubbed and named.
    r = _run_parity(records_file, summary_file, out / "app_overview.js")
    assert r.returncode == 0, r.stderr[-3000:]
    assert json.loads(r.stdout)["site_functions_stubbed"] == ["renderTrialPhaseMix"]
