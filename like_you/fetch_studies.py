"""Part 1: Fetch, redact, verify, and deterministically archive full CT.gov API v2 records.

Reads the 830 heart failure NCT IDs from the pinned clinical-trial-populations
(e132699) demographic projection plus the 3 recruiting seed trials not among
those 830 (NCT06033950, NCT06008197, NCT06024746; FINEARTS-HF NCT04435626 is
already in the 830). Checks every ID against data/outcomes/index.json via
src.holdout_exclusion before fetching, strips personal contact fields and any
email addresses before writing to disk, and saves once deterministically to
like_you/data/raw_studies.jsonl.gz with manifest SHA-256 and counts.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import holdout_exclusion as HX

API_BASE = "https://clinicaltrials.gov/api/v2/studies"
USER_AGENT = "civicsample-engine-like-you/1.0 (public registry research)"
SOURCE_SITE_COMMIT = "e132699"
SOURCE_ENGINE_COMMIT = "dd512be"
RECRUITING_SEED_IDS: tuple[str, ...] = ("NCT06033950", "NCT06008197", "NCT06024746")
FINEARTS_ID = "NCT04435626"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

REDACTED_FIELD_PATHS: tuple[str, ...] = (
    "protocolSection.contactsLocationsModule.centralContacts",
    "protocolSection.contactsLocationsModule.overallOfficials",
    "protocolSection.contactsLocationsModule.locations[].contacts",
    "protocolSection.contactsLocationsModule.locations[].facility",
    "protocolSection.sponsorCollaboratorsModule.responsibleParty.investigatorFullName",
    "protocolSection.sponsorCollaboratorsModule.responsibleParty.investigatorTitle",
    "protocolSection.sponsorCollaboratorsModule.responsibleParty.investigatorAffiliation",
    "protocolSection.sponsorCollaboratorsModule.responsibleParty.oldNameTitle",
    "protocolSection.sponsorCollaboratorsModule.responsibleParty.oldOrganization",
    "protocolSection.referencesModule.references[].citation",
    "resultsSection.moreInfoModule.pointOfContact",
)

# Paths whose text is preserved verbatim against free-text name/citation regexes
# (email scrubbing still runs everywhere) so reader inputs, quotes/offsets,
# sponsor names, country filters, and PMIDs remain unchanged.
PROTECTED_EXACT_PATHS: frozenset[str] = frozenset({
    "protocolSection.identificationModule.nctId",
    "protocolSection.identificationModule.acronym",
    "protocolSection.identificationModule.briefTitle",
    "protocolSection.identificationModule.officialTitle",
    "protocolSection.identificationModule.organization.fullName",
    "protocolSection.identificationModule.organization.class",
    "protocolSection.sponsorCollaboratorsModule.leadSponsor.name",
    "protocolSection.sponsorCollaboratorsModule.leadSponsor.class",
    "protocolSection.sponsorCollaboratorsModule.collaborators[].name",
    "protocolSection.sponsorCollaboratorsModule.collaborators[].class",
    "protocolSection.conditionsModule.conditions[]",
    "protocolSection.contactsLocationsModule.locations[].country",
    "protocolSection.referencesModule.references[].pmid",
    "protocolSection.referencesModule.references[].type",
    "resultsSection.participantFlowModule.preAssignmentDetails",
    "resultsSection.participantFlowModule.recruitmentDetails",
})
PROTECTED_PREFIX_PATHS: tuple[str, ...] = (
    "_like_you_meta",
    "protocolSection.eligibilityModule",
)

MONTHS_AND_JOURNALS = (
    "January|February|March|April|May|June|July|August|September|October|November|December"
    "|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
    "|Heart|Circulation|Lancet|Chest|Stroke|Blood|Nature|Science"
)
NON_PERSON_NOUNS = (
    r"(?!(?:University|Hospital|Clinic|Center|Centre|Institute|Institut|College|School"
    r"|Department|Division|Office|Foundation|Medical|Cardiac|Heart|Cardiology"
    r"|Physician|Investigator|Principal|Study|Clinical|Patient|Subject)\b)"
)
SURNAME_WORD = (
    rf"{NON_PERSON_NOUNS}(?:(?:Mc|Mac)[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+"
    rf"|[A-ZÀ-ÖØ-Þ](?:[a-zà-öø-ÿ]+)?(?:[\-\x27’][A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+)+"
    rf"|[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+)"
)
NAME_WORD = rf"(?:{SURNAME_WORD}|[A-Z]\.)"
NAME_SEQ = rf"{NAME_WORD}(?:\s+(?:de|van|von|del|la|le|{NAME_WORD})){{0,3}}"
DEG_TOKEN = (
    r"(?:M\.?D\.?|Ph\.?D\.?|D\.?O\.?|R\.?N\.?|Pharm\.?D\.?|MBBS|MBChB"
    r"|FACC|FAHA|FESC|FRCP|FAAN|FACS|MPH|MSN|BSN|DPhil|Sc\.?D\.?)"
)
TWO_WORD_NAME = rf"{SURNAME_WORD}(?:\s+{NAME_WORD}){{1,3}}"
ONE_CITE_AUTHOR = rf"(?:(?:[A-Z]\.\s*){{1,3}})?{SURNAME_WORD}(?:\s+[A-Z]{{1,3}}\b)?"

# General structural regexes for personal names and inline citations in non-protected prose.
DRS_MULTI_RE = re.compile(
    rf"\b(?:Drs\.?|Doctors|Professors)\s+{NAME_SEQ}"
    rf"(?:\s*\([^()\n]{{1,80}}\))?"
    rf"(?:\s*(?:,|and|&)\s*(?:Drs?\.?\s+)?{NAME_SEQ}(?:\s*\([^()\n]{{1,80}}\))?)+"
)
HONORIFIC_RE = re.compile(
    rf"\b(?:Drs?\.?|Prof\.?|Professor)\s+{NAME_SEQ}"
    rf"(?:\s*,\s*{DEG_TOKEN})*"
    rf"(?:\s*,?\s*et\s+al\.?)?"
)
NAME_DEGREE_RE = re.compile(
    rf"\b{TWO_WORD_NAME}\s*,\s*{DEG_TOKEN}(?:\s*,\s*{DEG_TOKEN})*\.?"
)
ROLE_PAREN_EMAIL_RE = re.compile(
    rf"(\b(?:chief|principal|lead|study|co-)?\s*investigators?\s*\()\s*{TWO_WORD_NAME}\s*(,\s*\[email-redacted\]\))",
    re.IGNORECASE,
)
ET_AL_RE = re.compile(
    rf"{ONE_CITE_AUTHOR}(?:\s*,\s*{ONE_CITE_AUTHOR})*\s*,?\s+et\s+al\.?"
    rf"(?:\s*\\?\[{SURNAME_WORD},\s*(?:19|20)\d{{2}}[a-z]?\\?\])?"
)
BOOK_EDS_RE = re.compile(
    rf"(\bIn:\s*){ONE_CITE_AUTHOR}(?:\s*,\s*{ONE_CITE_AUTHOR})*(\s*,\s*eds?\.)"
)
BRACKET_AUTHOR_YEAR_GROUP_A_RE = re.compile(
    rf"(\(|\\?\[|;\s*)(?!(?:{MONTHS_AND_JOURNALS})\b)({SURNAME_WORD})"
    rf"((?:,\s*|\s+)(?:19|20)\d{{2}}[a-z]?(?=\s*(?:[;,\)\]]|\\\])))"
)
BRACKET_AUTHOR_YEAR_GROUP_B_RE = re.compile(
    rf"(,\s*)(?!(?:{MONTHS_AND_JOURNALS})\b)({SURNAME_WORD})"
    rf"(,\s*(?:19|20)\d{{2}}[a-z]?(?=\s*(?:[;,\)\]]|\\\])))"
)


def _is_protected_path(path: str) -> bool:
    """Return True when a JSON path must stay untouched by free-text name/citation redaction."""
    if path in PROTECTED_EXACT_PATHS:
        return True
    return any(path == p or path.startswith(p + ".") or path.startswith(p + "[") for p in PROTECTED_PREFIX_PATHS)


def _baseline_has_empty_measurements(study: dict[str, Any]) -> bool:
    """Detect CT.gov paginated endpoint stripping of baseline category measurements."""
    if not study.get("hasResults"):
        return False
    bm = (study.get("resultsSection") or {}).get("baselineCharacteristicsModule")
    if not isinstance(bm, dict):
        return False
    measures = bm.get("measures")
    if not isinstance(measures, list):
        return False
    for measure in measures:
        if not isinstance(measure, dict):
            continue
        classes = measure.get("classes")
        if not isinstance(classes, list):
            continue
        for cls in classes:
            if not isinstance(cls, dict):
                continue
            cats = cls.get("categories")
            if not isinstance(cats, list):
                continue
            for cat in cats:
                if isinstance(cat, dict) and not cat.get("measurements"):
                    # Only flag if the category exists with no measurements array/entries.
                    return True
    return False


def _scrub_emails(value: Any, path: str, scrubbed_paths: list[str]) -> Any:
    """Recursively replace email address substrings with a redaction marker."""
    if isinstance(value, str):
        if EMAIL_RE.search(value):
            scrubbed_paths.append(path)
            return EMAIL_RE.sub("[email-redacted]", value)
        return value
    if isinstance(value, list):
        return [_scrub_emails(item, f"{path}[]", scrubbed_paths) for item in value]
    if isinstance(value, dict):
        return {k: _scrub_emails(v, f"{path}.{k}" if path else k, scrubbed_paths) for k, v in value.items()}
    return value


def _scrub_free_text_names_in_str(text: str) -> str:
    """Replace personal names and inline author citations in one prose string."""
    for rx, repl in (
        (DRS_MULTI_RE, "[name-redacted]"),
        (HONORIFIC_RE, "[name-redacted]"),
        (NAME_DEGREE_RE, "[name-redacted]"),
        (ROLE_PAREN_EMAIL_RE, r"\1[name-redacted]\2"),
        (ET_AL_RE, "[citation-redacted]"),
        (BOOK_EDS_RE, r"\1[citation-redacted]\2"),
        (BRACKET_AUTHOR_YEAR_GROUP_A_RE, r"\1[citation-redacted]\3"),
        (BRACKET_AUTHOR_YEAR_GROUP_B_RE, r"\1[citation-redacted]\3"),
    ):
        text = rx.sub(repl, text)
    return text


def _scrub_free_text_names(value: Any, path: str, scrubbed_paths: list[str]) -> Any:
    """Recursively redact personal names and citations outside protected paths."""
    if isinstance(value, str):
        if _is_protected_path(path):
            return value
        cleaned = _scrub_free_text_names_in_str(value)
        if cleaned != value:
            scrubbed_paths.append(path)
        return cleaned
    if isinstance(value, list):
        return [_scrub_free_text_names(item, f"{path}[]", scrubbed_paths) for item in value]
    if isinstance(value, dict):
        return {
            k: _scrub_free_text_names(v, f"{path}.{k}" if path else k, scrubbed_paths)
            for k, v in value.items()
        }
    return value


def redact_study(study: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Strip personal/citation fields, scrub emails, and redact free-text names in one record.

    Preserves existing `_like_you_meta` when cleaning an already-archived record so the
    original pre-redaction `raw_http_sha256` is not overwritten.
    Returns (redacted_study_copy, list_of_scrubbed_paths).
    """
    existing_meta = (
        json.loads(json.dumps(study["_like_you_meta"], ensure_ascii=False))
        if isinstance(study.get("_like_you_meta"), dict)
        else None
    )
    raw_bytes = json.dumps(study, sort_keys=True, ensure_ascii=False).encode("utf-8")
    raw_sha = hashlib.sha256(raw_bytes).hexdigest()

    rec: dict[str, Any] = json.loads(raw_bytes.decode("utf-8"))
    ps = rec.get("protocolSection")
    if isinstance(ps, dict):
        clm = ps.get("contactsLocationsModule")
        if isinstance(clm, dict):
            clm.pop("centralContacts", None)
            clm.pop("overallOfficials", None)
            locs = clm.get("locations")
            if isinstance(locs, list):
                for loc in locs:
                    if isinstance(loc, dict):
                        loc.pop("contacts", None)
                        loc.pop("facility", None)
        scm = ps.get("sponsorCollaboratorsModule")
        if isinstance(scm, dict):
            rp = scm.get("responsibleParty")
            if isinstance(rp, dict):
                for k in list(rp.keys()):
                    if k != "type":
                        rp.pop(k, None)
        rm = ps.get("referencesModule")
        if isinstance(rm, dict):
            refs = rm.get("references")
            if isinstance(refs, list):
                for ref in refs:
                    if isinstance(ref, dict):
                        ref.pop("citation", None)
    rs = rec.get("resultsSection")
    if isinstance(rs, dict):
        mim = rs.get("moreInfoModule")
        if isinstance(mim, dict):
            mim.pop("pointOfContact", None)

    scrubbed_paths: list[str] = []
    rec = _scrub_emails(rec, "", scrubbed_paths)
    # Run free-text name redaction after email scrubbing so ROLE_PAREN_EMAIL_RE matches [email-redacted].
    text_scrubbed_paths: list[str] = []
    rec = _scrub_free_text_names(rec, "", text_scrubbed_paths)
    scrubbed_paths.extend(text_scrubbed_paths)
    rec["_like_you_meta"] = existing_meta if existing_meta is not None else {"raw_http_sha256": raw_sha}
    return rec, scrubbed_paths


def load_hf_ids_from_site_parts(parts_dir: Path) -> tuple[list[str], int, set[str]]:
    """Return sorted heart failure NCT IDs, total trial count, and extracted_at stamps."""
    total = 0
    hf_ids: set[str] = set()
    stamps: set[str] = set()
    for i in range(1, 9):
        part_path = parts_dir / f"demographics.part{i}.json.gz"
        with gzip.open(part_path, "rt", encoding="utf-8") as fh:
            payload = json.load(fh)
        if payload.get("extracted_at"):
            stamps.add(str(payload["extracted_at"]))
        data = payload["data"]
        total += len(data)
        for row in data:
            conds = row.get("conditions") or []
            if any(isinstance(c, str) and "heart failure" in c.lower() for c in conds):
                nct = row.get("nct_id")
                if isinstance(nct, str) and nct:
                    hf_ids.add(nct.strip().upper())
    return sorted(hf_ids), total, stamps


def fetch_batch(session: requests.Session, batch_ids: list[str]) -> list[dict[str, Any]]:
    """Fetch one batch of study IDs via CT.gov API v2 filter.ids; stop on 429/403."""
    params = {
        "filter.ids": ",".join(batch_ids),
        "pageSize": "50",
    }
    resp = session.get(API_BASE, params=params, timeout=45)
    if resp.status_code in (403, 429):
        raise RuntimeError(f"CT.gov API refused request with HTTP {resp.status_code}; stopping immediately.")
    resp.raise_for_status()
    payload = resp.json()
    studies = payload.get("studies")
    if not isinstance(studies, list):
        raise RuntimeError(f"Unexpected CT.gov response payload for batch starting {batch_ids[0]}")
    return studies


def fetch_single(session: requests.Session, nct_id: str) -> dict[str, Any]:
    """Fetch one full study record by NCT ID; stop immediately on 429/403."""
    resp = session.get(f"{API_BASE}/{nct_id}", timeout=45)
    if resp.status_code in (403, 429):
        raise RuntimeError(f"CT.gov API refused single fetch {nct_id} with HTTP {resp.status_code}; stopping.")
    resp.raise_for_status()
    study = resp.json()
    if not isinstance(study, dict):
        raise RuntimeError(f"Unexpected single-study response for {nct_id}")
    return study


def clean_saved_archive(
    gz_path: Path,
    manifest_path: Path,
    holdout_path: Path | None = None,
) -> dict[str, Any]:
    """Re-redact an existing raw_studies.jsonl.gz archive offline and update its manifest."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    with gzip.open(gz_path, "rt", encoding="utf-8") as fh:
        studies = [json.loads(line) for line in fh if line.strip()]

    studies_by_id: dict[str, dict[str, Any]] = {}
    for st in studies:
        nct = (
            ((st.get("protocolSection") or {}).get("identificationModule") or {}).get("nctId")
            or ""
        ).strip().upper()
        if not nct:
            raise RuntimeError("Saved study missing nctId")
        studies_by_id[nct] = st

    redacted_lines: list[bytes] = []
    n_text_redaction_events = 0
    for nct in sorted(studies_by_id):
        redacted, scrub_paths = redact_study(studies_by_id[nct])
        n_text_redaction_events += len(scrub_paths)
        redacted_lines.append(
            (json.dumps(redacted, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
        )

    with gz_path.open("wb") as raw_fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0) as gz_fh:
            for line in redacted_lines:
                gz_fh.write(line)

    gz_bytes = gz_path.read_bytes()
    gz_sha256 = hashlib.sha256(gz_bytes).hexdigest()

    if holdout_path is not None and holdout_path.is_file():
        h_index = HX.load_holdout_index(holdout_path)
        HX.require_matching_stamp(manifest, h_index)
        if HX.count_holdout_mentions(gz_bytes, h_index.ids) != 0:
            raise RuntimeError("Holdout mention detected in raw_studies.jsonl.gz!")
    decompressed_text = gzip.decompress(gz_bytes).decode("utf-8")
    leftover_emails = EMAIL_RE.findall(decompressed_text)
    if leftover_emails:
        raise RuntimeError(
            f"Leftover email token(s) detected after redaction: count={len(leftover_emails)}"
        )

    manifest["redacted_fields"] = list(REDACTED_FIELD_PATHS)
    manifest["n_text_redaction_events"] = n_text_redaction_events
    manifest["n_total_saved"] = len(redacted_lines)
    manifest["files"]["raw_studies.jsonl.gz"] = {
        "sha256": gz_sha256,
        "bytes": len(gz_bytes),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"Cleaned {len(redacted_lines)} records in {gz_path} "
        f"({len(gz_bytes) / (1024 * 1024):.2f} MiB, sha256={gz_sha256[:12]}...)"
    )
    print(f"Text redaction events: {n_text_redaction_events}")
    return manifest


def main() -> None:
    """Fetch and persist (or offline-clean) the 830 HF trials plus 3 recruiting seed trials."""
    parser = argparse.ArgumentParser(description="Fetch or clean like_you raw CT.gov study archive.")
    parser.add_argument(
        "--clean-existing",
        action="store_true",
        help="Re-redact the existing like_you/data/raw_studies.jsonl.gz archive offline.",
    )
    args = parser.parse_args()

    parts_dir = Path("/tmp/plan_part0_check")
    holdout_path = parts_dir / "outcomes_index.json"
    out_dir = REPO_ROOT / "like_you" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_gz = out_dir / "raw_studies.jsonl.gz"
    manifest_path = out_dir / "raw_studies_manifest.json"

    if args.clean_existing:
        clean_saved_archive(
            out_gz,
            manifest_path,
            holdout_path=holdout_path if holdout_path.is_file() else None,
        )
        return

    hf_ids, total_site_trials, extracted_ats = load_hf_ids_from_site_parts(parts_dir)
    if total_site_trials != 81495 or len(hf_ids) != 830:
        raise RuntimeError(f"Unexpected site counts: total={total_site_trials}, hf={len(hf_ids)}")
    if FINEARTS_ID not in hf_ids:
        raise RuntimeError(f"Expected {FINEARTS_ID} inside the 830 HF trials")
    for seed_id in RECRUITING_SEED_IDS:
        if seed_id in hf_ids:
            raise RuntimeError(f"Unexpected: recruiting seed {seed_id} is already in posted-results cohort")

    all_ids = sorted(set(hf_ids) | set(RECRUITING_SEED_IDS))

    # Enforce strict holdout exclusion before any network request.
    h_index = HX.load_holdout_index(holdout_path)
    exclusion = HX.HoldoutExclusion(h_index)
    allowed_ids = exclusion.exclude_ids(all_ids)
    if len(allowed_ids) != len(all_ids):
        raise RuntimeError(
            f"Holdout exclusion removed {exclusion.n_excluded} trial(s) unexpectedly; re-plan required."
        )

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    studies_by_id: dict[str, dict[str, Any]] = {}
    batch_size = 20
    n_batches = (len(allowed_ids) + batch_size - 1) // batch_size
    print(f"Fetching {len(allowed_ids)} studies in {n_batches} batches (batch_size={batch_size})...")
    for idx in range(0, len(allowed_ids), batch_size):
        batch = allowed_ids[idx : idx + batch_size]
        batch_num = idx // batch_size + 1
        returned = fetch_batch(session, batch)
        returned_ids: set[str] = set()
        for st in returned:
            nct = (((st.get("protocolSection") or {}).get("identificationModule") or {}).get("nctId") or "").strip().upper()
            if nct:
                studies_by_id[nct] = st
                returned_ids.add(nct)
        missing = sorted(set(batch) - returned_ids)
        if missing:
            raise RuntimeError(f"Batch {batch_num} missing requested study IDs: {missing}")
        if batch_num % 10 == 0 or batch_num == n_batches:
            print(f"  batch {batch_num}/{n_batches}: fetched {len(studies_by_id)}/{len(allowed_ids)}")
        if batch_num < n_batches:
            time.sleep(1.0)

    # Check for paginated measurement stripping and re-fetch individually if needed.
    refetched_ids: list[str] = []
    for nct in sorted(studies_by_id):
        if _baseline_has_empty_measurements(studies_by_id[nct]):
            print(f"  refetching individual record for empty baseline measurements: {nct}")
            studies_by_id[nct] = fetch_single(session, nct)
            refetched_ids.append(nct)
            time.sleep(0.5)

    # Redact personal contact fields and scrub any email patterns before saving.
    hf_id_set = set(hf_ids)
    email_scrub_events: list[dict[str, str]] = []
    redacted_lines: list[bytes] = []
    for nct in sorted(studies_by_id):
        redacted, scrub_paths = redact_study(studies_by_id[nct])
        redacted["_like_you_meta"]["in_posted_results_cohort"] = nct in hf_id_set
        redacted["_like_you_meta"]["cohort_role"] = (
            "posted_results_hf" if nct in hf_id_set else "recruiting_seed_only"
        )
        redacted["_like_you_meta"]["refetched_single"] = nct in refetched_ids
        for sp in scrub_paths:
            email_scrub_events.append({"nct_id": nct, "path": sp})
        redacted_lines.append((json.dumps(redacted, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))

    # Write deterministically with mtime=0.
    with out_gz.open("wb") as raw_fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0) as gz_fh:
            for line in redacted_lines:
                gz_fh.write(line)

    gz_bytes = out_gz.read_bytes()
    gz_sha256 = hashlib.sha256(gz_bytes).hexdigest()

    # Defense in depth: confirm zero holdout mentions and zero email tokens inside output.
    if HX.count_holdout_mentions(gz_bytes, h_index.ids) != 0:
        raise RuntimeError("Holdout mention detected in raw_studies.jsonl.gz!")
    decompressed_text = gzip.decompress(gz_bytes).decode("utf-8")
    leftover_emails = EMAIL_RE.findall(decompressed_text)
    if leftover_emails:
        raise RuntimeError(f"Leftover email token(s) detected after redaction: count={len(leftover_emails)}")

    fetched_at_utc = datetime.now(timezone.utc).isoformat()
    manifest = {
        "schema_version": "like_you_raw_manifest/1.0",
        "fetch_date": fetched_at_utc[:10],
        "fetched_at_utc": fetched_at_utc,
        "api_endpoint": API_BASE,
        "source_site_commit": SOURCE_SITE_COMMIT,
        "source_site_extracted_at": sorted(extracted_ats),
        "source_engine_commit": SOURCE_ENGINE_COMMIT,
        "n_site_total_trials": total_site_trials,
        "n_posted_results_hf_trials": len(hf_ids),
        "n_recruiting_seed_trials": len(RECRUITING_SEED_IDS),
        "recruiting_seed_ids": list(RECRUITING_SEED_IDS),
        "finearts_id": FINEARTS_ID,
        "n_total_saved": len(redacted_lines),
        "n_refetched_single": len(refetched_ids),
        "holdout_exclusion": exclusion.stamp(),
        "redacted_fields": list(REDACTED_FIELD_PATHS),
        "n_email_scrub_events": len(email_scrub_events),
        "email_scrub_events": email_scrub_events,
        "files": {
            "raw_studies.jsonl.gz": {
                "sha256": gz_sha256,
                "bytes": len(gz_bytes),
            }
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Saved {len(redacted_lines)} records to {out_gz} ({len(gz_bytes) / (1024 * 1024):.2f} MiB, sha256={gz_sha256[:12]}...)")
    print(f"Refetched single records: {len(refetched_ids)}; email scrub events: {len(email_scrub_events)}")


if __name__ == "__main__":
    main()
