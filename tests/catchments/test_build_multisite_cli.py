"""Tests for catchments.cli and scripts/build_multisite_catchments.py."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from catchments.cli import run_cli


def _release_payload() -> dict[str, object]:
    return {
        "extracted_at": "2026-11-22T14:00:00+00:00",
        "pipeline_commit": "deadbeef",
        "data": [
            {
                "nct_id": "NCT99610001",
                "study_sites": [
                    {"facility": "Clinic A", "city": "Boston", "state": "Massachusetts", "zip": "02114", "country": "United States"},
                    {"facility": "Clinic B", "city": "Houston", "state": "Texas", "zip": "77030", "country": "United States"},
                ],
            },
            {
                "nct_id": "NCT99610002",
                "study_sites": [
                    {"facility": "Clinic C", "city": "Boston", "state": "Massachusetts", "zip": "02114", "country": "United States"},
                    {"facility": "Clinic D", "city": "Toronto", "state": "Ontario", "zip": "M5G 2C4", "country": "Canada"},
                ],
            },
            {
                "nct_id": "NCT99999999",
                "study_sites": [
                    {"facility": "Holdout Clinic", "city": "Boston", "state": "Massachusetts", "zip": "02114", "country": "United States"},
                ],
            },
        ],
    }


def test_catchments_cli_requires_firewall_by_default(tmp_path: Path) -> None:
    rel = tmp_path / "demographics.json.gz"
    with gzip.open(rel, "wt", encoding="utf-8") as fh:
        json.dump(_release_payload(), fh)
    with pytest.raises(SystemExit, match="--in-audit-index is required"):
        run_cli(["--release", str(rel), "--release-tag", "data-2026-11-22", "--footprint-only", "--out", str(tmp_path / "out")])


def test_catchments_cli_footprint_only_and_in_audit_exclusion(tmp_path: Path) -> None:
    rel = tmp_path / "demographics.json.gz"
    with gzip.open(rel, "wt", encoding="utf-8") as fh:
        json.dump(_release_payload(), fh)
    idx = tmp_path / "index.json"
    idx.write_text(
        json.dumps(
            {
                "rows": [
                    {"nct_id": "NCT99610001", "in_audit": False},
                    {"nct_id": "NCT99999999", "in_audit": True},
                ]
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    rc = run_cli(
        [
            "--release",
            str(rel),
            "--release-tag",
            "data-2026-11-22",
            "--in-audit-index",
            str(idx),
            "--footprint-only",
            "--out",
            str(out_dir),
        ]
    )
    assert rc == 0
    summary = json.loads((out_dir / "footprint_summary.json").read_text(encoding="utf-8"))
    assert summary["n_input_records"] == 3
    assert summary["n_excluded_in_audit"] == 1
    assert summary["n_evaluated"] == 2
    assert summary["footprint_tier_counts"]["multi_site_us_only"] == 1
    assert summary["footprint_tier_counts"]["mixed_us_and_international"] == 1
    assert summary["location_source_counts"]["study_sites_projection"] == 2


# ── full ACS run: the census cache layout and raw API v2 dates ────────────
#
# A full run reads the cache scripts/build_census_benchmarks.py writes (ACS tables in
# <cache>/acs, boundary files in <cache>/boundaries) and picks each trial's ACS vintage from
# the same normalized record benchmark_multisite_trial reads, so raw API v2 records (dates
# under protocolSection.statusModule) are benchmarked rather than left level_not_loaded.
# acs.load, geography.Resolver and the benchmark are replaced by recorders: these tests check
# what the CLI asks for, not the census arithmetic, which tests/catchments/test_multisite_benchmark.py covers.


def _raw_api_v2_study(nct_id: str, start: str, primary_completion: str) -> dict[str, object]:
    return {
        "protocolSection": {
            "identificationModule": {"nctId": nct_id},
            "statusModule": {
                "startDateStruct": {"date": start},
                "primaryCompletionDateStruct": {"date": primary_completion},
            },
            "contactsLocationsModule": {
                "locations": [
                    {"facility": "Clinic A", "city": "Boston", "state": "Massachusetts", "zip": "02114", "country": "United States"},
                    {"facility": "Clinic B", "city": "Houston", "state": "Texas", "zip": "77030", "country": "United States"},
                ]
            },
        }
    }


class _RecordedLevel:
    """Stands in for census.acs.Level: the CLI reads only its geography index."""

    def __init__(self) -> None:
        self.index: dict[str, int] = {}


def _record_full_run(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    import catchments.cli as cli

    seen: dict[str, list] = {"loads": [], "resolvers": [], "benchmarks": []}

    def load(year: int, level: str, directory: Path) -> _RecordedLevel:
        seen["loads"].append((year, level, directory))
        return _RecordedLevel()

    class Resolver:
        def __init__(self, vintage: int, directory: Path, zips: object, zcta_published: object) -> None:
            seen["resolvers"].append((vintage, directory))

    def benchmark(record: dict, levels: dict, resolver: dict) -> dict[str, object]:
        seen["benchmarks"].append((levels, resolver))
        return {"nct_id": "recorded"}

    monkeypatch.setattr(cli.acs, "load", load)
    monkeypatch.setattr(cli.geography, "Resolver", Resolver)
    monkeypatch.setattr(cli, "benchmark_multisite_trial", benchmark)
    monkeypatch.setattr(cli, "pool_multisite_cohort", lambda *args, **kwargs: {})
    return seen


def test_full_run_reads_the_census_builder_cache_and_dates_raw_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from catchments.benchmark import trial_vintage

    study = _raw_api_v2_study("NCT99610101", "2016-03", "2018-09")
    assert trial_vintage(study) == 2019                       # midpoint 2017, window 2015-2019
    rel = tmp_path / "studies.json"
    rel.write_text(json.dumps({"studies": [study]}), encoding="utf-8")
    cache = tmp_path / "census_cache"
    (cache / "acs").mkdir(parents=True)
    (cache / "boundaries").mkdir()
    seen = _record_full_run(monkeypatch)

    rc = run_cli(["--release", str(rel), "--release-tag", "data-2026-11-22", "--synthetic-ids-only",
                  "--census-cache", str(cache), "--out", str(tmp_path / "out")])

    assert rc == 0
    assert {directory for _, _, directory in seen["loads"]} == {cache / "acs"}
    assert {year for year, _, _ in seen["loads"]} == {2019}       # only the vintage a trial needs
    assert seen["resolvers"] == [(2019, cache / "boundaries")]
    (levels, resolvers), = seen["benchmarks"]
    assert set(levels) == {2019} and levels[2019]                 # the trial's vintage, with its levels
    assert set(resolvers) == {2019}


def test_full_run_refuses_a_cache_without_the_builder_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rel = tmp_path / "studies.json"
    rel.write_text(json.dumps({"studies": [_raw_api_v2_study("NCT99610102", "2016-03", "2018-09")]}), encoding="utf-8")
    cache = tmp_path / "flat_cache"
    cache.mkdir()
    seen = _record_full_run(monkeypatch)
    with pytest.raises(SystemExit, match="acs"):
        run_cli(["--release", str(rel), "--release-tag", "data-2026-11-22", "--synthetic-ids-only",
                 "--census-cache", str(cache), "--out", str(tmp_path / "out")])
    assert seen["loads"] == [] and not (tmp_path / "out").exists()


def test_full_run_refuses_a_census_cache_inside_the_output_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A successful run replaces --out whole, so a cache (or release) kept there would be deleted."""
    rel = tmp_path / "studies.json"
    rel.write_text(json.dumps({"studies": [_raw_api_v2_study("NCT99610103", "2016-03", "2018-09")]}), encoding="utf-8")
    out_dir = tmp_path / "out"
    cache = out_dir / "census_cache"
    (cache / "acs").mkdir(parents=True)
    (cache / "boundaries").mkdir()
    seen = _record_full_run(monkeypatch)
    with pytest.raises(SystemExit, match="overlaps the output directory"):
        run_cli(["--release", str(rel), "--release-tag", "data-2026-11-22", "--synthetic-ids-only",
                 "--census-cache", str(cache), "--out", str(out_dir)])
    assert seen["loads"] == [] and (cache / "acs").is_dir()


@pytest.mark.parametrize("sub", ["acs", "boundaries"])
def test_full_run_refuses_an_output_directory_inside_the_census_cache(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sub: str) -> None:
    """--out <cache>/acs would replace the cached ACS tables with the run's artifacts."""
    rel = tmp_path / "studies.json"
    rel.write_text(json.dumps({"studies": [_raw_api_v2_study("NCT99610104", "2016-03", "2018-09")]}), encoding="utf-8")
    cache = tmp_path / "census_cache"
    (cache / "acs").mkdir(parents=True)
    (cache / "boundaries").mkdir()
    marker = cache / sub / "kept.json"
    marker.write_text("{}", encoding="utf-8")
    seen = _record_full_run(monkeypatch)
    with pytest.raises(SystemExit, match="overlaps the output directory"):
        run_cli(["--release", str(rel), "--release-tag", "data-2026-11-22", "--synthetic-ids-only",
                 "--census-cache", str(cache), "--out", str(cache / sub)])
    assert seen["loads"] == [] and marker.is_file()


def test_a_single_raw_api_v2_study_object_is_a_one_record_release(tmp_path: Path) -> None:
    """--release may be one study as /api/v2/studies/{nctId} returns it, not only a list or wrapper."""
    rel = tmp_path / "NCT99610105.json"
    rel.write_text(json.dumps(_raw_api_v2_study("NCT99610105", "2016-03", "2018-09")), encoding="utf-8")
    out_dir = tmp_path / "out"
    assert run_cli(["--release", str(rel), "--release-tag", "single-study", "--synthetic-ids-only",
                    "--footprint-only", "--out", str(out_dir)]) == 0
    summary = json.loads((out_dir / "footprint_summary.json").read_text(encoding="utf-8"))
    assert (summary["n_input_records"], summary["footprint_tier_counts"]["multi_site_us_only"]) == (1, 1)
