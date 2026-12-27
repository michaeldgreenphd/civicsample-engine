"""Part 3: Participation extractor preserving posted zero vs not-reported states.

Reuses read-only repository extractors:
  - src.sex_gender_table.build_row
  - src.race_extractor.extract_race_data
  - src.ethnicity_extractor.extract_ethnicity_data
  - age.table.build_age_row

Key analytical safeguard:
  - src.race_extractor populates omb_totals with 0 for categories that never
    appeared in the trial's posted table. Here, we inspect raw_categories so
    ONLY a category actually posted with count 0 is recorded as a posted zero;
    an unposted category row is stored as null with state "category_not_listed".
  - Continuous age summaries (mean/median/SD) are never interpolated into
    age-specific counts.
  - Marginal distributions are never multiplied; we scan all baseline measures
    to count how many trials post any multi-characteristic combination table.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from age import table as age_table
from src import ethnicity_extractor as eth_ext
from src import race_extractor as race_ext
from src import sex_gender_table as sgt
from src.utils import baseline_participants_field

OMB_RACE_KEYS: tuple[str, ...] = (
    "american_indian_alaska_native",
    "asian",
    "black_african_american",
    "native_hawaiian_pacific_islander",
    "white",
    "more_than_one_race",
    "other",
    "unknown_not_reported",
)

ETHNICITY_KEYS: tuple[str, ...] = (
    "hispanic_latino",
    "not_hispanic_latino",
    "unknown_not_reported",
)

_AXIS_PATTERNS: dict[str, re.Pattern[str]] = {
    "sex": re.compile(r"\b(?:sex|gender|female|male|women|men)\b", re.IGNORECASE),
    "race": re.compile(r"\b(?:race|racial|white|caucasian|black|african\s+american|asian|native\s+hawaiian|pacific\s+islander|american\s+indian|alaska\s+native)\b", re.IGNORECASE),
    "ethnicity": re.compile(r"\b(?:ethnicity|ethnic|hispanic|latino|latina)\b", re.IGNORECASE),
    "age": re.compile(r"\b(?:age|ages|years\s+old|older\s+than|younger\s+than|>=?\s*65|>=?\s*75|<\s*65|<\s*18)\b", re.IGNORECASE),
}

_NON_DEMO_AGE_TITLE_RE = re.compile(
    r"\b(?:dosage|stage|percentage|average|damage|leakage|coverage|storage|language|drainage|cartilage|hemorrhage|gestational|diagnosis|onset|menarche|menopause|for[- ]age)\b",
    re.IGNORECASE,
)


def _as_int_or_float(val: Any) -> int | float | None:
    if val is None or isinstance(val, bool):
        return None
    f = float(val)
    return int(f) if f.is_integer() else round(f, 4)


def detect_baseline_combinations(study: dict[str, Any]) -> list[dict[str, Any]]:
    """Detect baseline measures that cross two or more demographic characteristics.

    Checks both measure titles (excluding non-demographic substrings like 'dosage'
    and 'percentage') and class-title vs category-title pairings (for example,
    class 'Female' containing categories 'White', 'Black or African American').
    """
    bm = (study.get("resultsSection") or {}).get("baselineCharacteristicsModule") or {}
    measures = bm.get("measures") or []
    hits: list[dict[str, Any]] = []
    for m in measures:
        if not isinstance(m, dict):
            continue
        title = str(m.get("title") or "").strip()
        if not title:
            continue
        classes = [c for c in (m.get("classes") or []) if isinstance(c, dict)]
        # Exclude plain "Race/Ethnicity" single-dimension OMB combined tables only after checking
        # whether they truly cross race x ethnicity (e.g. "White, Hispanic" vs marginal rows).
        title_axes: set[str] = set()
        if re.search(r"\b(?:sex|gender)\b", title, re.IGNORECASE):
            title_axes.add("sex")
        if re.search(r"\b(?:race|races|racial)\b", title, re.IGNORECASE):
            title_axes.add("race")
        if re.search(r"\b(?:ethnicity|ethnic)\b", title, re.IGNORECASE):
            title_axes.add("ethnicity")
        if re.search(r"\bage\b", title, re.IGNORECASE) and not _NON_DEMO_AGE_TITLE_RE.search(title):
            title_axes.add("age")

        # Check class-title vs category-title cross-tabulation.
        class_titles = [str(c.get("title") or "").strip() for c in classes if str(c.get("title") or "").strip()]
        cat_titles: list[str] = []
        for c in classes:
            for cat in c.get("categories") or []:
                if isinstance(cat, dict) and isinstance(cat.get("title"), str) and cat["title"].strip():
                    cat_titles.append(cat["title"].strip())

        _generic_axis_header_re = re.compile(
            r"^\s*(?:race|races|racial|ethnicity|ethnic(?:\s+group)?|race\s*(?:/|or|and)\s*ethnic(?:ity|\s+group)?|sex|gender|age|age\s+group|demographics?)\s*:?\s*$",
            re.IGNORECASE,
        )
        specific_class_titles = [t for t in class_titles if not _generic_axis_header_re.match(t)]
        class_axes = {ax for ax, rx in _AXIS_PATTERNS.items() if any(rx.search(t) for t in specific_class_titles)}
        cat_axes = {ax for ax, rx in _AXIS_PATTERNS.items() if any(rx.search(t) for t in cat_titles)}

        # Avoid counting plain "Race/Ethnicity, Customized" marginal tables unless race and ethnicity
        # appear in crossed class/category titles or explicit "by" / "x" phrasing.
        is_crossed_title = len(title_axes) >= 2 and bool(
            re.search(r"\b(?:by|and|stratified|crossed|\bx\b)\b", title, re.IGNORECASE)
        )
        # Note: "Sex by Age", "Race by Sex", "Age and Sex"; exclude bare "Race/Ethnicity" unless crossed values appear.
        if title_axes == {"race", "ethnicity"} and not re.search(r"\b(?:by|stratified|crossed|\bx\b)\b", title, re.IGNORECASE):
            is_crossed_title = False
        is_crossed_structure = (
            len(specific_class_titles) >= 2
            and bool(cat_titles)
            and bool(class_axes)
            and bool(cat_axes)
            and (class_axes != cat_axes)
        )
        # Also detect compound category labels like "White Male", "Black Female", "Female, >=65".
        compound_cats = [
            t for t in cat_titles
            if sum(1 for ax, rx in _AXIS_PATTERNS.items() if rx.search(t)) >= 2
            and not (
                re.search(r"\b(?:white|black|asian|native|pacific|other|unknown)\b", t, re.IGNORECASE)
                and re.search(r"\b(?:hispanic|latino)\b", t, re.IGNORECASE)
                and not re.search(r"\b(?:male|female|women|men|age|years?)\b", t, re.IGNORECASE)
                and re.search(r"\b(?:non[- ]?hispanic|not\s+hispanic)\b", t, re.IGNORECASE) is None
                and "race" in title.casefold() and "ethnicity" in title.casefold()
            )
        ]
        # Wait: even "Non-Hispanic White" or "Hispanic White" IS a race x ethnicity combination!
        race_eth_crossed_cats = [
            t for t in cat_titles
            if _AXIS_PATTERNS["race"].search(t)
            and _AXIS_PATTERNS["ethnicity"].search(t)
            and not re.fullmatch(r"(?i)unknown\s*(?:/|or)\s*not\s*reported", t)
            and "race/ethnicity" not in t.casefold()
        ]
        if is_crossed_title or is_crossed_structure or compound_cats or race_eth_crossed_cats:
            axes = sorted(title_axes | class_axes | cat_axes)
            if len(axes) >= 2:
                hits.append({
                    "title": title,
                    "axes": axes,
                    "detection_basis": (
                        "crossed_structure" if is_crossed_structure
                        else "compound_categories" if (compound_cats or race_eth_crossed_cats)
                        else "crossed_title"
                    ),
                    "sample_labels": (compound_cats or race_eth_crossed_cats or class_titles[:4])[:5],
                })
    return hits


def _build_race_block(race_raw: dict[str, Any], baseline_count: int | None) -> dict[str, Any]:
    """Build non-collapsing race counts distinguishing posted zero from absent category row."""
    reported = bool(race_raw.get("reported"))
    raw_cats = race_raw.get("raw_categories") or []
    present_cats: dict[str, int] = {}
    for entry in raw_cats:
        if not isinstance(entry, dict):
            continue
        cat_key = entry.get("omb_category")
        cnt = entry.get("count")
        if isinstance(cat_key, str) and cat_key in OMB_RACE_KEYS and isinstance(cnt, (int, float)):
            present_cats[cat_key] = present_cats.get(cat_key, 0) + int(cnt)

    # Note: joint_sex_counts inside race_extractor captures race x sex when present.
    row_sum = sum(present_cats.values())
    race_flags = list(race_raw.get("flags") or [])
    omb_sum = sum(int(v) for v in (race_raw.get("omb_totals") or {}).values() if isinstance(v, (int, float)))
    # Preserve denominator-balanced source population denominator without inventing unlisted category counts.
    table_total = (
        (max(row_sum, omb_sum) if "denominator_balanced" in race_flags else row_sum)
        if reported and present_cats
        else None
    )
    unknown_count = present_cats.get("unknown_not_reported") if "unknown_not_reported" in present_cats else None
    # Distinguish unknown row vs inferred shortfall; never fold inferred into posted count.
    unknown_inferred = int(race_raw.get("unknown_inferred") or 0) if reported else None
    known_total = (
        sum(v for k, v in present_cats.items() if k != "unknown_not_reported")
        if reported and present_cats
        else None
    )

    groups: dict[str, dict[str, Any]] = {}
    for key in OMB_RACE_KEYS:
        if not reported:
            groups[key] = {"count": None, "state": "not_reported"}
        elif key in present_cats:
            cnt = present_cats[key]
            groups[key] = {"count": cnt, "state": "posted_zero" if cnt == 0 else "reported_value"}
        else:
            groups[key] = {"count": None, "state": "category_not_listed"}

    return {
        "reported": reported,
        "groups": groups,
        "table_total": table_total,
        "known_total": known_total,
        "baseline_total": baseline_count,
        "unknown_explicit": int(race_raw.get("unknown_explicit") or 0) if reported else None,
        "unknown_inferred_by_extractor": unknown_inferred,
        "unknown_row_count": unknown_count,
        "has_joint_sex_counts": bool(race_raw.get("joint_sex_counts")),
        "flags": race_flags,
    }


def _build_ethnicity_block(eth_raw: dict[str, Any], baseline_count: int | None) -> dict[str, Any]:
    """Build non-collapsing ethnicity counts distinguishing posted zero from absent row."""
    reported = bool(eth_raw.get("reported"))
    raw_cats = eth_raw.get("raw_categories") or []
    present_cats: dict[str, int] = {}
    has_dim_stripped = any(
        isinstance(e, dict) and "dimension_wording_stripped" in (e.get("flags") or [])
        for e in raw_cats
    )
    for entry in raw_cats:
        if not isinstance(entry, dict):
            continue
        cat_key = entry.get("omb_category") or entry.get("category")
        cnt = entry.get("count")
        entry_flags = entry.get("flags") or []
        if (
            has_dim_stripped
            and cat_key == "unknown_not_reported"
            and "dimension_wording_stripped" not in entry_flags
        ):
            # Avoid double-counting the race-half "Not Reported" row alongside "Ethnicity : Unknown".
            continue
        if isinstance(cat_key, str) and cat_key in ETHNICITY_KEYS and isinstance(cnt, (int, float)):
            present_cats[cat_key] = present_cats.get(cat_key, 0) + int(cnt)

    flags = list(eth_raw.get("flags") or [])
    not_hisp_race = 0
    if (
        reported
        and ("not_hispanic_from_combined_table" in flags or eth_raw.get("not_hispanic_from_race_rows"))
        and "not_hispanic_latino" not in present_cats
    ):
        raw_nhr = eth_raw.get("not_hispanic_from_race_rows")
        if isinstance(raw_nhr, (int, float)) and raw_nhr > 0:
            not_hisp_race = int(raw_nhr)
            present_cats["not_hispanic_latino"] = not_hisp_race

    has_any_counts = bool(present_cats)
    row_sum = sum(present_cats.values())
    omb_sum = sum(int(v) for v in (eth_raw.get("omb_totals") or {}).values() if isinstance(v, (int, float)))
    # Preserve denominator-balanced participant denominator separately from recognized category coverage.
    table_total = (
        (max(row_sum, omb_sum) if "denominator_balanced" in flags else row_sum)
        if reported and has_any_counts
        else None
    )
    known_total = (
        sum(v for k, v in present_cats.items() if k != "unknown_not_reported")
        if reported and has_any_counts
        else None
    )
    unknown_inferred = (
        max(0, table_total - row_sum)
        if reported and table_total is not None
        else (0 if reported else None)
    )

    groups: dict[str, dict[str, Any]] = {}
    for key in ETHNICITY_KEYS:
        if not reported:
            groups[key] = {"count": None, "state": "not_reported"}
        elif key in present_cats:
            cnt = present_cats[key]
            groups[key] = {"count": cnt, "state": "posted_zero" if cnt == 0 else "reported_value"}
        else:
            groups[key] = {"count": None, "state": "category_not_listed"}

    return {
        "reported": reported,
        "groups": groups,
        "table_total": table_total,
        "known_total": known_total,
        "baseline_total": baseline_count,
        "unknown_explicit": present_cats.get("unknown_not_reported", 0) if reported else None,
        "unknown_inferred_by_extractor": unknown_inferred,
        "flags": flags,
    }


def _build_sex_block(sg_row: dict[str, Any], baseline_count: int | None) -> dict[str, Any]:
    """Build sex counts strictly from the vendored sex/gender parser row."""
    status = sg_row.get("sex_report_status")
    is_part = bool(sg_row.get("is_participant_count"))
    reported = status == "reported" and is_part and bool(sg_row.get("reported_sex"))
    n_f = _as_int_or_float(sg_row.get("n_female")) if reported else None
    n_m = _as_int_or_float(sg_row.get("n_male")) if reported else None
    n_unk = _as_int_or_float(sg_row.get("n_unknown")) if status in ("reported", "explicit_unknown_only") else None
    known_total = None
    if reported and (n_f is not None or n_m is not None):
        known_total = _as_int_or_float((n_f or 0) + (n_m or 0))
    return {
        "reported": reported,
        "sex_report_status": status,
        "is_participant_count": sg_row.get("is_participant_count"),
        "female": {
            "count": n_f,
            "state": ("not_reported" if not reported else ("category_not_listed" if n_f is None else ("posted_zero" if n_f == 0 else "reported_value"))),
        },
        "male": {
            "count": n_m,
            "state": ("not_reported" if not reported else ("category_not_listed" if n_m is None else ("posted_zero" if n_m == 0 else "reported_value"))),
        },
        "unknown_explicit": n_unk,
        "known_total": known_total,
        "baseline_total": baseline_count,
        "enrollment_minus_parsed": sg_row.get("enrollment_minus_parsed"),
        "parser_rules_version": sg_row.get("parser_rules_version"),
    }


def _build_age_block(age_row: dict[str, Any], baseline_count: int | None) -> dict[str, Any]:
    """Build posted categorical age groups with bracket widths; never interpolate continuous stats."""
    status = age_row.get("age_report_status")
    has_cat = bool(age_row.get("has_reported_categorical")) and bool(age_row.get("is_participant_count"))
    raw_brackets = age_row.get("parsed_brackets") or []
    brackets: list[dict[str, Any]] = []
    if has_cat:
        for b in raw_brackets:
            if not isinstance(b, dict):
                continue
            lo = b.get("lo_years")
            hi = b.get("hi_years")
            width = round(float(hi) - float(lo), 4) if (lo is not None and hi is not None) else None
            cnt = _as_int_or_float(b.get("count"))
            brackets.append({
                "label": b.get("raw_label") or b.get("label"),
                "lo_years": lo,
                "hi_years": hi,
                "hi_open": hi is None,
                "width_years": width,
                "count": cnt,
                "count_min": _as_int_or_float(b.get("count_min")),
                "count_max": _as_int_or_float(b.get("count_max")),
                "state": "not_reported" if cnt is None else ("posted_zero" if cnt == 0 else "reported_value"),
            })
    n_classified = _as_int_or_float(age_row.get("n_classified")) if has_cat else None
    n_unknown = _as_int_or_float(age_row.get("n_unknown")) if has_cat else None
    n_total = _as_int_or_float(age_row.get("n_total_parsed")) if has_cat else None
    return {
        "age_report_status": status,
        "has_categorical_groups": has_cat,
        "categorical_measure_title": age_row.get("categorical_measure_title") if has_cat else None,
        "brackets": brackets,
        "brackets_tile_cleanly": age_row.get("brackets_tile_cleanly") if has_cat else None,
        "n_classified": n_classified,
        "n_unknown": n_unknown,
        "table_total": n_total,
        "baseline_total": baseline_count,
        "continuous_only_note": (
            "Only continuous age summary posted; cannot determine counts for a specific age without posted age groups."
            if status == "reported_continuous_only"
            else None
        ),
        "has_continuous_summary": bool(age_row.get("has_reported_continuous")),
        "mean_years": age_row.get("mean_years"),
        "sd_years": age_row.get("sd_years"),
        "median_years": age_row.get("median_years"),
        "full_range_min": age_row.get("full_range_min"),
        "full_range_max": age_row.get("full_range_max"),
        "uninformative_reason": age_row.get("uninformative_reason"),
    }


def extract_took_part(study: dict[str, Any], snapshot_date: str = "2026-12-26") -> dict[str, Any]:
    """Extract all Part 3 participation data for one saved CT.gov API v2 study."""
    ps = study.get("protocolSection") or {}
    ident = ps.get("identificationModule") or {}
    nct_id = str(ident.get("nctId") or "").strip().upper()
    has_results = bool(study.get("hasResults"))

    bp = baseline_participants_field(study)
    baseline_count = bp.get("count") if isinstance(bp, dict) and isinstance(bp.get("count"), int) else None
    baseline_absent_reason = bp.get("absent_reason") if isinstance(bp, dict) else None

    if not has_results:
        return {
            "nct_id": nct_id,
            "has_results": False,
            "baseline_participants": baseline_count,
            "baseline_absent_reason": "no_posted_results",
            "sex": {
                "reported": False,
                "sex_report_status": "no_posted_results",
                "is_participant_count": None,
                "female": {"count": None, "state": "not_reported"},
                "male": {"count": None, "state": "not_reported"},
                "unknown_explicit": None,
                "known_total": None,
                "baseline_total": None,
                "enrollment_minus_parsed": None,
                "parser_rules_version": None,
            },
            "race": {
                "reported": False,
                "groups": {k: {"count": None, "state": "not_reported"} for k in OMB_RACE_KEYS},
                "table_total": None,
                "known_total": None,
                "baseline_total": None,
                "unknown_explicit": None,
                "unknown_inferred_by_extractor": None,
                "unknown_row_count": None,
                "has_joint_sex_counts": False,
                "flags": [],
            },
            "ethnicity": {
                "reported": False,
                "groups": {k: {"count": None, "state": "not_reported"} for k in ETHNICITY_KEYS},
                "table_total": None,
                "known_total": None,
                "baseline_total": None,
                "unknown_explicit": None,
                "unknown_inferred_by_extractor": None,
                "flags": [],
            },
            "age": {
                "age_report_status": "no_posted_results",
                "has_categorical_groups": False,
                "categorical_measure_title": None,
                "brackets": [],
                "brackets_tile_cleanly": None,
                "n_classified": None,
                "n_unknown": None,
                "table_total": None,
                "baseline_total": None,
                "continuous_only_note": None,
                "has_continuous_summary": False,
                "mean_years": None,
                "sd_years": None,
                "median_years": None,
                "full_range_min": None,
                "full_range_max": None,
                "uninformative_reason": None,
            },
            "reports_any_combination": False,
            "combinations_found": [],
        }

    sg_row = sgt.build_row(study, snapshot_date=snapshot_date, refetched=bool((study.get("_like_you_meta") or {}).get("refetched_single")))
    race_raw = race_ext.extract_race_data(study)
    eth_raw = eth_ext.extract_ethnicity_data(study)
    age_row = age_table.build_age_row(study, snapshot_date=snapshot_date, refetched=bool((study.get("_like_you_meta") or {}).get("refetched_single")))

    combos = detect_baseline_combinations(study)
    has_joint_sex_race = bool(race_raw.get("joint_sex_counts"))
    if has_joint_sex_race and not any("sex" in c["axes"] and "race" in c["axes"] for c in combos):
        combos.append({
            "title": "Race x Sex (race_extractor.joint_sex_counts)",
            "axes": ["race", "sex"],
            "detection_basis": "race_extractor_joint_sex_counts",
            "sample_labels": [],
        })

    return {
        "nct_id": nct_id,
        "has_results": True,
        "baseline_participants": baseline_count,
        "baseline_absent_reason": baseline_absent_reason,
        "sex": _build_sex_block(sg_row, baseline_count),
        "race": _build_race_block(race_raw, baseline_count),
        "ethnicity": _build_ethnicity_block(eth_raw, baseline_count),
        "age": _build_age_block(age_row, baseline_count),
        "reports_any_combination": len(combos) > 0,
        "combinations_found": combos,
    }
