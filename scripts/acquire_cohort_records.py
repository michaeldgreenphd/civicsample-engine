#!/usr/bin/env python3
"""Acquire and freeze full ClinicalTrials.gov API v2 records for a sampled cohort (manual only).

Usage:
  # 1. Live rate-limited (<= 2 req/s), /api/v2/version-bracketed acquisition + cohort manifest:
  python3 scripts/acquire_cohort_records.py \
      --sample sample.json \
      --holdout-index ../clinical-trial-populations/data/outcomes/index.json \
      --out-archive census-work/cohort_records.jsonl.gz \
      --out-manifest census-work/cohort_manifest.json \
      --cohort-slug census_5k_v1

  # 2. Offline verification and manifest generation from a frozen archive:
  python3 scripts/acquire_cohort_records.py \
      --sample sample.json \
      --archive census-work/cohort_records.jsonl.gz \
      --holdout-index ../clinical-trial-populations/data/outcomes/index.json \
      --out-manifest census-work/cohort_manifest.json \
      --cohort-slug census_5k_v1

Safety and provenance invariants:
  - ``--holdout-index`` is mandatory and cannot be supplied more than once. Any trial marked
    ``in_audit: true`` in that index is an evaluation holdout: it is dropped from ``--sample`` or
    ``--nct-list`` BEFORE any network request is made, and every study returned by ClinicalTrials.gov
    (or read from ``--archive``) is checked on both primary ``nctId`` and ``nctIdAliases`` before
    storing, parsing, or writing manifest rows.
  - Holdouts are reported strictly by index total (``"<N> excluded"``) alongside ``index_sha256`` and
    ``rules_version``, never by how many holdouts matched a query or sample list, and error messages
    report counts and positions only, never a trial ID.
  - Live fetches enforce ``min_delay_sec >= 0.5`` seconds (<= 2 requests/s) and bracket all study
    requests between two ``/api/v2/version`` observations; if ``dataTimestamp`` changes mid-run, the
    torn pull is refused before anything is written.
  - When ``--out-manifest`` is given, writes an M1/M3/M4-compatible cohort manifest carrying each
    acquired non-holdout trial (``in_audit: false``, ``protocol``, ``sap``, ``primary_outcomes_count``,
    ``cohorts``) plus stub rows ``{"nct_id": ..., "in_audit": true}`` copied strictly from
    ``--holdout-index`` and nothing else (``docs/census_iteration_playbook.md`` section 5).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Callable, Final, Iterable, Mapping, Sequence

import requests

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import document_indexer as M1  # noqa: E402
from src import holdout_exclusion as HX  # noqa: E402
from src import holdout_guard as HG  # noqa: E402
from src import outcomes_layout as M3  # noqa: E402

CTGOV_API: Final[str] = "https://clinicaltrials.gov/api/v2"
USER_AGENT: Final[str] = "civicsample-cohort-acquire/1.0"
ARCHIVE_SCHEMA: Final[str] = "civicsample-cohort-records-archive/1"
MIN_FLOOR_DELAY_SEC: Final[float] = 0.5
DEFAULT_DELAY_SEC: Final[float] = 0.55
DEFAULT_BATCH_SIZE: Final[int] = 25
MAX_BATCH_SIZE: Final[int] = 100
MAX_ATTEMPTS: Final[int] = 5
RETRY_STATUSES: Final[frozenset[int]] = frozenset({429, 500, 502, 503, 504})
GIT_COMMIT_RE: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{40}\Z", re.ASCII)
HEX64_RE: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}\Z", re.ASCII)

PRODUCER_PATHS: Final[tuple[str, ...]] = (
    "scripts/acquire_cohort_records.py",
    "src/holdout_exclusion.py",
    "src/holdout_guard.py",
    "src/document_indexer.py",
    "src/outcomes_layout.py",
    "src/citation_verifier.py",
)


class CohortAcquisitionError(Exception):
    """Raised when input validation, registry acquisition, or archive verification fails."""


class _SingleValueAction(argparse.Action):
    """Refuse a single-valued CLI flag supplied more than once (exit 2)."""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: Any,
        option_string: str | None = None,
    ) -> None:
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"{option_string or self.dest} may not be given more than once")
        setattr(namespace, self.dest, values)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _gzip_deterministic(raw: bytes) -> bytes:
    """Deterministic gzip bytes (mtime=0, OS header byte 0xFF) independent of platform."""
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as gz:
        gz.write(raw)
    out = bytearray(buf.getvalue())
    out[9] = 0xFF
    return bytes(out)


def _refuse_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in pairs:
        if key in out:
            raise CohortAcquisitionError(
                "JSON input repeats a key inside one object; refusing ambiguous object"
            )
        out[key] = val
    return out


def _refuse_constant(name: str) -> Any:
    raise CohortAcquisitionError(f"JSON input holds non-JSON constant {name}")


def loads_strict_json(text: str, label: str) -> Any:
    try:
        return json.loads(
            text,
            object_pairs_hook=_refuse_repeated_keys,
            parse_constant=_refuse_constant,
        )
    except CohortAcquisitionError as exc:
        raise CohortAcquisitionError(f"{label}: {exc}") from None
    except ValueError as exc:
        raise CohortAcquisitionError(f"{label}: invalid UTF-8 JSON ({type(exc).__name__})") from None


def holdout_report_block(index: HX.HoldoutIndex) -> dict[str, Any]:
    """Summary block reporting holdouts strictly by index count ('<N> excluded'), never split."""
    return {
        "reported": f"{index.n_holdouts} excluded",
        "holdouts_in_index": index.n_holdouts,
        "index_sha256": index.sha256,
        "rules_version": HX.RULES_VERSION,
        "matched_on": ["nctId", "nctIdAliases"],
    }


def study_matches_holdout(study: Any, exclusion: HX.HoldoutExclusion, where: str) -> bool:
    """True when a CT.gov study record's primary nctId or any nctIdAliases entry is a holdout."""
    tid = HX.record_trial_id(study, where)
    if exclusion.is_holdout(tid):
        return True
    if isinstance(study, Mapping):
        ps = study.get("protocolSection")
        ident = ps.get("identificationModule") if isinstance(ps, Mapping) else None
        aliases = ident.get("nctIdAliases") if isinstance(ident, Mapping) else None
        if isinstance(aliases, list):
            for alias in aliases:
                if exclusion.is_holdout(alias):
                    return True
    return False


def producer_info(root: Path = ROOT) -> dict[str, Any]:
    """Resolve current repository commit and dirty state across producing files."""
    commit: str | None = None
    dirty: bool | None = None
    try:
        cp = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
        )
        if cp.returncode == 0 and GIT_COMMIT_RE.match(cp.stdout.strip()):
            commit = cp.stdout.strip()
            sp = subprocess.run(
                ["git", "status", "--porcelain", "--", *PRODUCER_PATHS],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
            if sp.returncode == 0:
                dirty = bool(sp.stdout.strip())
            else:
                commit, dirty = None, None
    except OSError:
        commit, dirty = None, None
    return {
        "repository": "civicsample-engine",
        "pipeline_commit": commit,
        "uncommitted_changes": dirty,
    }


def require_clean_producer(prod: Mapping[str, Any]) -> str:
    """Require a resolved 40-hex commit and zero uncommitted edits across PRODUCER_PATHS."""
    if prod.get("repository") != "civicsample-engine":
        raise CohortAcquisitionError("invalid producer repository metadata")
    dirty = prod.get("uncommitted_changes")
    commit = prod.get("pipeline_commit")
    if dirty is True:
        raise CohortAcquisitionError(
            "producing files in PRODUCER_PATHS have uncommitted changes; commit before acquiring "
            "records or writing a cohort manifest"
        )
    if dirty is not False or not isinstance(commit, str) or not GIT_COMMIT_RE.match(commit):
        raise CohortAcquisitionError(
            "producer pipeline_commit could not be resolved from a clean git checkout"
        )
    return commit


def load_target_nct_ids(
    *,
    sample_path: Path | None,
    nct_list_path: Path | None,
    exclusion: HX.HoldoutExclusion,
) -> tuple[list[str], dict[str, list[str]]]:
    """Load target NCT IDs and optional per-trial standard_cohorts, dropping holdouts BEFORE any request.

    Holdout check runs before canonical shape validation so a padded or lower-cased holdout ID in an
    input is dropped silently as a holdout rather than triggering a format error. Error messages name
    file names, counts, and 0-based positions only, never a trial ID.
    """
    if (sample_path is None) == (nct_list_path is None):
        raise CohortAcquisitionError("Exactly one of --sample or --nct-list is required")

    kept: list[str] = []
    seen: dict[str, int] = {}
    bad_positions: list[int] = []
    dup_positions: list[int] = []
    explicit_cohorts_by_nct: dict[str, list[str]] = {}

    if nct_list_path is not None:
        try:
            lines = nct_list_path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            raise CohortAcquisitionError(
                f"{nct_list_path.name}: cannot read NCT list ({type(exc).__name__})"
            ) from None
        pos = -1
        for raw_line in lines:
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            pos += 1
            if exclusion.is_holdout(raw_line) or exclusion.is_holdout(stripped):
                continue
            if not HG.is_canonical_nct_id(stripped):
                bad_positions.append(pos)
                continue
            if stripped in seen:
                dup_positions.append(pos)
                continue
            seen[stripped] = pos
            kept.append(stripped)
        source_name = nct_list_path.name
    else:
        assert sample_path is not None
        try:
            raw_text = sample_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise CohortAcquisitionError(
                f"{sample_path.name}: cannot read sample file ({type(exc).__name__})"
            ) from None

        if sample_path.name.endswith(".jsonl"):
            rows_raw: list[Any] = [
                loads_strict_json(ln, f"{sample_path.name} line {idx + 1}")
                for idx, ln in enumerate(raw_text.splitlines())
                if ln.strip()
            ]
        else:
            payload = loads_strict_json(raw_text, sample_path.name)
            if isinstance(payload, list):
                rows_raw = payload
            elif isinstance(payload, dict):
                list_keys = [k for k in ("rows", "data", "trials") if k in payload]
                if len(list_keys) != 1 or not isinstance(payload[list_keys[0]], list):
                    raise CohortAcquisitionError(
                        f"{sample_path.name}: sample JSON object must carry exactly one list under "
                        "'rows', 'data', or 'trials'"
                    )
                rows_raw = payload[list_keys[0]]
            else:
                raise CohortAcquisitionError(
                    f"{sample_path.name}: sample JSON must be an object or list"
                )

        for pos, row in enumerate(rows_raw):
            if not isinstance(row, dict):
                raise CohortAcquisitionError(
                    f"{sample_path.name}: sample entry at position {pos} is not an object"
                )
            raw_id = row.get("nct_id")
            if exclusion.is_holdout(raw_id):
                continue
            if not HG.is_canonical_nct_id(raw_id):
                bad_positions.append(pos)
                continue
            assert isinstance(raw_id, str)
            if raw_id in seen:
                dup_positions.append(pos)
                continue
            seen[raw_id] = pos
            kept.append(raw_id)

            raw_cohorts = row.get("standard_cohorts")
            if raw_cohorts is None:
                raw_cohorts = row.get("cohorts")
            if raw_cohorts is not None:
                if isinstance(raw_cohorts, (str, bytes)) or not isinstance(raw_cohorts, Sequence):
                    raise CohortAcquisitionError(
                        f"{sample_path.name}: cohorts at position {pos} must be a list of strings"
                    )
                validated_slugs: list[str] = []
                for c_pos, slug in enumerate(raw_cohorts):
                    if not isinstance(slug, str) or not M3.COHORT_RE.fullmatch(slug):
                        raise CohortAcquisitionError(
                            f"{sample_path.name}: invalid cohort slug at row {pos}, item {c_pos}"
                        )
                    validated_slugs.append(slug)
                explicit_cohorts_by_nct[raw_id] = sorted(set(validated_slugs))
        source_name = sample_path.name

    if bad_positions:
        shown = ", ".join(str(p) for p in bad_positions[:5])
        raise CohortAcquisitionError(
            f"{source_name}: {len(bad_positions)} entry/entries lack a canonical ^NCT[0-9]{{8}}$ ID "
            f"(position(s) {shown})"
        )
    if dup_positions:
        shown = ", ".join(str(p) for p in dup_positions[:5])
        raise CohortAcquisitionError(
            f"{source_name}: {len(dup_positions)} duplicate NCT ID(s) at position(s) {shown}"
        )
    if not kept:
        raise CohortAcquisitionError(
            f"{source_name}: zero non-holdout trials remain to acquire"
        )
    return sorted(kept), explicit_cohorts_by_nct


def _validate_output_path(path: Path, forbidden_inputs: Sequence[Path], label: str) -> Path:
    if os.path.islink(path):
        raise CohortAcquisitionError(f"refusing symlinked {label} path: {path.name}")
    for parent in (path.parent, *path.parent.parents):
        if os.path.islink(parent):
            raise CohortAcquisitionError(f"refusing symlinked ancestor directory for {label}")
    resolved = path.resolve()
    if resolved.exists() and resolved.is_dir():
        raise CohortAcquisitionError(f"refusing directory as {label} file path: {path.name}")
    for inp in forbidden_inputs:
        if resolved == inp.resolve():
            raise CohortAcquisitionError(f"{label} may not overwrite input file {inp.name}")
    return path


def _write_staged_outputs(outputs: Sequence[tuple[Path, bytes]]) -> None:
    """Stage and fsync all output files before replacing any destination, rolling back on swap error."""
    resolved_dests = {dest.resolve() for dest, _ in outputs}
    if len(resolved_dests) != len(outputs):
        raise CohortAcquisitionError("refusing duplicate output destination paths")
    pid = os.getpid()
    staged: list[tuple[Path, Path]] = []
    backups: list[tuple[Path, Path]] = []
    replaced: list[Path] = []
    try:
        for idx, (dest, data) in enumerate(outputs):
            if os.path.islink(dest):
                raise CohortAcquisitionError(f"refusing to write through symlink: {dest.name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if os.path.islink(dest.parent):
                raise CohortAcquisitionError(f"refusing symlinked parent directory for {dest.name}")
            tmp = dest.with_name(f".{dest.name}.part-{pid}-{idx}")
            if os.path.lexists(tmp):
                if os.path.islink(tmp):
                    raise CohortAcquisitionError(f"refusing symlinked staging file {tmp.name}")
                tmp.unlink()
            staged.append((tmp, dest))
            with open(tmp, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())

        for idx, (_tmp, dest) in enumerate(staged):
            if os.path.lexists(dest):
                if os.path.islink(dest):
                    raise CohortAcquisitionError(f"refusing to replace symlink: {dest.name}")
                bak = dest.with_name(f".{dest.name}.bak-{pid}-{idx}")
                if os.path.lexists(bak):
                    if os.path.islink(bak):
                        raise CohortAcquisitionError(f"refusing symlinked backup path {bak.name}")
                    bak.unlink()
                os.replace(dest, bak)
                backups.append((bak, dest))

        for tmp, dest in staged:
            os.replace(tmp, dest)
            replaced.append(dest)
    except BaseException:
        for tmp, _dest in staged:
            if os.path.lexists(tmp) and not os.path.islink(tmp):
                try:
                    tmp.unlink()
                except OSError:
                    pass
        for dest in replaced:
            if os.path.lexists(dest) and not os.path.islink(dest):
                try:
                    dest.unlink()
                except OSError:
                    pass
        for bak, dest in reversed(backups):
            if os.path.lexists(bak) and not os.path.islink(bak):
                try:
                    os.replace(bak, dest)
                except OSError:
                    pass
        raise
    else:
        for bak, _dest in backups:
            if os.path.lexists(bak) and not os.path.islink(bak):
                try:
                    bak.unlink()
                except OSError:
                    pass


def _validate_utc_instant(value: Any, label: str) -> datetime:
    """Require an ISO-8601 date-time string with explicit UTC offset ('Z' or '+00:00')."""
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)\Z", value)
    ):
        raise CohortAcquisitionError(f"{label} must be an ISO-8601 UTC timestamp ending Z or +00:00")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CohortAcquisitionError(f"{label} is not a valid calendar timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise CohortAcquisitionError(f"{label} must carry UTC offset 0")
    return parsed


EXPECTED_ARCHIVE_META_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema",
        "source",
        "archive",
        "retrieved_started_at",
        "retrieved_finished_at",
        "ctgov_version_before",
        "ctgov_version_after",
        "min_delay_sec",
        "batch_size",
        "input_requested_ids_sha256",
        "archived_ids_sha256",
        "n_records_archived",
        "bytes_uncompressed",
        "bytes_compressed",
        "sha256_uncompressed",
        "sha256_compressed",
        "holdouts",
        "producer",
    }
)


def _validate_archive_meta_contract(
    meta: Any,
    *,
    archive_name: str,
    holdout_index: HX.HoldoutIndex,
) -> dict[str, Any]:
    """Validate the full `.meta.json` sidecar schema and provenance contract."""
    if not isinstance(meta, dict) or meta.get("schema") != ARCHIVE_SCHEMA:
        raise CohortAcquisitionError(f"{archive_name}.meta.json: unsupported or malformed archive metadata")
    if set(meta) != EXPECTED_ARCHIVE_META_KEYS:
        raise CohortAcquisitionError(f"{archive_name}.meta.json: unexpected or missing metadata keys")
    if meta.get("source") != "ClinicalTrials.gov API v2 (/api/v2/studies)":
        raise CohortAcquisitionError(f"{archive_name}.meta.json: invalid 'source'")
    if meta.get("archive") != archive_name:
        raise CohortAcquisitionError(f"{archive_name}.meta.json: 'archive' does not match filename")

    started_dt = _validate_utc_instant(
        meta.get("retrieved_started_at"), f"{archive_name}.meta.json retrieved_started_at"
    )
    finished_dt = _validate_utc_instant(
        meta.get("retrieved_finished_at"), f"{archive_name}.meta.json retrieved_finished_at"
    )
    if finished_dt < started_dt:
        raise CohortAcquisitionError(
            f"{archive_name}.meta.json: retrieved_finished_at precedes retrieved_started_at"
        )

    for vkey in ("ctgov_version_before", "ctgov_version_after"):
        vobj = meta.get(vkey)
        if not isinstance(vobj, dict) or set(vobj) != {"apiVersion", "dataTimestamp"}:
            raise CohortAcquisitionError(f"{archive_name}.meta.json: malformed {vkey}")
        if not all(isinstance(vobj.get(k), str) and vobj[k].strip() for k in ("apiVersion", "dataTimestamp")):
            raise CohortAcquisitionError(f"{archive_name}.meta.json: empty {vkey} fields")
    if meta["ctgov_version_before"]["dataTimestamp"] != meta["ctgov_version_after"]["dataTimestamp"]:
        raise CohortAcquisitionError(f"{archive_name}.meta.json: mismatched version dataTimestamp")

    delay = meta.get("min_delay_sec")
    if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay < MIN_FLOOR_DELAY_SEC:
        raise CohortAcquisitionError(f"{archive_name}.meta.json: invalid min_delay_sec")
    bsize = meta.get("batch_size")
    if isinstance(bsize, bool) or not isinstance(bsize, int) or not (1 <= bsize <= MAX_BATCH_SIZE):
        raise CohortAcquisitionError(f"{archive_name}.meta.json: invalid batch_size")

    for int_key in ("n_records_archived", "bytes_uncompressed", "bytes_compressed"):
        val = meta.get(int_key)
        if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
            raise CohortAcquisitionError(f"{archive_name}.meta.json: {int_key} must be a positive int")

    for sha_key in (
        "input_requested_ids_sha256",
        "archived_ids_sha256",
        "sha256_uncompressed",
        "sha256_compressed",
    ):
        sval = meta.get(sha_key)
        if not isinstance(sval, str) or not HEX64_RE.match(sval):
            raise CohortAcquisitionError(f"{archive_name}.meta.json: {sha_key} must be 64 lowercase hex")

    holdouts_meta = meta.get("holdouts")
    expected_holdouts = holdout_report_block(holdout_index)
    if not isinstance(holdouts_meta, dict) or holdouts_meta.get("index_sha256") != holdout_index.sha256:
        raise HX.HoldoutIndexError(
            f"{archive_name}.meta.json: archive was built under a different --holdout-index sha256"
        )
    if holdouts_meta.get("rules_version") != HX.RULES_VERSION:
        raise HX.HoldoutIndexError(f"{archive_name}.meta.json: archive holdouts.rules_version mismatch")
    if holdouts_meta != expected_holdouts:
        raise HX.HoldoutIndexError(f"{archive_name}.meta.json: holdouts block does not match --holdout-index")

    prod = meta.get("producer")
    if (
        not isinstance(prod, dict)
        or set(prod) != {"repository", "pipeline_commit", "uncommitted_changes"}
        or prod.get("repository") != "civicsample-engine"
    ):
        raise CohortAcquisitionError(f"{archive_name}.meta.json: malformed producer metadata")
    pcommit = prod.get("pipeline_commit")
    pdirty = prod.get("uncommitted_changes")
    if not isinstance(pcommit, str) or not GIT_COMMIT_RE.match(pcommit):
        raise CohortAcquisitionError(f"{archive_name}.meta.json: invalid or missing producer.pipeline_commit")
    if pdirty is not False:
        raise CohortAcquisitionError(
            f"{archive_name}.meta.json: producer.uncommitted_changes must be false (clean commit required)"
        )
    return meta


def fetch_cohort_studies(
    nct_ids: Sequence[str],
    *,
    exclusion: HX.HoldoutExclusion,
    min_delay_sec: float = DEFAULT_DELAY_SEC,
    batch_size: int = DEFAULT_BATCH_SIZE,
    get_fn: Callable[[str, dict[str, Any]], Any] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock_fn: Callable[[], float] = time.monotonic,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch full CT.gov v2 study records for non-holdout ``nct_ids`` with version bracketing."""
    if (
        isinstance(min_delay_sec, bool)
        or not isinstance(min_delay_sec, (int, float))
        or not math.isfinite(min_delay_sec)
        or min_delay_sec < MIN_FLOOR_DELAY_SEC
    ):
        raise CohortAcquisitionError(
            f"--min-delay-sec must be a finite number >= {MIN_FLOOR_DELAY_SEC}s (<= 2 req/s)"
        )
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not (1 <= batch_size <= MAX_BATCH_SIZE):
        raise CohortAcquisitionError(f"--batch-size must be an integer in 1..{MAX_BATCH_SIZE}")

    # Defence in depth: verify caller gave zero holdout IDs before any HTTP call.
    clean_ids: list[str] = []
    for raw_id in nct_ids:
        if exclusion.is_holdout(raw_id):
            continue
        if not HG.is_canonical_nct_id(raw_id):
            raise CohortAcquisitionError("fetch_cohort_studies received a non-canonical NCT ID")
        clean_ids.append(raw_id)
    ordered_requested = sorted(set(clean_ids))
    if not ordered_requested:
        raise CohortAcquisitionError("Zero non-holdout NCT IDs to fetch")

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    transport = get_fn or (lambda url, params: session.get(url, params=params, timeout=120))
    last_call = [0.0]
    first_done = [False]

    def _request_json(url: str, params: dict[str, Any], label: str) -> dict[str, Any]:
        last_err = "unknown error"
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if first_done[0]:
                wait = min_delay_sec - (clock_fn() - last_call[0])
                if wait > 0:
                    sleep_fn(wait)
            try:
                resp = transport(url, params)
            except requests.RequestException as exc:
                last_call[0] = clock_fn()
                first_done[0] = True
                last_err = type(exc).__name__
            else:
                last_call[0] = clock_fn()
                first_done[0] = True
                status = getattr(resp, "status_code", None)
                if status == 200:
                    raw_text = resp.content.decode("utf-8") if hasattr(resp, "content") else resp.text
                    parsed = loads_strict_json(raw_text, label)
                    if not isinstance(parsed, dict):
                        raise CohortAcquisitionError(f"{label}: expected JSON object from CT.gov")
                    return parsed
                last_err = f"HTTP {status}"
                if status not in RETRY_STATUSES:
                    break
            if attempt < MAX_ATTEMPTS:
                sleep_fn(min(30.0, float(min_delay_sec * (2**attempt))))
        raise CohortAcquisitionError(f"{label}: CT.gov request failed ({last_err})")

    def _check_version_obj(ver: dict[str, Any], which: str) -> dict[str, str]:
        api_ver = ver.get("apiVersion")
        data_ts = ver.get("dataTimestamp")
        if not (isinstance(api_ver, str) and api_ver.strip() and isinstance(data_ts, str) and data_ts.strip()):
            raise CohortAcquisitionError(f"CT.gov /version ({which}) missing apiVersion or dataTimestamp")
        return {"apiVersion": api_ver.strip(), "dataTimestamp": data_ts.strip()}

    started_at = _utc_now()
    ver_before = _check_version_obj(_request_json(f"{CTGOV_API}/version", {}, "version_before"), "before")

    by_nct: dict[str, dict[str, Any]] = {}
    alias_holdout_drops: set[str] = set()

    for batch_idx, offset in enumerate(range(0, len(ordered_requested), batch_size)):
        batch = ordered_requested[offset : offset + batch_size]
        batch_set = set(batch)
        token: str | None = None
        pages = 0
        returned_in_batch: set[str] = set()

        while True:
            pages += 1
            if pages > len(batch) + 2:
                raise CohortAcquisitionError(f"batch {batch_idx}: pagination exceeded expected page bound")
            params: dict[str, Any] = {
                "filter.ids": ",".join(batch),
                "pageSize": MAX_BATCH_SIZE,
                "format": "json",
            }
            if token is not None:
                params["pageToken"] = token
            body = _request_json(f"{CTGOV_API}/studies", params, f"studies_batch_{batch_idx}")
            studies = body.get("studies")
            if studies is None:
                studies = []
            if not isinstance(studies, list):
                raise CohortAcquisitionError(f"batch {batch_idx}: CT.gov 'studies' field is not a list")

            for st in studies:
                if not isinstance(st, dict):
                    raise CohortAcquisitionError(f"batch {batch_idx}: study payload is not an object")
                if study_matches_holdout(st, exclusion, f"batch {batch_idx} study"):
                    # Whether the batch requested this study's primary nctId (whose nctIdAliases
                    # revealed a holdout) or requested an alias of a holdout study, drop the study
                    # completely and mark the matched batch entry as holdout-dropped.
                    raw_tid = HX.record_trial_id(st, f"batch {batch_idx} study")
                    if isinstance(raw_tid, str) and raw_tid.strip().upper() in batch_set:
                        alias_holdout_drops.add(raw_tid.strip().upper())
                    ps = st.get("protocolSection")
                    ident = ps.get("identificationModule") if isinstance(ps, Mapping) else None
                    aliases = ident.get("nctIdAliases") if isinstance(ident, Mapping) else None
                    if isinstance(aliases, list):
                        for al in aliases:
                            if isinstance(al, str) and al.strip().upper() in batch_set:
                                alias_holdout_drops.add(al.strip().upper())
                    continue

                tid = HX.record_trial_id(st, f"batch {batch_idx} study")
                if not HG.is_canonical_nct_id(tid):
                    raise CohortAcquisitionError(f"batch {batch_idx}: returned study lacks canonical nctId")
                assert isinstance(tid, str)
                if tid not in batch_set:
                    raise CohortAcquisitionError(
                        f"batch {batch_idx}: registry returned an unrequested canonical nctId "
                        "(likely a merged alias); refusing silent trial substitution"
                    )
                if tid in by_nct and by_nct[tid] != st:
                    raise CohortAcquisitionError(f"batch {batch_idx}: conflicting duplicate payload")
                by_nct[tid] = st
                returned_in_batch.add(tid)

            next_tok = body.get("nextPageToken")
            if next_tok is None or next_tok == "":
                break
            if not isinstance(next_tok, str):
                raise CohortAcquisitionError(f"batch {batch_idx}: non-string nextPageToken")
            token = next_tok

        missing = batch_set - returned_in_batch - alias_holdout_drops
        if missing:
            raise CohortAcquisitionError(
                f"batch {batch_idx}: {len(missing)} requested study record(s) not returned by CT.gov"
            )

    ver_after = _check_version_obj(_request_json(f"{CTGOV_API}/version", {}, "version_after"), "after")
    finished_at = _utc_now()

    if ver_before["dataTimestamp"] != ver_after["dataTimestamp"]:
        raise CohortAcquisitionError(
            f"CT.gov dataTimestamp changed during acquisition ({ver_before['dataTimestamp']} -> "
            f"{ver_after['dataTimestamp']}); refusing torn cohort archive"
        )

    ordered_studies = [by_nct[k] for k in sorted(by_nct)]
    if not ordered_studies:
        raise CohortAcquisitionError("Zero non-holdout studies remain after alias holdout filtering")

    acq_info: dict[str, Any] = {
        "retrieved_started_at": started_at,
        "retrieved_finished_at": finished_at,
        "ctgov_version_before": ver_before,
        "ctgov_version_after": ver_after,
        "min_delay_sec": float(min_delay_sec),
        "batch_size": batch_size,
        "input_requested_ids_sha256": _sha256_bytes("\n".join(ordered_requested).encode("utf-8")),
        "archived_ids_sha256": _sha256_bytes("\n".join(sorted(by_nct)).encode("utf-8")),
    }
    return ordered_studies, acq_info


def encode_studies_jsonl(studies: Sequence[dict[str, Any]]) -> bytes:
    """Canonical sorted-key UTF-8 JSONL bytes ordered by canonical nctId."""
    keyed: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()
    for st in studies:
        tid = HX.record_trial_id(st, "encoded study")
        if not HG.is_canonical_nct_id(tid):
            raise CohortAcquisitionError("encode_studies_jsonl: study lacks canonical nctId")
        assert isinstance(tid, str)
        if tid in seen:
            raise CohortAcquisitionError("encode_studies_jsonl: duplicate study nctId")
        seen.add(tid)
        keyed.append((tid, st))
    keyed.sort(key=lambda item: item[0])
    return b"".join(
        (json.dumps(st, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
        for _, st in keyed
    )


def write_frozen_archive(
    studies: Sequence[dict[str, Any]],
    *,
    archive_path: Path,
    acq_info: Mapping[str, Any],
    holdout_index: HX.HoldoutIndex,
    producer: Mapping[str, Any],
    forbidden_inputs: Sequence[Path],
    extra_outputs: Sequence[tuple[Path, bytes]] = (),
) -> dict[str, Any]:
    """Write deterministic `.jsonl.gz` and `.meta.json` (plus any co-staged outputs) atomically."""
    _validate_output_path(archive_path, forbidden_inputs, "--out-archive")
    meta_path = archive_path.with_name(archive_path.name + ".meta.json")
    _validate_output_path(meta_path, forbidden_inputs, "archive .meta.json")

    raw_bytes = encode_studies_jsonl(studies)
    gz_bytes = _gzip_deterministic(raw_bytes)
    meta: dict[str, Any] = {
        "schema": ARCHIVE_SCHEMA,
        "source": "ClinicalTrials.gov API v2 (/api/v2/studies)",
        "archive": archive_path.name,
        **dict(acq_info),
        "n_records_archived": len(studies),
        "bytes_uncompressed": len(raw_bytes),
        "bytes_compressed": len(gz_bytes),
        "sha256_uncompressed": _sha256_bytes(raw_bytes),
        "sha256_compressed": _sha256_bytes(gz_bytes),
        "holdouts": holdout_report_block(holdout_index),
        "producer": dict(producer),
    }
    _validate_archive_meta_contract(meta, archive_name=archive_path.name, holdout_index=holdout_index)
    meta_bytes = (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode("utf-8")

    if HX.count_holdout_mentions(raw_bytes, holdout_index.ids) != 0:
        raise HX.HoldoutIndexError("Archive payload mentions an in_audit holdout trial; refusing write")
    if HX.count_holdout_mentions(meta_bytes, holdout_index.ids) != 0:
        raise HX.HoldoutIndexError("Archive metadata mentions an in_audit holdout trial; refusing write")

    _write_staged_outputs([(archive_path, gz_bytes), (meta_path, meta_bytes), *extra_outputs])
    return meta


def load_frozen_archive(
    archive_path: Path,
    *,
    exclusion: HX.HoldoutExclusion,
    expected_nct_ids: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Verify `.jsonl.gz` against its full `.meta.json` contract and filter/refuse any holdout."""
    meta_path = archive_path.with_name(archive_path.name + ".meta.json")
    if not archive_path.is_file():
        raise CohortAcquisitionError(f"{archive_path.name}: archive file does not exist")
    if not meta_path.is_file():
        raise CohortAcquisitionError(f"{meta_path.name}: metadata sidecar does not exist")

    try:
        meta_text = meta_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CohortAcquisitionError(
            f"{meta_path.name}: cannot read metadata sidecar ({type(exc).__name__})"
        ) from None
    raw_meta = loads_strict_json(meta_text, meta_path.name)
    meta = _validate_archive_meta_contract(
        raw_meta,
        archive_name=archive_path.name,
        holdout_index=exclusion.index,
    )

    try:
        gz_bytes = archive_path.read_bytes()
    except OSError as exc:
        raise CohortAcquisitionError(
            f"{archive_path.name}: cannot read archive ({type(exc).__name__})"
        ) from None
    if len(gz_bytes) != meta["bytes_compressed"] or _sha256_bytes(gz_bytes) != meta["sha256_compressed"]:
        raise CohortAcquisitionError(f"{archive_path.name}: compressed bytes/sha256 mismatch")
    try:
        raw_bytes = gzip.decompress(gz_bytes)
    except OSError as exc:
        raise CohortAcquisitionError(f"{archive_path.name}: invalid gzip stream ({type(exc).__name__})") from None
    if len(raw_bytes) != meta["bytes_uncompressed"] or _sha256_bytes(raw_bytes) != meta["sha256_uncompressed"]:
        raise CohortAcquisitionError(f"{archive_path.name}: uncompressed bytes/sha256 mismatch")

    try:
        decoded_jsonl = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CohortAcquisitionError(f"{archive_path.name}: invalid UTF-8 in archive stream") from exc
    studies_by_id: dict[str, dict[str, Any]] = {}
    raw_lines = [ln for ln in decoded_jsonl.splitlines() if ln.strip()]
    if len(raw_lines) != meta["n_records_archived"]:
        raise CohortAcquisitionError(f"{archive_path.name}: record count does not match metadata")

    for idx, ln in enumerate(raw_lines):
        st = loads_strict_json(ln, f"{archive_path.name} line {idx + 1}")
        if not isinstance(st, dict):
            raise CohortAcquisitionError(f"{archive_path.name}: line {idx + 1} is not an object")
        if study_matches_holdout(st, exclusion, f"{archive_path.name} line {idx + 1}"):
            raise HX.HoldoutIndexError(
                f"{archive_path.name}: archived study at line {idx + 1} matches an in_audit holdout"
            )
        tid = HX.record_trial_id(st, f"{archive_path.name} line {idx + 1}")
        if not HG.is_canonical_nct_id(tid):
            raise CohortAcquisitionError(f"{archive_path.name}: line {idx + 1} lacks canonical nctId")
        assert isinstance(tid, str)
        if tid in studies_by_id:
            raise CohortAcquisitionError(f"{archive_path.name}: duplicate study at line {idx + 1}")
        studies_by_id[tid] = st

    if _sha256_bytes("\n".join(sorted(studies_by_id)).encode("utf-8")) != meta["archived_ids_sha256"]:
        raise CohortAcquisitionError(f"{archive_path.name}: archived NCT ID set does not match metadata")

    if expected_nct_ids is not None:
        wanted_sorted = sorted(set(expected_nct_ids))
        wanted_set = set(wanted_sorted)
        wanted_sha = _sha256_bytes("\n".join(wanted_sorted).encode("utf-8"))
        if wanted_sha == meta["input_requested_ids_sha256"]:
            # Exact input cohort that produced this archive: any requested IDs absent from
            # studies_by_id were dropped during fetch because CT.gov exposed a holdout in nctIdAliases.
            if not set(studies_by_id).issubset(wanted_set):
                raise CohortAcquisitionError(
                    f"{archive_path.name}: archived study set is not a subset of input cohort"
                )
            selected = [studies_by_id[k] for k in sorted(studies_by_id)]
        else:
            missing = wanted_set - set(studies_by_id)
            if missing:
                raise CohortAcquisitionError(
                    f"{archive_path.name}: missing {len(missing)} requested trial(s) from archive"
                )
            selected = [studies_by_id[k] for k in wanted_sorted]
    else:
        selected = [studies_by_id[k] for k in sorted(studies_by_id)]
    return selected, meta


def build_cohort_manifest(
    studies: Sequence[dict[str, Any]],
    *,
    holdout_index: HX.HoldoutIndex,
    extracted_at: str,
    pipeline_commit: str,
    cohort_slug: str | None = None,
    explicit_cohorts_by_nct: Mapping[str, Sequence[str]] | None = None,
    require_primary_outcomes: bool = True,
) -> dict[str, Any]:
    """Build an M1/M3/M4-compatible cohort manifest with holdout stubs copied from ``holdout_index``."""
    if not isinstance(pipeline_commit, str) or not GIT_COMMIT_RE.match(pipeline_commit):
        raise CohortAcquisitionError(
            "build_cohort_manifest requires a resolved 40-hex pipeline_commit from a clean checkout"
        )
    if cohort_slug is not None and not M3.COHORT_RE.fullmatch(cohort_slug):
        raise CohortAcquisitionError(
            f"--cohort-slug must match {M3.COHORT_RE.pattern}"
        )

    exclusion = HX.HoldoutExclusion(holdout_index)
    clean_studies: list[dict[str, Any]] = []
    for pos, st in enumerate(studies):
        if study_matches_holdout(st, exclusion, f"manifest study {pos}"):
            raise HX.HoldoutIndexError(f"manifest study at position {pos} matches an in_audit holdout")
        clean_studies.append(st)

    rows: list[dict[str, Any]] = []
    for st in sorted(clean_studies, key=lambda s: str(HX.record_trial_id(s, "manifest study"))):
        tid = HX.record_trial_id(st, "manifest study")
        if not HG.is_canonical_nct_id(tid):
            raise CohortAcquisitionError("manifest study lacks canonical nctId")
        assert isinstance(tid, str)

        if "hasResults" in st and st["hasResults"] is not None and type(st["hasResults"]) is not bool:
            raise CohortAcquisitionError("study field 'hasResults' must be a boolean")

        try:
            in_scope_docs, _ = M1.extract_in_scope_large_docs(
                st,
                expected_nct_id=tid,
                in_audit=False,
                audit_nct_ids=holdout_index.ids,
            )
        except M1.DocumentIndexerError as exc:
            raise CohortAcquisitionError(f"invalid largeDocs structure: {exc}") from None

        has_protocol = any(d["doc_type"] in {"protocol", "combined"} for d in in_scope_docs)
        has_sap = any(d["doc_type"] in {"sap", "combined"} for d in in_scope_docs)

        ps = st.get("protocolSection")
        outcomes_mod = ps.get("outcomesModule") if isinstance(ps, Mapping) else None
        prim_outcomes = outcomes_mod.get("primaryOutcomes") if isinstance(outcomes_mod, Mapping) else None
        if prim_outcomes is None:
            prim_count = 0
        elif isinstance(prim_outcomes, list):
            prim_count = len(prim_outcomes)
        else:
            raise CohortAcquisitionError("protocolSection.outcomesModule.primaryOutcomes must be a list")

        if require_primary_outcomes and prim_count < 1:
            raise CohortAcquisitionError(
                "study has 0 registered primary outcomes (required >= 1 by M4 planner/verifier)"
            )

        design_mod = ps.get("designModule") if isinstance(ps, Mapping) else None
        phases = design_mod.get("phases") if isinstance(design_mod, Mapping) else None
        spons_mod = ps.get("sponsorCollaboratorsModule") if isinstance(ps, Mapping) else None
        lead_spons = spons_mod.get("leadSponsor") if isinstance(spons_mod, Mapping) else None
        lead_class = lead_spons.get("class") if isinstance(lead_spons, Mapping) else None

        explicit_list: list[str] = []
        if explicit_cohorts_by_nct and tid in explicit_cohorts_by_nct:
            explicit_list.extend(explicit_cohorts_by_nct[tid])
        if cohort_slug is not None:
            explicit_list.append(cohort_slug)
        if not explicit_list and not (has_protocol or has_sap):
            explicit_list.append("sampled_cohort")

        cohorts = M3.derive_cohorts(
            explicit_list,
            sponsor_class=lead_class if isinstance(lead_class, str) else None,
            phase=phases,
            protocol=has_protocol,
            sap=has_sap,
        )
        rows.append(
            {
                "nct_id": tid,
                "in_audit": False,
                "protocol": has_protocol,
                "sap": has_sap,
                "primary_outcomes_count": prim_count,
                "cohorts": cohorts,
            }
        )

    # Append holdout stub rows strictly from holdout_index and nothing else (Playbook section 5 item 2).
    for hid in sorted(holdout_index.ids):
        rows.append({"nct_id": hid, "in_audit": True})

    # Top-level keys stay strictly inside M3's --cohort-manifest header allowlist.
    return {
        "schema_version": 1,
        "extracted_at": extracted_at,
        "pipeline_commit": pipeline_commit,
        "rows": rows,
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    target = ap.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--sample",
        type=Path,
        action=_SingleValueAction,
        help="Sample JSON/JSONL file carrying trial rows with 'nct_id'",
    )
    target.add_argument(
        "--nct-list",
        type=Path,
        action=_SingleValueAction,
        help="Plain-text file of NCT IDs (one per line, '#' comments allowed)",
    )
    ap.add_argument(
        "--holdout-index",
        type=Path,
        required=True,
        action=_SingleValueAction,
        help="Site outcomes index (data/outcomes/index.json); in_audit trials are dropped before any request",
    )
    ap.add_argument(
        "--archive",
        type=Path,
        action=_SingleValueAction,
        help="Reuse and verify an existing frozen .jsonl.gz cohort archive offline (no network)",
    )
    ap.add_argument(
        "--out-archive",
        type=Path,
        action=_SingleValueAction,
        help="Output path for frozen .jsonl.gz full-record archive (writes .meta.json beside it)",
    )
    ap.add_argument(
        "--out-manifest",
        type=Path,
        action=_SingleValueAction,
        help="Output path for M1/M3/M4-compatible cohort_manifest.json",
    )
    ap.add_argument(
        "--cohort-slug",
        action=_SingleValueAction,
        help="Explicit cohort slug added to every in-scope manifest row (e.g. census_5k_v1)",
    )
    ap.add_argument(
        "--min-delay-sec",
        type=float,
        action=_SingleValueAction,
        help=f"Minimum seconds between CT.gov requests (default {DEFAULT_DELAY_SEC}, >= {MIN_FLOOR_DELAY_SEC})",
    )
    ap.add_argument(
        "--batch-size",
        type=int,
        action=_SingleValueAction,
        help=f"Number of NCT IDs per filter.ids request (1..{MAX_BATCH_SIZE}, default {DEFAULT_BATCH_SIZE})",
    )
    ap.add_argument(
        "--allow-zero-primary-outcomes",
        action="store_true",
        help="Allow studies with 0 registered primaryOutcomes when building --out-manifest",
    )
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(list(argv) if argv is not None else None)

    if args.archive is None and args.out_archive is None:
        ap.error("Provide --out-archive (to fetch and freeze) or --archive (to reuse a frozen archive)")
    if args.archive is not None and args.out_archive is not None:
        ap.error("--archive and --out-archive are mutually exclusive")
    if args.archive is not None and args.out_manifest is None:
        # Verifying an archive offline without writing a manifest is still valid, so allow it cleanly.
        pass

    delay = DEFAULT_DELAY_SEC if args.min_delay_sec is None else args.min_delay_sec
    batch_size = DEFAULT_BATCH_SIZE if args.batch_size is None else args.batch_size
    if (
        isinstance(delay, bool)
        or not math.isfinite(delay)
        or delay < MIN_FLOOR_DELAY_SEC
    ):
        ap.error(f"--min-delay-sec must be a finite number >= {MIN_FLOOR_DELAY_SEC}")
    if isinstance(batch_size, bool) or not (1 <= batch_size <= MAX_BATCH_SIZE):
        ap.error(f"--batch-size must be in 1..{MAX_BATCH_SIZE}")
    if args.cohort_slug is not None and not M3.COHORT_RE.fullmatch(args.cohort_slug):
        ap.error(f"--cohort-slug must match {M3.COHORT_RE.pattern}")

    input_paths = [
        p
        for p in (args.holdout_index, args.sample, args.nct_list, args.archive)
        if p is not None
    ]
    if args.archive is not None:
        resolved_arch = args.archive.resolve()
        input_paths.extend(
            [
                args.archive.with_name(args.archive.name + ".meta.json"),
                resolved_arch.with_name(resolved_arch.name + ".meta.json"),
            ]
        )
    try:
        if args.out_archive is not None:
            _validate_output_path(args.out_archive, input_paths, "--out-archive")
            _validate_output_path(
                args.out_archive.with_name(args.out_archive.name + ".meta.json"),
                input_paths,
                "archive .meta.json",
            )
        if args.out_manifest is not None:
            extra_forbidden = [*input_paths]
            if args.out_archive is not None:
                extra_forbidden.extend(
                    [args.out_archive, args.out_archive.with_name(args.out_archive.name + ".meta.json")]
                )
            _validate_output_path(args.out_manifest, extra_forbidden, "--out-manifest")

        holdout_idx = HX.load_holdout_index(args.holdout_index)
        exclusion = HX.HoldoutExclusion(holdout_idx)
        target_ids, explicit_cohorts = load_target_nct_ids(
            sample_path=args.sample,
            nct_list_path=args.nct_list,
            exclusion=exclusion,
        )
        prod = producer_info()
        clean_commit: str | None = None
        if args.out_archive is not None or args.out_manifest is not None:
            clean_commit = require_clean_producer(prod)

        if args.archive is not None:
            studies, meta = load_frozen_archive(
                args.archive,
                exclusion=exclusion,
                expected_nct_ids=target_ids,
            )
            if args.out_manifest is not None:
                assert clean_commit is not None
                manifest = build_cohort_manifest(
                    studies,
                    holdout_index=holdout_idx,
                    extracted_at=str(meta["retrieved_finished_at"]),
                    pipeline_commit=clean_commit,
                    cohort_slug=args.cohort_slug,
                    explicit_cohorts_by_nct=explicit_cohorts,
                    require_primary_outcomes=not args.allow_zero_primary_outcomes,
                )
                manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
                _write_staged_outputs([(args.out_manifest, manifest_bytes)])
        else:
            assert args.out_archive is not None
            assert clean_commit is not None
            studies, acq_info = fetch_cohort_studies(
                target_ids,
                exclusion=exclusion,
                min_delay_sec=delay,
                batch_size=batch_size,
            )
            co_staged: list[tuple[Path, bytes]] = []
            if args.out_manifest is not None:
                manifest = build_cohort_manifest(
                    studies,
                    holdout_index=holdout_idx,
                    extracted_at=str(acq_info["retrieved_finished_at"]),
                    pipeline_commit=clean_commit,
                    cohort_slug=args.cohort_slug,
                    explicit_cohorts_by_nct=explicit_cohorts,
                    require_primary_outcomes=not args.allow_zero_primary_outcomes,
                )
                co_staged.append((args.out_manifest, (json.dumps(manifest, indent=2) + "\n").encode("utf-8")))
            meta = write_frozen_archive(
                studies,
                archive_path=args.out_archive,
                acq_info=acq_info,
                holdout_index=holdout_idx,
                producer=prod,
                forbidden_inputs=input_paths,
                extra_outputs=co_staged,
            )

        print(
            f"acquired_or_verified={len(studies)} holdouts={holdout_idx.n_holdouts} excluded "
            f"sha256_uncompressed={meta['sha256_uncompressed']}",
            flush=True,
        )
        return 0
    except (HX.HoldoutIndexError, CohortAcquisitionError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
