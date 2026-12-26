"""Part 4: Participant flow and turned-away (screening failure) extractor.

Reuses feasibility.metrics.extract_period1_retention (read-only) and merges
curated AI readings of preAssignmentDetails and recruitmentDetails notes from
like_you/data/turned_away_readings.json (labeled "read by AI, not checked by a
person").

Distinguishes:
  - Pre-assignment screening failures (before randomization / assignment)
  - Post-randomization / Period 1 withdrawals (after starting the study)
  - Registry silence (does not prove site logs or published papers lack data)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from feasibility.metrics import extract_period1_retention

REASON_CATEGORIES: tuple[str, ...] = (
    "a_test_result",
    "another_illness",
    "a_medicine",
    "chose_not_to_join",
    "couldnt_get_there_or_cost",
    "other",
    "not_stated",
)

READINGS_PATH = REPO_ROOT / "like_you" / "data" / "turned_away_readings.json"
AI_LABEL = "read by AI, not checked by a person"
REGISTRY_CAVEAT = (
    "Public registry silence does not mean nobody recorded who was turned away. "
    "Site screening logs or published papers may contain more detail than ClinicalTrials.gov."
)


def load_ai_readings(path: Path = READINGS_PATH) -> dict[str, dict[str, Any]]:
    """Load curated AI readings keyed by NCT ID, if present."""
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("readings") or {}
    if isinstance(rows, dict):
        return {str(k).strip().upper(): v for k, v in rows.items() if isinstance(v, dict)}
    return {}


def extract_turned_away(
    study: dict[str, Any],
    ai_readings: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Extract Part 4 participant-flow and turned-away fields for one study."""
    ps = study.get("protocolSection") or {}
    ident = ps.get("identificationModule") or {}
    nct_id = str(ident.get("nctId") or "").strip().upper()
    has_results = bool(study.get("hasResults"))

    pf = ((study.get("resultsSection") or {}).get("participantFlowModule")) or {}
    pre_note_raw = pf.get("preAssignmentDetails") if isinstance(pf, dict) else None
    rec_note_raw = pf.get("recruitmentDetails") if isinstance(pf, dict) else None
    pre_note = pre_note_raw.strip() if isinstance(pre_note_raw, str) and pre_note_raw.strip() else None
    rec_note = rec_note_raw.strip() if isinstance(rec_note_raw, str) and rec_note_raw.strip() else None

    ret = extract_period1_retention(study)
    reading = (ai_readings or {}).get(nct_id)

    if not has_results:
        return {
            "nct_id": nct_id,
            "has_results": False,
            "flow_status": ret.get("flow_status"),
            "has_pre_assignment_note": False,
            "pre_assignment_details": None,
            "recruitment_details": None,
            "period1_started": None,
            "period1_completed": None,
            "period1_drop_withdraw_reasons": None,
            "people_screened": None,
            "people_not_enrolled": None,
            "reasons": [],
            "mentions_rescreening": False,
            "rescreening_quote": None,
            "describes_turned_away_people": False,
            "turned_away_description_fields": [],
            "turned_away_description_quote": None,
            "reading_status": "no_posted_results",
            "reading_label": None,
            "registry_caveat": REGISTRY_CAVEAT,
        }

    if pre_note is None and rec_note is None:
        return {
            "nct_id": nct_id,
            "has_results": True,
            "flow_status": ret.get("flow_status"),
            "has_pre_assignment_note": False,
            "pre_assignment_details": None,
            "recruitment_details": None,
            "period1_started": ret.get("period1_started"),
            "period1_completed": ret.get("period1_completed"),
            "period1_drop_withdraw_reasons": ret.get("drop_withdraw_reasons"),
            "people_screened": None,
            "people_not_enrolled": None,
            "reasons": [],
            "mentions_rescreening": False,
            "rescreening_quote": None,
            "describes_turned_away_people": False,
            "turned_away_description_fields": [],
            "turned_away_description_quote": None,
            "reading_status": "no_note_posted",
            "reading_label": None,
            "registry_caveat": REGISTRY_CAVEAT,
        }

    if reading is not None:
        reasons_out: list[dict[str, str | None]] = []
        for item in reading.get("reasons") or []:
            cat = item.get("category")
            if cat not in REASON_CATEGORIES:
                raise ValueError(f"{nct_id}: invalid turned-away reason category {cat!r}")
            quote = item.get("quote")
            # Enforce exact quote match against either pre_note or rec_note if non-empty.
            combined_haystack = "\n".join(x for x in (pre_note, rec_note) if x)
            if quote is not None and quote not in combined_haystack:
                raise ValueError(f"{nct_id}: turned-away reason quote not found verbatim in flow notes")
            reasons_out.append({"category": cat, "quote": quote})

        rescr_quote = reading.get("rescreening_quote")
        desc_quote = reading.get("turned_away_description_quote")
        combined = "\n".join(x for x in (pre_note, rec_note) if x)
        if rescr_quote is not None and rescr_quote not in combined:
            raise ValueError(f"{nct_id}: rescreening quote not found verbatim")
        if desc_quote is not None and desc_quote not in combined:
            raise ValueError(f"{nct_id}: description quote not found verbatim")

        return {
            "nct_id": nct_id,
            "has_results": True,
            "flow_status": ret.get("flow_status"),
            "has_pre_assignment_note": pre_note is not None,
            "pre_assignment_details": pre_note,
            "recruitment_details": rec_note,
            "period1_started": ret.get("period1_started"),
            "period1_completed": ret.get("period1_completed"),
            "period1_drop_withdraw_reasons": ret.get("drop_withdraw_reasons"),
            "people_screened": reading.get("people_screened"),
            "people_not_enrolled": reading.get("people_not_enrolled"),
            "reasons": reasons_out,
            "mentions_rescreening": bool(reading.get("mentions_rescreening")),
            "rescreening_quote": rescr_quote,
            "describes_turned_away_people": bool(reading.get("describes_turned_away_people")),
            "turned_away_description_fields": list(reading.get("turned_away_description_fields") or []),
            "turned_away_description_quote": desc_quote,
            "reading_status": "read_by_ai",
            "reading_label": AI_LABEL,
            "registry_caveat": REGISTRY_CAVEAT,
        }

    return {
        "nct_id": nct_id,
        "has_results": True,
        "flow_status": ret.get("flow_status"),
        "has_pre_assignment_note": pre_note is not None,
        "pre_assignment_details": pre_note,
        "recruitment_details": rec_note,
        "period1_started": ret.get("period1_started"),
        "period1_completed": ret.get("period1_completed"),
        "period1_drop_withdraw_reasons": ret.get("drop_withdraw_reasons"),
        "people_screened": None,
        "people_not_enrolled": None,
        "reasons": [],
        "mentions_rescreening": None,
        "rescreening_quote": None,
        "describes_turned_away_people": None,
        "turned_away_description_fields": [],
        "turned_away_description_quote": None,
        "reading_status": "note_pending_reading",
        "reading_label": None,
        "registry_caveat": REGISTRY_CAVEAT,
    }
