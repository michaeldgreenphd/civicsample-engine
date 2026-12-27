"""Cohort loader, manifest verifier, main-condition flag, and trials.json builder."""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import holdout_exclusion as HX

DATA_DIR = REPO_ROOT / "like_you" / "data"
RAW_STUDIES_PATH = DATA_DIR / "raw_studies.jsonl.gz"
RAW_MANIFEST_PATH = DATA_DIR / "raw_studies_manifest.json"
DEFAULT_HOLDOUT_PATH = Path("/tmp/plan_part0_check/outcomes_index.json")

_HF_SUBSTRINGS: tuple[str, ...] = (
    "heart failure",
    "cardiac failure",
    "ventricular failure",
)
_HF_WORD_RE = re.compile(r"\b(?:hfref|hfpef|hfmref|chf|ahf|adhf)\b", re.IGNORECASE)


def is_hf_term(text: str | None) -> bool:
    """Return True when text names heart failure by substring or standard acronym."""
    if not isinstance(text, str) or not text.strip():
        return False
    low = text.casefold()
    if any(term in low for term in _HF_SUBSTRINGS):
        return True
    return _HF_WORD_RE.search(text) is not None


def heart_failure_is_main_condition(study: dict[str, Any]) -> tuple[bool, str]:
    """Classify whether heart failure is a main condition per PLAN.md Section 2.

    Returns (is_main_bool, reason_code).
    """
    ps = study.get("protocolSection") or {}
    ident = ps.get("identificationModule") or {}
    cond_mod = ps.get("conditionsModule") or {}
    conditions = [
        c.strip()
        for c in (cond_mod.get("conditions") or [])
        if isinstance(c, str) and c.strip()
    ]
    brief_title = ident.get("briefTitle") if isinstance(ident.get("briefTitle"), str) else ""
    official_title = ident.get("officialTitle") if isinstance(ident.get("officialTitle"), str) else ""

    if conditions and all(is_hf_term(c) for c in conditions):
        return True, "all_conditions_name_hf"
    if is_hf_term(brief_title) or is_hf_term(official_title):
        return True, "title_names_hf"
    if conditions and is_hf_term(conditions[0]) and len(conditions) <= 3:
        return True, "first_condition_hf_of_at_most_3"
    return False, "hf_secondary_or_broad_list"


def load_saved_manifest(manifest_path: Path = RAW_MANIFEST_PATH) -> dict[str, Any]:
    """Load the Part 1 raw-studies manifest."""
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def verify_raw_archive(
    gz_path: Path = RAW_STUDIES_PATH,
    manifest_path: Path = RAW_MANIFEST_PATH,
    holdout_path: Path | None = None,
) -> dict[str, Any]:
    """Verify SHA-256 and byte size of raw_studies.jsonl.gz against its manifest."""
    manifest = load_saved_manifest(manifest_path)
    meta = manifest["files"]["raw_studies.jsonl.gz"]
    raw_bytes = gz_path.read_bytes()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    if actual_sha != meta["sha256"] or len(raw_bytes) != meta["bytes"]:
        raise RuntimeError(
            f"raw_studies.jsonl.gz checksum mismatch: expected {meta['sha256']}, got {actual_sha}"
        )
    if holdout_path is not None and holdout_path.is_file():
        h_index = HX.load_holdout_index(holdout_path)
        HX.require_matching_stamp(manifest, h_index)
        if HX.count_holdout_mentions(raw_bytes, h_index.ids) != 0:
            raise RuntimeError("Holdout mention detected in raw_studies.jsonl.gz")
    return manifest


def load_saved_studies(
    gz_path: Path = RAW_STUDIES_PATH,
    manifest_path: Path = RAW_MANIFEST_PATH,
    *,
    posted_results_only: bool = False,
    nct_ids: set[str] | None = None,
    verify_checksum: bool = True,
) -> list[dict[str, Any]]:
    """Load redacted CT.gov API v2 studies strictly from the saved Part 1 archive."""
    if verify_checksum:
        verify_raw_archive(gz_path, manifest_path)
    studies: list[dict[str, Any]] = []
    with gzip.open(gz_path, "rt", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            meta = rec.get("_like_you_meta") or {}
            nct = (((rec.get("protocolSection") or {}).get("identificationModule") or {}).get("nctId") or "").strip().upper()
            if posted_results_only and not meta.get("in_posted_results_cohort"):
                continue
            if nct_ids is not None and nct not in nct_ids:
                continue
            studies.append(rec)
    studies.sort(
        key=lambda s: (((s.get("protocolSection") or {}).get("identificationModule") or {}).get("nctId") or "")
    )
    return studies


def _extract_date_str(struct: Any) -> str | None:
    if isinstance(struct, dict) and isinstance(struct.get("date"), str) and struct["date"].strip():
        return struct["date"].strip()
    return None


def _extract_date_type(struct: Any) -> str | None:
    if isinstance(struct, dict) and isinstance(struct.get("type"), str) and struct["type"].strip():
        return struct["type"].strip()
    return None


def build_trial_row(study: dict[str, Any]) -> dict[str, Any]:
    """Build one normalized row for export/v1/trials.json from a full saved study."""
    ps = study.get("protocolSection") or {}
    ident = ps.get("identificationModule") or {}
    status_mod = ps.get("statusModule") or {}
    design_mod = ps.get("designModule") or {}
    cond_mod = ps.get("conditionsModule") or {}
    loc_mod = ps.get("contactsLocationsModule") or {}
    elig_mod = ps.get("eligibilityModule") or {}
    sponsor_mod = ps.get("sponsorCollaboratorsModule") or {}
    meta = study.get("_like_you_meta") or {}

    nct_id = str(ident.get("nctId") or "").strip().upper()
    locations = [loc for loc in (loc_mod.get("locations") or []) if isinstance(loc, dict)]
    countries = sorted(
        {
            loc["country"].strip()
            for loc in locations
            if isinstance(loc.get("country"), str) and loc["country"].strip()
        }
    )
    if not countries:
        site_scope = "no_sites_listed"
        us_only = False
    elif countries == ["United States"]:
        site_scope = "us_only"
        us_only = True
    elif "United States" in countries:
        site_scope = "multinational_including_us"
        us_only = False
    else:
        site_scope = "non_us_only"
        us_only = False

    enr_info = design_mod.get("enrollmentInfo") or {}
    enr_count = enr_info.get("count") if isinstance(enr_info.get("count"), int) else None
    enr_type = enr_info.get("type") if isinstance(enr_info.get("type"), str) else None

    is_main, main_reason = heart_failure_is_main_condition(study)
    conditions = [c.strip() for c in (cond_mod.get("conditions") or []) if isinstance(c, str) and c.strip()]
    lead_sponsor = sponsor_mod.get("leadSponsor") or {}
    phases = [p for p in (design_mod.get("phases") or []) if isinstance(p, str) and p.strip()]

    return {
        "nct_id": nct_id,
        "acronym": ident.get("acronym") if isinstance(ident.get("acronym"), str) else None,
        "name": ident.get("briefTitle") if isinstance(ident.get("briefTitle"), str) else None,
        "official_title": ident.get("officialTitle") if isinstance(ident.get("officialTitle"), str) else None,
        "status": status_mod.get("overallStatus") if isinstance(status_mod.get("overallStatus"), str) else None,
        "study_type": design_mod.get("studyType") if isinstance(design_mod.get("studyType"), str) else None,
        "phases": phases,
        "has_results": bool(study.get("hasResults")),
        "in_posted_results_cohort": bool(meta.get("in_posted_results_cohort")),
        "cohort_role": str(meta.get("cohort_role") or "unknown"),
        "start_date": _extract_date_str(status_mod.get("startDateStruct")),
        "start_date_type": _extract_date_type(status_mod.get("startDateStruct")),
        "primary_completion_date": _extract_date_str(status_mod.get("primaryCompletionDateStruct")),
        "primary_completion_date_type": _extract_date_type(status_mod.get("primaryCompletionDateStruct")),
        "completion_date": _extract_date_str(status_mod.get("completionDateStruct")),
        "completion_date_type": _extract_date_type(status_mod.get("completionDateStruct")),
        "results_first_post_date": _extract_date_str(status_mod.get("resultsFirstPostDateStruct")),
        "last_update_post_date": _extract_date_str(status_mod.get("lastUpdatePostDateStruct")),
        "conditions": conditions,
        "heart_failure_is_main_condition": "yes" if is_main else "no",
        "heart_failure_main_reason": main_reason,
        "lead_sponsor_name": lead_sponsor.get("name") if isinstance(lead_sponsor.get("name"), str) else None,
        "lead_sponsor_class": lead_sponsor.get("class") if isinstance(lead_sponsor.get("class"), str) else None,
        "countries": countries,
        "n_listed_sites": len(locations),
        "site_scope": site_scope,
        "us_only": us_only,
        "people_enrolled": enr_count,
        "enrollment_type": enr_type,
        "structured_sex": elig_mod.get("sex") if isinstance(elig_mod.get("sex"), str) else None,
        "structured_min_age": elig_mod.get("minimumAge") if isinstance(elig_mod.get("minimumAge"), str) else None,
        "structured_max_age": elig_mod.get("maximumAge") if isinstance(elig_mod.get("maximumAge"), str) else None,
        "structured_std_ages": [a for a in (elig_mod.get("stdAges") or []) if isinstance(a, str)],
        "structured_healthy_volunteers": elig_mod.get("healthyVolunteers") if isinstance(elig_mod.get("healthyVolunteers"), bool) else None,
        "registry_url": f"https://clinicaltrials.gov/study/{nct_id}",
        "raw_http_sha256": meta.get("raw_http_sha256"),
    }
