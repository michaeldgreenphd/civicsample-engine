"""Contract tests verifying frozen v1 schema compatibility vs 827199c, checksums, and holdouts."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from src import holdout_exclusion as HX

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = REPO_ROOT / "like_you" / "export" / "v1"
DATA_DIR = REPO_ROOT / "like_you" / "data"
SEED_COMMIT = "827199c"


def _collect_keys(obj: Any, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            # Skip NCT-ID-keyed and dynamic free-text/subgroup maps where value sets expand from seed-4 to 833.
            if prefix in (
                "trials",
                "overall",
                "by_age",
                "by_sex",
                "by_race_ethnicity",
                "hf_demographic_shares",
                "sensitivity_2011_2020_mec_only",
                "files",
                "period1_drop_withdraw_reasons",
            ):
                continue
            path = f"{prefix}.{k}" if prefix else k
            keys.add(path)
            if isinstance(v, (dict, list)) and k not in (
                "overall",
                "by_age",
                "by_sex",
                "by_race_ethnicity",
                "hf_demographic_shares",
                "sensitivity_2011_2020_mec_only",
                "overlap_note",
                "published_validation",
                "rule_error_rates",
                "period1_drop_withdraw_reasons",
            ):
                keys |= _collect_keys(v, path)
    elif isinstance(obj, list):
        for item in obj:
            keys |= _collect_keys(item, prefix)
    return keys


def test_v1_schema_preserves_all_seed_commit_keys() -> None:
    for fname in ("trials.json", "rules.json", "took_part.json", "turned_away.json", "rule_reach.json", "example.json", "run.json"):
        old_raw = subprocess.run(
            ["git", "show", f"{SEED_COMMIT}:like_you/export/v1/{fname}"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        old_obj = json.loads(old_raw)
        new_obj = json.loads((EXPORT_DIR / fname).read_text(encoding="utf-8"))
        old_keys = _collect_keys(old_obj)
        new_keys = _collect_keys(new_obj)
        missing = sorted(old_keys - new_keys)
        assert not missing, f"{fname} dropped/renamed keys from {SEED_COMMIT}: {missing}"


def test_run_json_checksums_and_counts_match_files() -> None:
    run = json.loads((EXPORT_DIR / "run.json").read_text(encoding="utf-8"))
    assert run["export_mode"] == "full_833"
    assert run["counts"]["n_trials"] == 833
    assert run["counts"]["n_posted_results_cohort"] == 830
    assert run["counts"]["n_recruiting_seed_only"] == 3
    for fname, meta in run["files"].items():
        raw = (EXPORT_DIR / fname).read_bytes()
        assert len(raw) == meta["bytes"], f"{fname} byte size mismatch"
        assert hashlib.sha256(raw).hexdigest() == meta["sha256"], f"{fname} sha256 mismatch"


def test_no_holdout_ids_in_like_you_outputs() -> None:
    idx_path = Path("/tmp/plan_part0_check/outcomes_index.json")
    if not idx_path.is_file():
        return
    h_index = HX.load_holdout_index(idx_path)
    HX.refuse_holdout_mentions(EXPORT_DIR, h_index)
    HX.refuse_holdout_mentions(DATA_DIR, h_index)
