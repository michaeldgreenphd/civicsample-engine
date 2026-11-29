"""Offline unit tests for scripts/acquire_cohort_records.py.

Every trial ID is fictional (NCT99777701..NCT99777799); the committed fictional holdout fixture
tests/fixtures/holdout_index/index.json (holdouts NCT99777701 and NCT99777702) is used throughout,
and all HTTP requests are mocked with zero network access.
"""
from __future__ import annotations

from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import acquire_cohort_records as ACR  # noqa: E402
from scripts import build_outcomes_shards as M3_CLI  # noqa: E402
from scripts import verify_and_plan_census_batch as M4_CLI  # noqa: E402
from src import holdout_exclusion as HX  # noqa: E402

HOLDOUT_FIXTURE = ROOT / "tests" / "fixtures" / "holdout_index" / "index.json"
H1, H2 = "NCT99777701", "NCT99777702"
T1, T2, T3 = "NCT99777703", "NCT99777704", "NCT99777705"
CLEAN_TEST_COMMIT = "0123456789abcdef0123456789abcdef01234567"
ORIG_PRODUCER_INFO = ACR.producer_info


@pytest.fixture(autouse=True)
def _default_clean_producer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        ACR,
        "producer_info",
        lambda root=ACR.ROOT: {
            "repository": "civicsample-engine",
            "pipeline_commit": CLEAN_TEST_COMMIT,
            "uncommitted_changes": False,
        },
    )


@dataclass
class _FakeResponse:
    status_code: int
    body: Any

    @property
    def content(self) -> bytes:
        if isinstance(self.body, bytes):
            return self.body
        return json.dumps(self.body).encode("utf-8")


def _fictional_study(
    nct_id: str,
    *,
    aliases: list[str] | None = None,
    has_protocol: bool = True,
    has_sap: bool = True,
    has_results: bool = True,
    n_primary_outcomes: int = 2,
    lead_sponsor: str = "Fictional Biopharma Corp",
    lead_class: str = "INDUSTRY",
    phases: list[str] | None = None,
) -> dict[str, Any]:
    ident: dict[str, Any] = {"nctId": nct_id, "briefTitle": f"Fictional trial {nct_id[-2:]}"}
    if aliases is not None:
        ident["nctIdAliases"] = aliases
    docs: list[dict[str, Any]] = []
    if has_protocol:
        docs.append(
            {
                "filename": "Prot_000.pdf",
                "hasProtocol": True,
                "hasSap": False,
                "size": 1024,
                "uploadDate": "2022-05-01",
                "date": "2020-01-15",
            }
        )
    if has_sap:
        docs.append(
            {
                "filename": "SAP_001.pdf",
                "hasProtocol": False,
                "hasSap": True,
                "size": 2048,
                "uploadDate": "2022-05-01",
                "date": "2021-06-10",
            }
        )
    outcomes = [
        {"measure": f"Fictional endpoint {idx + 1}", "timeFrame": "Week 12"}
        for idx in range(n_primary_outcomes)
    ]
    return {
        "protocolSection": {
            "identificationModule": ident,
            "statusModule": {
                "overallStatus": "COMPLETED",
                "primaryCompletionDateStruct": {"date": "2021-09-30", "type": "ACTUAL"},
            },
            "sponsorCollaboratorsModule": {
                "leadSponsor": {"name": lead_sponsor, "class": lead_class},
            },
            "designModule": {
                "studyType": "INTERVENTIONAL",
                "phases": ["PHASE3"] if phases is None else phases,
            },
            "outcomesModule": {"primaryOutcomes": outcomes},
        },
        "documentSection": {"largeDocumentModule": {"largeDocs": docs}},
        "hasResults": has_results,
    }


def _mock_ctgov_transport(
    studies_by_id: dict[str, dict[str, Any]],
    *,
    version_before_ts: str = "2026-11-27T10:00:05",
    version_after_ts: str = "2026-11-27T10:00:05",
) -> tuple[Any, list[tuple[str, dict[str, Any]]]]:
    calls: list[tuple[str, dict[str, Any]]] = []
    version_calls = [0]

    def _get(url: str, params: dict[str, Any]) -> _FakeResponse:
        calls.append((url, dict(params)))
        if url.endswith("/version"):
            version_calls[0] += 1
            ts = version_before_ts if version_calls[0] == 1 else version_after_ts
            return _FakeResponse(200, {"apiVersion": "2.0.5", "dataTimestamp": ts})
        assert url.endswith("/studies")
        asked = [item.strip() for item in params["filter.ids"].split(",") if item.strip()]
        matched = [studies_by_id[k] for k in asked if k in studies_by_id]
        return _FakeResponse(200, {"studies": matched})

    return _get, calls


def test_drops_holdouts_before_any_request_and_reports_only_index_total(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    studies_db = {
        T1: _fictional_study(T1),
        T2: _fictional_study(T2, has_sap=False, lead_class="NIH", lead_sponsor="National Cancer Institute (NCI)"),
        H1: _fictional_study(H1),
        H2: _fictional_study(H2),
    }
    transport, calls = _mock_ctgov_transport(studies_db)

    orig_fetch = ACR.fetch_cohort_studies
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda ids, **kw: orig_fetch(ids, get_fn=transport, sleep_fn=lambda _: None, **kw),
    )

    sample_file = tmp_path / "sample.json"
    sample_file.write_text(
        json.dumps(
            {
                "rows": [
                    {"nct_id": H1, "standard_cohorts": ["all_large_docs"]},
                    {"nct_id": T2, "standard_cohorts": ["nih", "all_large_docs"]},
                    {"nct_id": f" {H2.lower()} "},
                    {"nct_id": T1, "standard_cohorts": ["industry_phase3", "all_large_docs"]},
                ]
            }
        ),
        encoding="utf-8",
    )
    out_arch = tmp_path / "cohort_records.jsonl.gz"
    out_manifest = tmp_path / "cohort_manifest.json"

    rc = ACR.main(
        [
            "--sample",
            str(sample_file),
            "--holdout-index",
            str(HOLDOUT_FIXTURE),
            "--out-archive",
            str(out_arch),
            "--out-manifest",
            str(out_manifest),
            "--cohort-slug",
            "census_5k_v1",
        ]
    )
    assert rc == 0
    out_std = capsys.readouterr().out
    assert "holdouts=2 excluded" in out_std
    assert H1 not in out_std and H2 not in out_std

    # Verify HTTP calls: /version before, 1 /studies batch with ONLY T1,T2 (no H1, no H2!), /version after
    study_calls = [params for url, params in calls if url.endswith("/studies")]
    assert study_calls == [{"filter.ids": f"{T1},{T2}", "pageSize": 100, "format": "json"}]

    # Verify archive and .meta.json hold zero holdout mentions and zero attribute-split counts
    holdout_idx = HX.load_holdout_index(HOLDOUT_FIXTURE)
    meta_path = out_arch.with_name(out_arch.name + ".meta.json")
    assert HX.count_holdout_mentions(out_arch.read_bytes(), holdout_idx.ids) == 0
    assert HX.count_holdout_mentions(meta_path.read_bytes(), holdout_idx.ids) == 0
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["holdouts"] == {
        "reported": "2 excluded",
        "holdouts_in_index": 2,
        "index_sha256": holdout_idx.sha256,
        "rules_version": HX.RULES_VERSION,
        "matched_on": ["nctId", "nctIdAliases"],
    }
    assert "excluded_from_universe" not in json.dumps(meta)

    # Verify generated cohort_manifest.json is accepted by both M4 load_index_rows and M3 build_outcomes_shards
    manifest_obj = json.loads(out_manifest.read_text(encoding="utf-8"))
    assert manifest_obj["pipeline_commit"] == CLEAN_TEST_COMMIT
    m4_rows = M4_CLI.load_index_rows(out_manifest)
    assert [r["nct_id"] for r in m4_rows if r["in_audit"] is False] == [T1, T2]
    assert [r for r in m4_rows if r["in_audit"] is True] == [
        {"nct_id": H1, "in_audit": True},
        {"nct_id": H2, "in_audit": True},
    ]

    bundle_dir = tmp_path / "outcomes_bundle"
    assert (
        M3_CLI.main(
            [
                "--cohort-manifest",
                str(out_manifest),
                "--manifest-cohort",
                "census_5k_v1",
                "--trials",
                str(out_arch),
                "--pipeline-commit",
                CLEAN_TEST_COMMIT,
                "--out-dir",
                str(bundle_dir),
            ]
        )
        == 0
    )
    assert M3_CLI.main(["--check", str(bundle_dir), "--cohort-manifest", str(out_manifest)]) == 0


def test_returned_study_matching_holdout_via_nct_id_aliases_is_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # T3 is not in the holdout index, but CT.gov's payload reveals H2 in nctIdAliases -> must be dropped!
    studies_db = {
        T1: _fictional_study(T1),
        T3: _fictional_study(T3, aliases=[H2]),
    }
    transport, _ = _mock_ctgov_transport(studies_db)
    orig_fetch = ACR.fetch_cohort_studies
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda ids, **kw: orig_fetch(ids, get_fn=transport, sleep_fn=lambda _: None, **kw),
    )

    nct_list = tmp_path / "ids.txt"
    nct_list.write_text(f"{T1}\n{T3}\n", encoding="utf-8")
    out_arch = tmp_path / "records.jsonl.gz"
    out_manifest = tmp_path / "manifest.json"

    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--out-archive",
                str(out_arch),
                "--out-manifest",
                str(out_manifest),
            ]
        )
        == 0
    )
    holdout_idx = HX.load_holdout_index(HOLDOUT_FIXTURE)
    assert HX.count_holdout_mentions(out_arch.read_bytes(), holdout_idx.ids) == 0
    archived = [
        json.loads(ln)["protocolSection"]["identificationModule"]["nctId"]
        for ln in gzip.decompress(out_arch.read_bytes()).decode("utf-8").splitlines()
        if ln.strip()
    ]
    assert archived == [T1]

    # Codex #4727240804 regression: reusing the archive offline with the SAME input ids.txt
    # (which included T3 before alias-holdout drop) must succeed and reproduce manifest byte-for-byte.
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda *a, **kw: pytest.fail("network called during offline --archive reuse"),
    )
    out_manifest_reused = tmp_path / "manifest_reused.json"
    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--archive",
                str(out_arch),
                "--out-manifest",
                str(out_manifest_reused),
            ]
        )
        == 0
    )
    assert out_manifest.read_bytes() == out_manifest_reused.read_bytes()


def test_load_frozen_archive_validates_complete_sidecar_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport, _ = _mock_ctgov_transport({T1: _fictional_study(T1)})
    orig_fetch = ACR.fetch_cohort_studies
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda ids, **kw: orig_fetch(ids, get_fn=transport, sleep_fn=lambda _: None, **kw),
    )
    nct_list = tmp_path / "ids.txt"
    nct_list.write_text(f"{T1}\n", encoding="utf-8")
    arch = tmp_path / "records.jsonl.gz"
    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--out-archive",
                str(arch),
            ]
        )
        == 0
    )
    meta_path = arch.with_name(arch.name + ".meta.json")
    good_meta = json.loads(meta_path.read_text(encoding="utf-8"))

    for bad_patch in (
        {"retrieved_finished_at": "2026-11-28"},  # bare date without UTC time
        {"retrieved_finished_at": None},  # missing timestamp
        {"ctgov_version_after": {"apiVersion": "2.0.5", "dataTimestamp": "2026-11-29T00:00:00"}},
        {"producer": {"repository": "other", "pipeline_commit": CLEAN_TEST_COMMIT, "uncommitted_changes": False}},
        {"producer": {"repository": "civicsample-engine", "pipeline_commit": CLEAN_TEST_COMMIT, "uncommitted_changes": True}},
        {"producer": {"repository": "civicsample-engine", "pipeline_commit": None, "uncommitted_changes": None}},
    ):
        meta_path.write_text(json.dumps({**good_meta, **bad_patch}), encoding="utf-8")
        out_m = tmp_path / "bad_manifest.json"
        assert (
            ACR.main(
                [
                    "--nct-list",
                    str(nct_list),
                    "--holdout-index",
                    str(HOLDOUT_FIXTURE),
                    "--archive",
                    str(arch),
                    "--out-manifest",
                    str(out_m),
                ]
            )
            == 1
        )
        assert not out_m.exists()


def test_staging_failure_preserves_existing_archive_and_sidecar_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport1, _ = _mock_ctgov_transport({T1: _fictional_study(T1)})
    orig_fetch = ACR.fetch_cohort_studies
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda ids, **kw: orig_fetch(ids, get_fn=transport1, sleep_fn=lambda _: None, **kw),
    )
    nct_list = tmp_path / "ids.txt"
    nct_list.write_text(f"{T1}\n", encoding="utf-8")
    arch = tmp_path / "records.jsonl.gz"
    meta_path = arch.with_name(arch.name + ".meta.json")

    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--out-archive",
                str(arch),
            ]
        )
        == 0
    )
    orig_arch_bytes = arch.read_bytes()
    orig_meta_bytes = meta_path.read_bytes()

    # Simulate an OS failure when syncing the second staged file (.meta.json.part):
    # the pre-existing valid (archive, sidecar) pair must remain intact and verifiable.
    fsync_calls = [0]
    real_fsync = ACR.os.fsync

    def _failing_second_fsync(fd: int) -> None:
        fsync_calls[0] += 1
        if fsync_calls[0] == 2:
            raise OSError("simulated disk full during sidecar staging")
        real_fsync(fd)

    transport2, _ = _mock_ctgov_transport({T1: _fictional_study(T1), T2: _fictional_study(T2)})
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda ids, **kw: orig_fetch(ids, get_fn=transport2, sleep_fn=lambda _: None, **kw),
    )
    monkeypatch.setattr(ACR.os, "fsync", _failing_second_fsync)
    nct_list_2 = tmp_path / "ids2.txt"
    nct_list_2.write_text(f"{T1}\n{T2}\n", encoding="utf-8")

    with pytest.raises(OSError, match="simulated disk full"):
        ACR.main(
            [
                "--nct-list",
                str(nct_list_2),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--out-archive",
                str(arch),
            ]
        )
    assert arch.read_bytes() == orig_arch_bytes
    assert meta_path.read_bytes() == orig_meta_bytes
    assert sorted(p.name for p in tmp_path.iterdir() if ".part-" in p.name or ".bak-" in p.name) == []
    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--archive",
                str(arch),
            ]
        )
        == 0
    )


def test_refuses_torn_ctgov_data_timestamp_writing_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    transport, _ = _mock_ctgov_transport(
        {T1: _fictional_study(T1)},
        version_before_ts="2026-11-27T10:00:05",
        version_after_ts="2026-11-28T10:00:05",
    )
    orig_fetch = ACR.fetch_cohort_studies
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda ids, **kw: orig_fetch(ids, get_fn=transport, sleep_fn=lambda _: None, **kw),
    )

    nct_list = tmp_path / "ids.txt"
    nct_list.write_text(f"{T1}\n", encoding="utf-8")
    out_arch = tmp_path / "records.jsonl.gz"

    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--out-archive",
                str(out_arch),
            ]
        )
        == 1
    )
    assert "dataTimestamp changed" in capsys.readouterr().err
    assert not out_arch.exists()


def test_offline_archive_reuse_is_byte_identical_and_refuses_tampering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport, _ = _mock_ctgov_transport({T1: _fictional_study(T1), T2: _fictional_study(T2)})
    orig_fetch = ACR.fetch_cohort_studies
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda ids, **kw: orig_fetch(ids, get_fn=transport, sleep_fn=lambda _: None, **kw),
    )
    nct_list = tmp_path / "ids.txt"
    nct_list.write_text(f"{T1}\n{T2}\n", encoding="utf-8")
    arch = tmp_path / "records.jsonl.gz"
    m1_path = tmp_path / "manifest_1.json"
    m2_path = tmp_path / "manifest_2.json"

    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--out-archive",
                str(arch),
                "--out-manifest",
                str(m1_path),
                "--cohort-slug",
                "census_5k_v1",
            ]
        )
        == 0
    )

    # Forbid network completely during --archive reuse
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda *a, **kw: pytest.fail("fetch_cohort_studies called during --archive offline mode"),
    )
    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--archive",
                str(arch),
                "--out-manifest",
                str(m2_path),
                "--cohort-slug",
                "census_5k_v1",
            ]
        )
        == 0
    )
    assert m1_path.read_bytes() == m2_path.read_bytes()

    # Codex #4731882289 regression: --out-manifest pointing at the input archive's .meta.json
    # sidecar must be refused before reading or overwriting the sidecar.
    arch_meta_path = arch.with_name(arch.name + ".meta.json")
    orig_sidecar_bytes = arch_meta_path.read_bytes()
    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--archive",
                str(arch),
                "--out-manifest",
                str(arch_meta_path),
            ]
        )
        == 1
    )
    assert arch_meta_path.read_bytes() == orig_sidecar_bytes

    # Tamper with --holdout-index -> refused
    other_idx = tmp_path / "other_index.json"
    other_idx.write_text(
        json.dumps({"rows": [{"nct_id": H1, "in_audit": True}, {"nct_id": T1, "in_audit": False}]}),
        encoding="utf-8",
    )
    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(other_idx),
                "--archive",
                str(arch),
                "--out-manifest",
                str(tmp_path / "manifest_bad.json"),
            ]
        )
        == 1
    )
    assert not (tmp_path / "manifest_bad.json").exists()


@pytest.mark.parametrize(
    "extra_args,expected_code",
    [
        (["--holdout-index", str(HOLDOUT_FIXTURE), "--holdout-index", str(HOLDOUT_FIXTURE)], 2),
        (["--holdout-index", str(HOLDOUT_FIXTURE), "--min-delay-sec", "0.1"], 2),
        (["--holdout-index", str(HOLDOUT_FIXTURE), "--min-delay-sec", "nan"], 2),
        (["--holdout-index", str(HOLDOUT_FIXTURE), "--cohort-slug", "BAD SLUG!"], 2),
    ],
)
def test_cli_rejects_duplicate_or_unsafe_flags_with_exit_2(
    tmp_path: Path, extra_args: list[str], expected_code: int
) -> None:
    nct_list = tmp_path / "ids.txt"
    nct_list.write_text(f"{T1}\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--out-archive",
                str(tmp_path / "out.jsonl.gz"),
                *extra_args,
            ]
        )
    assert exc.value.code == expected_code


def test_refuses_missing_holdout_index_or_repeated_json_keys(tmp_path: Path) -> None:
    sample = tmp_path / "dup_key.json"
    sample.write_text('{"rows": [{"nct_id": "NCT99777703", "nct_id": "NCT99777704"}]}', encoding="utf-8")
    out_arch = tmp_path / "out.jsonl.gz"

    with pytest.raises(SystemExit) as exc:
        ACR.main(["--sample", str(sample), "--out-archive", str(out_arch)])
    assert exc.value.code == 2

    assert (
        ACR.main(
            [
                "--sample",
                str(sample),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--out-archive",
                str(out_arch),
            ]
        )
        == 1
    )
    assert not out_arch.exists()


def test_refuses_dirty_or_unresolvable_producer_before_network_or_manifest_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Verify real producer_info() detects clean vs dirty PRODUCER_PATHS in an isolated git repo.
    repo = tmp_path / "mini_repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "src").mkdir(parents=True)
    for rel in ACR.PRODUCER_PATHS:
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# clean\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, check=True)

    clean_info = ORIG_PRODUCER_INFO(repo)
    assert clean_info["uncommitted_changes"] is False
    assert isinstance(clean_info["pipeline_commit"], str) and len(clean_info["pipeline_commit"]) == 40

    (repo / "scripts" / "acquire_cohort_records.py").write_text("# modified\n", encoding="utf-8")
    dirty_info = ORIG_PRODUCER_INFO(repo)
    assert dirty_info["pipeline_commit"] == clean_info["pipeline_commit"]
    assert dirty_info["uncommitted_changes"] is True

    # 2. First build a clean archive, then switch producer_info to dirty/unresolvable and verify refusal.
    transport, calls = _mock_ctgov_transport({T1: _fictional_study(T1)})
    orig_fetch = ACR.fetch_cohort_studies
    monkeypatch.setattr(
        ACR,
        "fetch_cohort_studies",
        lambda ids, **kw: orig_fetch(ids, get_fn=transport, sleep_fn=lambda _: None, **kw),
    )
    nct_list = tmp_path / "ids.txt"
    nct_list.write_text(f"{T1}\n", encoding="utf-8")
    clean_arch = tmp_path / "clean.jsonl.gz"
    assert (
        ACR.main(
            [
                "--nct-list",
                str(nct_list),
                "--holdout-index",
                str(HOLDOUT_FIXTURE),
                "--out-archive",
                str(clean_arch),
            ]
        )
        == 0
    )

    calls.clear()
    for bad_prod in (
        dirty_info,
        {"repository": "civicsample-engine", "pipeline_commit": None, "uncommitted_changes": None},
    ):
        monkeypatch.setattr(ACR, "producer_info", lambda root=ACR.ROOT, _p=bad_prod: dict(_p))
        dirty_arch = tmp_path / "dirty.jsonl.gz"
        dirty_manifest = tmp_path / "dirty_manifest.json"
        assert (
            ACR.main(
                [
                    "--nct-list",
                    str(nct_list),
                    "--holdout-index",
                    str(HOLDOUT_FIXTURE),
                    "--out-archive",
                    str(dirty_arch),
                    "--out-manifest",
                    str(dirty_manifest),
                ]
            )
            == 1
        )
        assert calls == []  # refused BEFORE any CT.gov request
        assert not dirty_arch.exists()
        assert not dirty_manifest.exists()

        assert (
            ACR.main(
                [
                    "--nct-list",
                    str(nct_list),
                    "--holdout-index",
                    str(HOLDOUT_FIXTURE),
                    "--archive",
                    str(clean_arch),
                    "--out-manifest",
                    str(dirty_manifest),
                ]
            )
            == 1
        )
        assert not dirty_manifest.exists()
        assert "refused:" in capsys.readouterr().err
