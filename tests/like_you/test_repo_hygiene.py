"""Hygiene checks for like_you/ and tests/like_you/ (privacy, prose, forbidden terms, em-dashes)."""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCAN_ROOTS = (REPO_ROOT / "like_you", REPO_ROOT / "tests" / "like_you")
CHECK_EXTS = {".md", ".py", ".html"}

FORBIDDEN_WORDS_RE = re.compile(
    r"\b(?:unsafe|biased\s+trial|ineffective|proves|first\s+ever|hackathon|unpublished\s+paper)\b",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PERSONAL_NAME_RE = re.compile(r"\bmichael\s+(?:d\.?\s+)?green\b|\bmichaeldgreenphd\b", re.IGNORECASE)


def test_no_em_dashes_emails_names_or_forbidden_words() -> None:
    bad: list[str] = []
    this_file = Path(__file__).resolve()
    for root in SCAN_ROOTS:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix not in CHECK_EXTS:
                continue
            if path.resolve() == this_file:
                continue
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(REPO_ROOT)
            # In picture.html, embedded JSON holds verbatim CT.gov quotes; check non-JSON HTML/CSS/JS only.
            check_text = (
                re.sub(r"const DATA = \{.*?\};\n", "const DATA = {};\n", text, flags=re.DOTALL)
                if path.name == "picture.html"
                else text
            )
            if "\u2014" in check_text:
                bad.append(f"{rel}: contains literal em-dash")
            for m in EMAIL_RE.finditer(check_text):
                bad.append(f"{rel}: contains email {m.group(0)}")
            for m in PERSONAL_NAME_RE.finditer(check_text):
                bad.append(f"{rel}: contains personal name/handle {m.group(0)}")
            # Allow quoted rule-text mention of "first ever" only in tests if none; keep strict here.
            for m in FORBIDDEN_WORDS_RE.finditer(check_text):
                bad.append(f"{rel}: contains forbidden term {m.group(0)!r}")
    assert not bad, "Hygiene failures:\n" + "\n".join(bad)


def test_raw_studies_archive_has_no_name_fields_citation_authors_or_free_text_doctors() -> None:
    import gzip
    import json
    from typing import Any

    from like_you.cohort import RAW_MANIFEST_PATH, RAW_STUDIES_PATH, verify_raw_archive
    from like_you.fetch_studies import (
        BOOK_EDS_RE,
        DRS_MULTI_RE,
        EMAIL_RE as FETCH_EMAIL_RE,
        ET_AL_RE,
        HONORIFIC_RE,
        NAME_DEGREE_RE,
        ROLE_PAREN_EMAIL_RE,
        _is_protected_path,
    )

    verify_raw_archive()
    manifest = json.loads(RAW_MANIFEST_PATH.read_text(encoding="utf-8"))
    run_meta = json.loads((REPO_ROOT / "like_you" / "export" / "v1" / "run.json").read_text(encoding="utf-8"))
    assert run_meta["raw_archive_sha256"] == manifest["files"]["raw_studies.jsonl.gz"]["sha256"]

    with gzip.open(RAW_STUDIES_PATH, "rt", encoding="utf-8") as fh:
        records = [json.loads(line) for line in fh if line.strip()]

    assert len(records) == 833
    n_pmids = 0
    n_ref_types = 0
    n_countries = 0
    n_lead_sponsors = 0
    violations: list[str] = []

    free_text_checks = (
        ("email", FETCH_EMAIL_RE),
        ("drs_multi", DRS_MULTI_RE),
        ("honorific", HONORIFIC_RE),
        ("name_degree", NAME_DEGREE_RE),
        ("role_paren_email", ROLE_PAREN_EMAIL_RE),
        ("et_al", ET_AL_RE),
        ("book_eds", BOOK_EDS_RE),
    )

    def _scan(obj: Any, nct: str, path: str = "") -> None:
        if isinstance(obj, str):
            if _is_protected_path(path):
                if FETCH_EMAIL_RE.search(obj):
                    violations.append(f"{nct}: email in protected path {path}")
                return
            for label, rx in free_text_checks:
                if rx.search(obj):
                    violations.append(f"{nct}: {label} in {path}")
        elif isinstance(obj, list):
            for item in obj:
                _scan(item, nct, f"{path}[]")
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _scan(v, nct, f"{path}.{k}" if path else k)

    for rec in records:
        ps = rec.get("protocolSection") or {}
        nct = str((ps.get("identificationModule") or {}).get("nctId") or "")
        clm = ps.get("contactsLocationsModule") or {}
        if "centralContacts" in clm:
            violations.append(f"{nct}: centralContacts present")
        if "overallOfficials" in clm:
            violations.append(f"{nct}: overallOfficials present")
        for loc in clm.get("locations") or []:
            if "contacts" in loc:
                violations.append(f"{nct}: locations[].contacts present")
            if "facility" in loc:
                violations.append(f"{nct}: locations[].facility present")
            if isinstance(loc.get("country"), str) and loc["country"].strip():
                n_countries += 1

        scm = ps.get("sponsorCollaboratorsModule") or {}
        lead_name = (scm.get("leadSponsor") or {}).get("name")
        if isinstance(lead_name, str) and lead_name.strip():
            n_lead_sponsors += 1
        rp = scm.get("responsibleParty")
        if isinstance(rp, dict) and set(rp.keys()) - {"type"}:
            violations.append(f"{nct}: unexpected responsibleParty keys {sorted(rp.keys())}")

        rm = ps.get("referencesModule") or {}
        for ref in rm.get("references") or []:
            if "citation" in ref:
                violations.append(f"{nct}: references[].citation present")
            if str(ref.get("pmid") or "").isdigit():
                n_pmids += 1
            if isinstance(ref.get("type"), str) and ref["type"].strip():
                n_ref_types += 1

        mim = (rec.get("resultsSection") or {}).get("moreInfoModule") or {}
        if "pointOfContact" in mim:
            violations.append(f"{nct}: pointOfContact present")

        _scan(rec, nct)

    assert n_lead_sponsors == 833
    assert n_pmids >= 2600
    assert n_ref_types >= 2600
    assert n_countries >= 28000
    assert not violations, "raw_studies.jsonl.gz redaction failures:\n" + "\n".join(violations[:20])


def test_redact_study_removes_legacy_responsible_party_citations_and_free_text_doctors() -> None:
    import json

    from like_you.fetch_studies import redact_study

    fictional_email = "pi" + "@" + "example.org"
    sample = {
        "protocolSection": {
            "identificationModule": {
                "nctId": "NCT99999999",
                "briefTitle": "Heart Failure Example Study",
            },
            "contactsLocationsModule": {
                "centralContacts": [{"name": "Jane Example"}],
                "overallOfficials": [{"name": "Alex Sample"}],
                "locations": [
                    {
                        "facility": "Dr. Jane Example Cardiology Office",
                        "country": "United States",
                        "contacts": [{"name": "Pat Example"}],
                    }
                ],
            },
            "sponsorCollaboratorsModule": {
                "leadSponsor": {"name": "Acme Therapeutics", "class": "INDUSTRY"},
                "responsibleParty": {
                    "type": "SPONSOR",
                    "investigatorFullName": "Jane Example",
                    "investigatorTitle": "PI",
                    "investigatorAffiliation": "Example Clinic",
                    "oldNameTitle": "Old Placeholder, PI",
                    "oldOrganization": "Old Example Institute",
                },
            },
            "referencesModule": {
                "references": [
                    {
                        "pmid": "12345678",
                        "type": "RESULT",
                        "citation": "Example J, Sample A, et al. J Cardiol. 2020;10:1-8.",
                    }
                ]
            },
            "descriptionModule": {
                "briefSummary": "Led by Dr. Jane Example with input from Drs. Jane Example (Co-I) and Alex Sample (Co-I).",
                "detailedDescription": "Validated by Casey Placeholder, PhD, RN. Prior study (Example J, Sample A, et al. 2020).",
            },
            "ipdSharingStatementModule": {
                "description": f"Requests go to the chief investigator (Pat Example, {fictional_email}).",
            },
            "eligibilityModule": {
                "eligibilityCriteria": "Inclusion Criteria:\n* eGFR >= 30 mL/min/1.73m2 per Example et al. 2020\n",
            },
        },
        "resultsSection": {
            "moreInfoModule": {
                "pointOfContact": {"title": "Dr. Jane Example"},
            }
        },
        "_like_you_meta": {
            "raw_http_sha256": "abc123",
            "in_posted_results_cohort": True,
            "cohort_role": "posted_results_hf",
            "refetched_single": False,
        },
    }

    redacted, _ = redact_study(sample)
    ps = redacted["protocolSection"]
    clm = ps["contactsLocationsModule"]
    assert "centralContacts" not in clm
    assert "overallOfficials" not in clm
    assert "contacts" not in clm["locations"][0]
    assert "facility" not in clm["locations"][0]
    assert clm["locations"][0]["country"] == "United States"

    scm = ps["sponsorCollaboratorsModule"]
    assert scm["leadSponsor"]["name"] == "Acme Therapeutics"
    assert scm["responsibleParty"] == {"type": "SPONSOR"}

    ref = ps["referencesModule"]["references"][0]
    assert "citation" not in ref
    assert ref["pmid"] == "12345678"
    assert ref["type"] == "RESULT"

    assert "pointOfContact" not in redacted["resultsSection"]["moreInfoModule"]
    assert ps["eligibilityModule"]["eligibilityCriteria"] == sample["protocolSection"]["eligibilityModule"]["eligibilityCriteria"]
    assert redacted["_like_you_meta"]["raw_http_sha256"] == "abc123"

    serialized = json.dumps(redacted)
    for forbidden_name in (
        "Jane Example",
        "Alex Sample",
        "Casey Placeholder",
        "Pat Example",
        "Old Placeholder",
        "Example J",
    ):
        assert forbidden_name not in serialized, f"Found unredacted placeholder {forbidden_name!r}"
    assert fictional_email not in serialized

    redacted_again, _ = redact_study(redacted)
    assert redacted_again == redacted
