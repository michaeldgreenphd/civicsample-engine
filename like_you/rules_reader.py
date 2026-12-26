"""Part 2: Deterministic entry-rule reader reusing eligibility/ where applicable.

Never edits eligibility/. Runs eligibility.sections.parse_eligibility_sections
and eligibility.table.build_eligibility_row first, then extracts exact
quote-backed rows for:
  - egfr (mL/min/1.73m2 or mL/min, kept separate from creatinine_clearance)
  - creatinine_clearance (mL/min, kept separate from egfr)
  - potassium (mmol/L or mEq/L; rejects salt/drug doses)
  - lvef (%; handles EF abbreviation and post-value "(40% or higher)")
  - age (years; preserves exact < vs <= and > vs >=)
  - sbp and dbp (mmHg; handles slash notation and conditional medication rules)
  - language (reusing eligibility/ language_or_literacy spans)
  - time_window (standalone event/therapy windows, plus attached time_window)

Handles ClinicalTrials.gov API v2 markdown-escaped comparators (\\<, \\>, \\<=, \\>=)
while preserving the exact character offsets against raw_text so every stored
row upholds: raw_text[start_char:end_char] == quote.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eligibility.sections import ClauseSpan, parse_eligibility_sections
from eligibility.table import build_eligibility_row

READER_VERSION = "like_you_rules_reader/1.0.0"
DEFAULT_DATE_READ = "2026-12-26"

MEASURES: tuple[str, ...] = (
    "egfr",
    "creatinine_clearance",
    "potassium",
    "lvef",
    "age",
    "sbp",
    "dbp",
    "language",
    "time_window",
)

# Comparator token allowing CT.gov API v2 backslash-escaped Markdown (< and >).
_OP_PAT = (
    r"(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>|=|"
    r"less\s+than\s+or\s+equal\s+to|"
    r"greater\s+than\s+or\s+equal\s+to|"
    r"more\s+than\s+or\s+equal\s+to|"
    r"equal\s+to\s+or\s+less\s+than|"
    r"equal\s+to\s+or\s+greater\s+than|"
    r"no\s+more\s+than|not\s+more\s+than|at\s+most|up\s+to|"
    r"no\s+less\s+than|not\s+less\s+than|at\s+least|"
    r"less\s+than|fewer\s+than|lower\s+than|below|under|"
    r"greater\s+than|more\s+than|higher\s+than|above|over|exceeding)"
)
_POST_OP_PAT = (
    r"(?:or\s+(?:lower|less|below)|or\s+(?:higher|greater|more|above)|"
    r"and\s+(?:lower|less|below)|and\s+(?:higher|greater|more|above))"
)

_NEG_STEM_IN_INCLUSION_RE = re.compile(
    r"^\s*(?:(?:\*(?!\*)|[-+•◦▪▸‣–—]|\([0-9a-zA-Z]{1,4}\)|[0-9a-zA-Z]{1,3}[.)])\s+)?"
    r"(?:(?:who|that|and|with)\s+)?"
    r"(?:(?:all\s+)?(?:participants?|patients?|subjects?|individuals?|adults?|women|men)\s+)?"
    r"(?:(?:must|may|shall|should|can)\s+not\s+(?:have|be|exhibit|present\s+with)\b|"
    r"cannot\s+(?:have|be)\b|"
    r"(?:have|has)\s+no\s+(?:history\s+of|evidence\s+of|prior|previous|known|active|current|documented)?\b|"
    r"no\s+(?:history\s+of|evidence\s+of|prior|previous|known|active|current|documented|clinical|concurrent)\b|"
    r"absence\s+of\b|free\s+(?:of|from)\b|without\b)",
    re.IGNORECASE,
)

_CLAUSE_EXPLICIT_EXCL_RE = re.compile(
    r"\b(?:is\s+excluded|are\s+excluded|will\s+be\s+excluded|are\s+ineligible|is\s+ineligible|"
    r"not\s+eligible|excluded\s+if|must\s+not\b|may\s+not\b|cannot\b)\b",
    re.IGNORECASE,
)

_TIME_WINDOW_RE = re.compile(
    r"\b(?:"
    r"(?:within|in)\s+(?:the\s+)?(?:last|past|prior|preceding)?\s*"
    r"(?:(?:<=|>=|\\?<|\\?>|≤|≥|<|>|at\s+least|at\s+most|no\s+more\s+than)\s*)?"
    r"(?P<v1>\d+(?:\.\d+)?)\s*(?P<u1>years?|yrs?|months?|mos?|weeks?|wks?|days?|hours?|hrs?)"
    r"(?:\s+(?:prior|before|of|preceding|after|following)\s+[a-z][a-z0-9\s\-/]{2,35})?|"
    r"(?:for\s+)?(?:at\s+least|minimum\s+of|>=|\\?>=|≥|>|\\?>)\s*"
    r"(?P<v2>\d+(?:\.\d+)?)\s*(?P<u2>years?|yrs?|months?|mos?|weeks?|wks?|days?|hours?|hrs?)"
    r"(?:\s+(?:prior|before)\s+[a-z][a-z0-9\s\-/]{2,35})?"
    r")",
    re.IGNORECASE,
)

# Conditional / historical markers affecting whether a single rule unconditionally excludes a patient today.
_PRIOR_HISTORY_RE = re.compile(
    r"\b(?:history\s+of|prior\s+|previous\s+|documented\s+prior|in\s+the\s+past|"
    r"within\s+(?:the\s+)?(?:last|past|prior|preceding)\s+\d+)\b",
    re.IGNORECASE,
)
_IF_NOT_ON_RE = re.compile(
    r"\b(?:if\s+(?:not\s+on|on|receiving|taking|treated|without|patient\s+is|participant\s+is|subjects?\s+(?:is|are)|in\s+sinus|in\s+af|with\s+atrial)|"
    r"for\s+(?:patients?|participants?|subjects?)\s+(?:with|without|on|not\s+on|who)|"
    r"in\s+(?:patients?|participants?|subjects?)\s+(?:with|without|on|not\s+on|receiving|taking)|"
    r"unless\b|except\b|in\s+the\s+setting\s+of\b|"
    r"part\s+[1-9a-z]|cohort\s+[1-9a-z]|arm\s+[1-9a-z]|group\s+[1-9a-z])\b",
    re.IGNORECASE,
)

_EGFR_LABEL_RE = re.compile(
    r"\b(?:e-?gfr|estimated\s+glomerular\s+filtration\s+rate|estimated\s+gfr|mdrd|ckd[- ]?epi|"
    r"glomerular\s+filtration\s+rate)\b",
    re.IGNORECASE,
)
_CRCL_LABEL_RE = re.compile(
    r"\b(?:crcl|cr\.?\s*cl\.?|creatinine\s+clearance|cockcroft[- ]?gault)\b",
    re.IGNORECASE,
)

_POTASSIUM_LABEL_RE = re.compile(
    r"\b(?:serum\s+|plasma\s+|blood\s+|venous\s+)?(?:potassium|hyperkalemia|k\s*\+(?!\s*[a-z])|k\s*\+\s*level)\b",
    re.IGNORECASE,
)
_DRUG_SALT_CONTEXT_RE = re.compile(
    r"\b(?:losartan|potassium\s+(?:chloride|citrate|bicarbonate|gluconate|sparing|supplements?|binders?|intake|diet)|"
    r"tablets?|capsules?|oral\s+potassium)\b",
    re.IGNORECASE,
)

_LVEF_LABEL_RE = re.compile(
    r"\b(?:lvef|left\s+ventricular\s+ejection\s+fraction|ejection\s+fraction|\bef\b)\b",
    re.IGNORECASE,
)
_LVEF_NON_VALUE_RE = re.compile(
    r"\b(?:increase|decrease|change|drop|decline|reduction|improvement|delta|gain|loss|differ(?:ence)?)"
    r"\s+(?:in\s+)?(?:lvef|left\s+ventricular\s+ejection\s+fraction|ejection\s+fraction|\bef\b)"
    r"|\b(?:by|of)\s*(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>)?\s*\d+(?:\.\d+)?\s*%\s*(?:or\s+more\s+)?(?:increase|decrease|drop|decline|reduction|change)",
    re.IGNORECASE,
)
_LVEF_REDUCED_EVENT_RE = re.compile(
    r"\bcould\s+have\s+reduced\s+the\s+ejection\s+fraction\b",
    re.IGNORECASE,
)

_SBP_LABEL_RE = re.compile(
    r"\b(?:systolic\s+blood\s+pressure|systolic\s+bp|\bsbp\b)\b",
    re.IGNORECASE,
)
_DBP_LABEL_RE = re.compile(
    r"\b(?:diastolic\s+blood\s+pressure|diastolic\s+bp|\bdbp\b)\b",
    re.IGNORECASE,
)
_BP_SLASH_RE = re.compile(
    r"\b(?:blood\s+pressure|\bbp\b)\s*(?:\([^)\r\n]{1,25}\))?\s*(?:of\s+|is\s+|:)?\s*"
    rf"(?P<op>{_OP_PAT})?\s*(?P<sbp>\d{{2,3}})\s*/\s*(?P<dbp>\d{{2,3}})\s*(?:mm\s*hg|mmhg)?\b",
    re.IGNORECASE,
)
_PRESSURE_FALSE_POS_RE = re.compile(
    r"\b(?:pasp|rvsp|pa\s+systolic|pulmonary\s+artery|pulmonary\s+systolic|pcwp|wedge\s+pressure|cvp|rap)\b",
    re.IGNORECASE,
)


def _norm_op(raw_op: str | None) -> str | None:
    """Normalize raw/markdown-escaped comparator tokens to canonical ASCII symbols."""
    if not raw_op:
        return None
    cleaned = raw_op.strip().lower().replace("\\", "")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if cleaned in ("<=", "≤", "less than or equal to", "equal to or less than", "no more than", "not more than", "at most", "up to", "or lower", "or less", "or below", "and lower", "and less", "and below"):
        return "<="
    if cleaned in (">=", "≥", "greater than or equal to", "more than or equal to", "equal to or greater than", "no less than", "not less than", "at least", "or higher", "or greater", "or more", "or above", "and higher", "and greater", "and more", "and above"):
        return ">="
    if cleaned in ("<", "less than", "fewer than", "lower than", "below", "under"):
        return "<"
    if cleaned in (">", "greater than", "more than", "higher than", "above", "over", "exceeding"):
        return ">"
    if cleaned == "=":
        return "="
    return None


def _invert_op(op: str) -> str:
    """Invert an inequality comparator for exclusion -> allowed conversion if needed."""
    return {
        "<": ">=",
        "<=": ">",
        ">": "<=",
        ">=": "<",
        "=": "!=",
        "between": "outside",
    }.get(op, op)


def _clause_side(clause: ClauseSpan) -> str:
    """Determine whether a clause states a must_have or must_not_have rule."""
    if clause.section_kind == "exclusion":
        return "must_not_have"
    if clause.section_kind == "inclusion":
        if _NEG_STEM_IN_INCLUSION_RE.search(clause.verbatim_text):
            return "must_not_have"
        return "must_have"
    # unheaded clause: require explicit exclusion or keep as must_have only with verb.
    if _CLAUSE_EXPLICIT_EXCL_RE.search(clause.verbatim_text):
        return "must_not_have"
    return "must_have"


def _extract_time_window_text(text: str) -> str | None:
    """Extract first concise time-window phrase from a clause, if present."""
    m = _TIME_WINDOW_RE.search(text)
    if not m:
        return None
    return re.sub(r"\s+", " ", m.group(0).strip())


def _is_conditional_clause(text: str, local_start: int, local_end: int) -> tuple[bool, str | None]:
    """Detect whether a specific comparison is conditional on medication/history/subgroup/OR."""
    after = text[local_end : min(len(text), local_end + 85)]
    before = text[max(0, local_start - 70) : local_start]
    if re.search(r"^\s*(?:,\s*)?if\s+not\s+on\b", after, re.IGNORECASE):
        m = re.search(r"if\s+not\s+on[^,.;]{0,70}", after, re.IGNORECASE)
        return True, m.group(0).strip() if m else "conditional medication rule"
    if re.search(r"\birrespective\s+of\b", after, re.IGNORECASE):
        return False, None
    if _PRIOR_HISTORY_RE.search(before):
        # Prior history of hyperkalemia >= 6.0 or prior LVEF <= 35% is conditional/historical, not current lab.
        if re.search(r"\b(?:prior|previous|history\s+of)\b", before, re.IGNORECASE):
            m = re.search(r"(?:prior|previous|history\s+of)[^,.;]{0,55}", before, re.IGNORECASE)
            return True, m.group(0).strip() if m else "prior history criterion"
    # Check "if ..." / "for patients with ..." / "in the setting of ..." in local tail or head.
    tail_clause = re.split(r"[.;]|(?:\bor\b\s*(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>|\d))", after, maxsplit=1)[0]
    m_after = _IF_NOT_ON_RE.search(tail_clause)
    if m_after:
        return True, m_after.group(0).strip()
    if re.search(r"\b(?:e\.g\.|such\s+as|for\s+example|defined\s+as)\s*$", before, re.IGNORECASE):
        return True, "example or definition"
    return False, None


def _make_row(
    *,
    nct_id: str,
    raw_text: str,
    start_char: int,
    end_char: int,
    section: str,
    cohort_label: str | None,
    measure: str,
    comparison: str | None,
    limit: float | None,
    limit_high: float | None,
    text_value: str | None,
    unit: str | None,
    side: str,
    is_conditional_or_alternative: bool,
    condition_note: str | None,
    time_window: str | None,
    reader: str,
    date_read: str,
) -> dict[str, Any]:
    """Construct a rule row and enforce the exact character-slice quote invariant."""
    quote = raw_text[start_char:end_char]
    if not quote or raw_text[start_char:end_char] != quote:
        raise ValueError(f"{nct_id}: quote slice mismatch [{start_char}:{end_char}]")
    return {
        "nct_id": nct_id,
        "quote": quote,
        "start_char": start_char,
        "end_char": end_char,
        "section": section,
        "cohort_label": cohort_label,
        "measure": measure,
        "comparison": comparison,
        "limit": limit,
        "limit_high": limit_high,
        "text_value": text_value,
        "unit": unit,
        "side": side,
        "is_conditional_or_alternative": is_conditional_or_alternative,
        "condition_note": condition_note,
        "time_window": time_window,
        "reader": reader,
        "date_read": date_read,
        "checked by a person": False,
        "checked_by_a_person": False,
    }


def _extract_value_comparisons_after_label(
    text: str,
    label_end: int,
    *,
    unit_pat: str,
    min_val: float,
    max_val: float,
    allow_chained_or: bool = False,
) -> list[dict[str, Any]]:
    """Scan immediately after a measure label for numeric comparisons or ranges."""
    # Allow short parentheticals/aliases and filler words ("(e.g. MDRD)", "of", "is", ":")
    window_end = min(len(text), label_end + 140)
    tail = text[label_end:window_end]
    # Cut tail at next major clause separator or another lab keyword so we don't jump labs.
    stop_m = re.search(
        r"[;\r\n]|(?:\band\s*/\s*or\b|\band\b|\bor\b)\s*(?:potassium|k\+|sodium|hemoglobin|hgb|platelets?|alt\b|ast\b|bilirubin|crcl|creatinine\s+clearance|egfr|lvef|nyha|nt-?probnp|bnp|sbp|dbp|bmi|systolic|diastolic)",
        tail,
        re.IGNORECASE,
    )
    if stop_m:
        tail = tail[: stop_m.start()]

    found: list[dict[str, Any]] = []
    # 1. Explicit range: "between 30 and 60", "30 to 60", "30-60", "30 - <60"
    range_re = re.compile(
        r"^(?:[^0-9<>≤≥\-]{0,55}?)"
        r"(?:between\s+|of\s+|is\s+|:|\s)*"
        r"(?P<lo>\d+(?:\.\d+)?)\s*(?:" + unit_pat + r")?\s*"
        r"(?:to|through|and|-|–|—)\s*"
        r"(?P<hi_op>\\?<|\\?<=|<|<=|≤)?\s*(?P<hi>\d+(?:\.\d+)?)\s*(?P<unit>" + unit_pat + r")?",
        re.IGNORECASE,
    )
    # Require label not followed immediately by a different lab unit like mg/dL for eGFR.
    rm = range_re.search(tail)
    if rm and not re.search(r"%\s*(?:decline|drop|change|reduction)", tail[rm.end() : rm.end() + 20], re.IGNORECASE):
        lo = float(rm.group("lo"))
        hi = float(rm.group("hi"))
        # Reject age ranges or mismatched large integers when unit is required or implausible.
        if min_val <= lo <= max_val and min_val <= hi <= max_val and lo <= hi:
            # Guard against "within 30 to 90 days" or "1 to 2 months".
            after_hi = tail[rm.end() : rm.end() + 18]
            if not re.match(r"^\s*(?:days?|weeks?|wks?|months?|mos?|years?|yrs?|hours?|hrs?|minutes?|min\b|mg/dl|g/dl|pg/ml|kg/m)", after_hi, re.IGNORECASE):
                hi_op = _norm_op(rm.group("hi_op"))
                found.append({
                    "comparison": "between",
                    "limit": lo,
                    "limit_high": hi,
                    "hi_inclusive": hi_op != "<",
                    "local_start": label_end + rm.start(),
                    "local_end": label_end + rm.end(),
                })
                return found

    # 2. Single comparison(s), optionally chained with "or" / "and" (e.g., SBP >=160 ... or >=180).
    single_re = re.compile(
        rf"(?P<op>{_OP_PAT})\s*(?P<val>\d+(?:\.\d+)?)\s*(?:(?P<unit>{unit_pat}))?(?:\s*(?P<post_op>{_POST_OP_PAT}))?"
        rf"|(?P<val2>\d+(?:\.\d+)?)\s*(?:(?P<unit2>{unit_pat}))?\s*(?P<post_op2>{_POST_OP_PAT})",
        re.IGNORECASE,
    )
    prefix_ok = re.match(r"^(?:\s*\([^)\r\n]{1,45}\))?\s*(?:of\s+|is\s+|was\s+|level\s+|value\s+|at\s+screening\s+|:|\s|,)*", tail, re.IGNORECASE)
    start_offset = prefix_ok.end() if prefix_ok else 0
    scan_segment = tail[start_offset:]
    for idx, sm in enumerate(single_re.finditer(scan_segment)):
        if idx == 0 and sm.start() > 45:
            break
        if idx > 0 and not allow_chained_or:
            break
        # On chained matches (like SBP >= 160 ... or >= 180), require an "or" / "and" joiner before it
        # and make sure we didn't cross a medication number like ">=3 blood pressure lowering medications".
        if idx > 0:
            after_unit = scan_segment[sm.end() : sm.end() + 30]
            if re.match(r"^\s*(?:blood\s+pressure|bp\s+lowering|medications?|drugs?|agents?|consecutive|measurements?|minutes?|days?|weeks?|months?|years?|hrs?|hours?|mg\b|g/dl|%|pg/ml|kg/m)", after_unit, re.IGNORECASE):
                continue
        raw_val = sm.group("val") or sm.group("val2")
        if raw_val is None:
            continue
        val = float(raw_val)
        if not (min_val <= val <= max_val):
            continue
        after_check = scan_segment[sm.end() : sm.end() + 24]
        if re.match(r"^\s*(?:days?|weeks?|wks?|months?|mos?|years?|yrs?|hours?|hrs?|minutes?|min\b|consecutive|medications?|agents?|drugs?|kg/m|pg/ml|g/dl)", after_check, re.IGNORECASE):
            continue
        raw_op = sm.group("op") or sm.group("post_op2") or sm.group("post_op")
        if sm.group("op") and sm.group("post_op"):
            # Rare form like ">= 40% or higher"
            op = _norm_op(sm.group("op"))
        else:
            op = _norm_op(raw_op)
        if op is None:
            continue
        found.append({
            "comparison": op,
            "limit": val,
            "limit_high": None,
            "local_start": label_end + start_offset + sm.start(),
            "local_end": label_end + start_offset + sm.end(),
        })
    return found


def _extract_renal_rules(nct_id: str, raw_text: str, clause: ClauseSpan, date_read: str) -> list[dict[str, Any]]:
    """Extract separate eGFR and CrCl rules from one clause."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)

    # Reject change-from-baseline % criteria.
    def _is_percent_change(end_pos: int) -> bool:
        return bool(re.match(r"^\s*%\s*(?:decline|decrease|drop|reduction|change|increase)?\b", txt[end_pos : end_pos + 22], re.IGNORECASE))

    for measure, label_re, unit, unit_pat in (
        ("egfr", _EGFR_LABEL_RE, "mL/min/1.73m2", r"m[lL]\s*/\s*min(?:\s*/\s*1\.73\s*m(?:2|²|\^2))?"),
        ("creatinine_clearance", _CRCL_LABEL_RE, "mL/min", r"m[lL]\s*/\s*min(?:\s*/\s*1\.73\s*m(?:2|²|\^2))?"),
    ):
        for lm in label_re.finditer(txt):
            # Avoid matching "CKD-EPI" as a second hit right after "eGFR (CKD-EPI)".
            if lm.group(0).lower() in ("mdrd", "ckd-epi", "ckd epi", "cockcroft-gault", "cockcroft gault"):
                prev = txt[max(0, lm.start() - 35) : lm.start()]
                if _EGFR_LABEL_RE.search(prev) or _CRCL_LABEL_RE.search(prev):
                    continue
            # Also avoid matching "estimated glomerular filtration rate" inside "eGFR (estimated glomerular filtration rate)".
            if lm.group(0).lower().startswith("estimated"):
                prev = txt[max(0, lm.start() - 15) : lm.start()]
                if re.search(r"e-?gfr\s*\(\s*$", prev, re.IGNORECASE):
                    continue
            # Avoid matching "glomerular filtration rate" right after "estimated".
            if lm.group(0).lower().startswith("glomerular"):
                prev = txt[max(0, lm.start() - 15) : lm.start()]
                if re.search(r"estimated\s+$", prev, re.IGNORECASE):
                    continue
            # Reject if followed immediately by "mg/dL" (serum creatinine).
            matches = _extract_value_comparisons_after_label(
                txt, lm.end(), unit_pat=unit_pat, min_val=5.0, max_val=180.0, allow_chained_or=False
            )
            for item in matches:
                if _is_percent_change(item["local_end"]):
                    continue
                is_cond, cond_note = _is_conditional_clause(txt, lm.start(), item["local_end"])
                rows.append(_make_row(
                    nct_id=nct_id,
                    raw_text=raw_text,
                    start_char=clause.start_char,
                    end_char=clause.end_char,
                    section=clause.section_kind,
                    cohort_label=clause.cohort_label,
                    measure=measure,
                    comparison=item["comparison"],
                    limit=item["limit"],
                    limit_high=item["limit_high"],
                    text_value=None,
                    unit=unit,
                    side=side,
                    is_conditional_or_alternative=is_cond,
                    condition_note=cond_note,
                    time_window=tw,
                    reader=READER_VERSION,
                    date_read=date_read,
                ))
    # Deduplicate identical (measure, comparison, limit, limit_high, start_char, end_char)
    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        key = (r["measure"], r["comparison"], r["limit"], r["limit_high"], r["start_char"], r["end_char"])
        dedup[key] = r
    return list(dedup.values())


def _extract_potassium_rules(nct_id: str, raw_text: str, clause: ClauseSpan, date_read: str) -> list[dict[str, Any]]:
    """Extract serum/plasma potassium limits in mmol/L or mEq/L, rejecting salt doses."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    if _DRUG_SALT_CONTEXT_RE.search(txt) and not re.search(r"\b(?:serum|plasma|blood)\s+potassium\b", txt, re.IGNORECASE):
        # Allow if an actual mmol/L or mEq/L lab comparison is clearly present for potassium.
        if not re.search(r"potassium[^\r\n.;]{0,35}(?:mmol/l|meq/l)", txt, re.IGNORECASE):
            return rows
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)
    for lm in _POTASSIUM_LABEL_RE.finditer(txt):
        if lm.group(0).lower().startswith("hyperkalemia"):
            # Only capture if followed by a numeric lab threshold (e.g., "hyperkalemia (>5.5 mmol/L)").
            pass
        matches = _extract_value_comparisons_after_label(
            txt, lm.end(), unit_pat=r"mmol\s*/\s*l|meq\s*/\s*l", min_val=1.5, max_val=8.5, allow_chained_or=False
        )
        for item in matches:
            after_seg = txt[item["local_end"] : item["local_end"] + 16]
            if re.match(r"^\s*(?:mg\b|g\b|mcg\b|tablets?|capsules?|ml\b)", after_seg, re.IGNORECASE):
                continue
            unit = "mEq/L" if re.search(r"meq\s*/\s*l", txt[item["local_start"] : item["local_end"] + 10], re.IGNORECASE) else "mmol/L"
            is_cond, cond_note = _is_conditional_clause(txt, lm.start(), item["local_end"])
            # Check explicit "prior ... potassium" phrasing inside the same bullet.
            local_pre = txt[max(0, lm.start() - 35) : lm.start()]
            if re.search(r"\b(?:prior|previous|history\s+of|documented\s+prior)\b", local_pre, re.IGNORECASE):
                is_cond = True
                cond_note = cond_note or "prior history of potassium value"
            # Check "in the setting of MRA"
            if re.search(r"in\s+the\s+setting\s+of", txt[item["local_end"] : item["local_end"] + 50], re.IGNORECASE):
                is_cond = True
                cond_note = cond_note or "in the setting of specific medication history"
            rows.append(_make_row(
                nct_id=nct_id,
                raw_text=raw_text,
                start_char=clause.start_char,
                end_char=clause.end_char,
                section=clause.section_kind,
                cohort_label=clause.cohort_label,
                measure="potassium",
                comparison=item["comparison"],
                limit=item["limit"],
                limit_high=item["limit_high"],
                text_value=None,
                unit=unit,
                side=side,
                is_conditional_or_alternative=is_cond,
                condition_note=cond_note,
                time_window=tw,
                reader=READER_VERSION,
                date_read=date_read,
            ))
    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        dedup[(r["measure"], r["comparison"], r["limit"], r["limit_high"], r["start_char"], r["end_char"])] = r
    return list(dedup.values())


def _extract_lvef_rules(nct_id: str, raw_text: str, clause: ClauseSpan, date_read: str) -> list[dict[str, Any]]:
    """Extract quantitative LVEF / EF percentage limits, rejecting delta/event phrases."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    if _LVEF_REDUCED_EVENT_RE.search(txt) and not re.search(r"\d+(?:\.\d+)?\s*%", txt):
        return rows
    if _LVEF_NON_VALUE_RE.search(txt) and not re.search(r"(?:lvef|ejection\s+fraction)\s*(?:of\s+)?(?:\([^)]*\)\s*)?(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>)\s*\d+", txt, re.IGNORECASE):
        return rows
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)
    for lm in _LVEF_LABEL_RE.finditer(txt):
        # Skip "(EF)" right after "ejection fraction" so we don't duplicate.
        if lm.group(0).lower() == "ef":
            prev = txt[max(0, lm.start() - 25) : lm.start()]
            if re.search(r"(?:ejection\s+fraction|lvef)\s*\(\s*$", prev, re.IGNORECASE):
                continue
        matches = _extract_value_comparisons_after_label(
            txt, lm.end(), unit_pat=r"%", min_val=5.0, max_val=90.0, allow_chained_or=False
        )
        for item in matches:
            # Skip non-LVEF percentages like "10% increase".
            if re.search(r"\b(?:increase|decrease|change|drop|decline|reduction|improvement)\b", txt[max(0, item["local_start"] - 20) : item["local_end"] + 25], re.IGNORECASE):
                continue
            # Require either "%" in the matched span/tail OR "lvef"/"ejection fraction" explicitly.
            matched_span = txt[item["local_start"] : min(len(txt), item["local_end"] + 5)]
            if lm.group(0).lower() == "ef" and "%" not in matched_span:
                continue
            is_cond, cond_note = _is_conditional_clause(txt, lm.start(), item["local_end"])
            # Also handle "and/or" or "or" between two different EF criteria if mentioned in same clause.
            rows.append(_make_row(
                nct_id=nct_id,
                raw_text=raw_text,
                start_char=clause.start_char,
                end_char=clause.end_char,
                section=clause.section_kind,
                cohort_label=clause.cohort_label,
                measure="lvef",
                comparison=item["comparison"],
                limit=item["limit"],
                limit_high=item["limit_high"],
                text_value=None,
                unit="%",
                side=side,
                is_conditional_or_alternative=is_cond,
                condition_note=cond_note,
                time_window=tw,
                reader=READER_VERSION,
                date_read=date_read,
            ))
    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        dedup[(r["measure"], r["comparison"], r["limit"], r["limit_high"], r["start_char"], r["end_char"])] = r
    return list(dedup.values())


def _extract_bp_rules(nct_id: str, raw_text: str, clause: ClauseSpan, date_read: str) -> list[dict[str, Any]]:
    """Extract systolic (sbp) and diastolic (dbp) blood pressure rules in mmHg."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    if _PRESSURE_FALSE_POS_RE.search(txt) and not re.search(r"\b(?:systolic\s+blood\s+pressure|diastolic\s+blood\s+pressure|sbp|dbp)\b", txt, re.IGNORECASE):
        return rows
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)

    # 1. Explicit slash BP notation (e.g., "blood pressure >= 180/110 mmHg").
    slash_spans: list[tuple[int, int]] = []
    for sm in _BP_SLASH_RE.finditer(txt):
        sbp_v = float(sm.group("sbp"))
        dbp_v = float(sm.group("dbp"))
        if not (50.0 <= sbp_v <= 260.0 and 20.0 <= dbp_v <= 160.0):
            continue
        op = _norm_op(sm.group("op"))
        if op is None:
            continue
        slash_spans.append((sm.start(), sm.end()))
        is_cond, cond_note = _is_conditional_clause(txt, sm.start(), sm.end())
        for measure, val in (("sbp", sbp_v), ("dbp", dbp_v)):
            rows.append(_make_row(
                nct_id=nct_id,
                raw_text=raw_text,
                start_char=clause.start_char,
                end_char=clause.end_char,
                section=clause.section_kind,
                cohort_label=clause.cohort_label,
                measure=measure,
                comparison=op,
                limit=val,
                limit_high=None,
                text_value=None,
                unit="mmHg",
                side=side,
                is_conditional_or_alternative=is_cond,
                condition_note=cond_note,
                time_window=tw,
                reader=READER_VERSION,
                date_read=date_read,
            ))

    # 2. Explicit SBP and DBP mentions (supports chained "or >= 180 irrespective of treatments").
    for measure, label_re, lo_b, hi_b in (
        ("sbp", _SBP_LABEL_RE, 50.0, 260.0),
        ("dbp", _DBP_LABEL_RE, 20.0, 160.0),
    ):
        for lm in label_re.finditer(txt):
            # Skip "(SBP)" right after "Systolic blood pressure".
            if lm.group(0).lower() in ("sbp", "dbp"):
                prev = txt[max(0, lm.start() - 32) : lm.start()]
                if re.search(r"(?:systolic|diastolic)\s+(?:blood\s+pressure|bp)\s*\(\s*$", prev, re.IGNORECASE):
                    continue
            if any(a <= lm.start() <= b for a, b in slash_spans):
                continue
            matches = _extract_value_comparisons_after_label(
                txt, lm.end(), unit_pat=r"mm\s*hg", min_val=lo_b, max_val=hi_b, allow_chained_or=True
            )
            for item in matches:
                # For chained BP numbers like ">=160 mmHg if not on >=3 meds or >=180 mmHg irrespective of treatments",
                # reject values that obviously aren't mmHg if they appear without mmHg and are < 40.
                is_cond, cond_note = _is_conditional_clause(txt, item["local_start"], item["local_end"])
                rows.append(_make_row(
                    nct_id=nct_id,
                    raw_text=raw_text,
                    start_char=clause.start_char,
                    end_char=clause.end_char,
                    section=clause.section_kind,
                    cohort_label=clause.cohort_label,
                    measure=measure,
                    comparison=item["comparison"],
                    limit=item["limit"],
                    limit_high=item["limit_high"],
                    text_value=None,
                    unit="mmHg",
                    side=side,
                    is_conditional_or_alternative=is_cond,
                    condition_note=cond_note,
                    time_window=tw,
                    reader=READER_VERSION,
                    date_read=date_read,
                ))

    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        dedup[(r["measure"], r["comparison"], r["limit"], r["limit_high"], r["start_char"], r["end_char"])] = r
    return list(dedup.values())


def _extract_age_rules(
    nct_id: str,
    raw_text: str,
    clause: ClauseSpan,
    elig_row: dict[str, Any],
    date_read: str,
) -> list[dict[str, Any]]:
    """Extract chronological age bounds preserving exact < vs <= and > vs >=."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)

    # First check explicit quote-level patterns so strict vs inclusive operators are never dropped.
    # Ignore "legal age of majority if >18 years" conditional suffix.
    clean_for_age = re.sub(
        r"\bor\s+legal\s+age\s+of\s+majority\s+if\s+\\?>\s*\d+\s*(?:years?|yrs?)?",
        lambda m: " " * len(m.group(0)),
        txt,
        flags=re.IGNORECASE,
    )
    # Ignore third-party / gestational / onset / lookback phrases.
    if re.search(r"\b(?:gestational\s+age|age\s+at\s+(?:diagnosis|onset|menopause|menarche)|within\s+(?:the\s+)?(?:past|last)\s+\d+\s*years?)\b", clean_for_age, re.IGNORECASE):
        if not re.search(r"\b(?:aged?\s*(?:\\?>=|\\?<=|≥|≤|\\?>|\\?<)\s*\d+|\d+\s*years?\s+(?:of\s+age|and\s+older))", clean_for_age, re.IGNORECASE):
            return rows

    age_range_re = re.compile(
        r"\b(?:age[ds]?|between)\s*(?:of\s+|is\s+|:|=|between\s+)?(?P<lo>\d+(?:\.\d+)?)\s*(?:years?|yrs?)?\s*(?:to|through|and|-|–|—)\s*(?P<hi>\d+(?:\.\d+)?)\s*(?:years?|yrs?)(?:\s+of\s+age|\s+old|\s+inclusive)?\b",
        re.IGNORECASE,
    )
    m_range = age_range_re.search(clean_for_age)
    if m_range:
        lo_v = float(m_range.group("lo"))
        hi_v = float(m_range.group("hi"))
        if 0.0 <= lo_v <= hi_v <= 125.0:
            rows.append(_make_row(
                nct_id=nct_id,
                raw_text=raw_text,
                start_char=clause.start_char,
                end_char=clause.end_char,
                section=clause.section_kind,
                cohort_label=clause.cohort_label,
                measure="age",
                comparison="between",
                limit=lo_v,
                limit_high=hi_v,
                text_value=None,
                unit="years",
                side=side,
                is_conditional_or_alternative=False,
                condition_note=None,
                time_window=tw,
                reader=READER_VERSION,
                date_read=date_read,
            ))
            return rows

    age_single_re = re.compile(
        rf"\bage[ds]?\s*(?:of\s+|is\s+|:|=|must\s+be\s+)?(?P<op>{_OP_PAT})\s*(?P<val>\d+(?:\.\d+)?)\s*(?:years?|yrs?)?"
        rf"|\b(?P<val2>\d+(?:\.\d+)?)\s*(?:years?|yrs?)\s+(?:of\s+age\s+)?(?P<post>{_POST_OP_PAT})",
        re.IGNORECASE,
    )
    matched_any = False
    for am in age_single_re.finditer(clean_for_age):
        val_s = am.group("val") or am.group("val2")
        if val_s is None:
            continue
        val = float(val_s)
        if not (0.0 <= val <= 125.0):
            continue
        op = _norm_op(am.group("op") or am.group("post"))
        if op is None:
            continue
        matched_any = True
        rows.append(_make_row(
            nct_id=nct_id,
            raw_text=raw_text,
            start_char=clause.start_char,
            end_char=clause.end_char,
            section=clause.section_kind,
            cohort_label=clause.cohort_label,
            measure="age",
            comparison=op,
            limit=val,
            limit_high=None,
            text_value=None,
            unit="years",
            side=side,
            is_conditional_or_alternative=False,
            condition_note=None,
            time_window=tw,
            reader=READER_VERSION,
            date_read=date_read,
        ))
    if matched_any:
        dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
        for r in rows:
            dedup[(r["comparison"], r["limit"], r["start_char"], r["end_char"])] = r
        return list(dedup.values())

    # Fall back to eligibility/ free_text_age_cutoff evidence spans matching this clause.
    age_dom = (elig_row.get("domains") or {}).get("free_text_age_cutoff") or {}
    for ev in age_dom.get("evidence") or []:
        if ev.get("start_char") == clause.start_char and ev.get("end_char") == clause.end_char:
            thr = ev.get("extracted_thresholds") or {}
            if thr.get("min_age_years") is not None:
                op = ">=" if thr.get("min_inclusive", True) else ">"
                rows.append(_make_row(
                    nct_id=nct_id,
                    raw_text=raw_text,
                    start_char=ev["start_char"],
                    end_char=ev["end_char"],
                    section=ev["section_kind"],
                    cohort_label=ev.get("cohort_label"),
                    measure="age",
                    comparison=op,
                    limit=float(thr["min_age_years"]),
                    limit_high=None,
                    text_value=None,
                    unit="years",
                    side="must_have",
                    is_conditional_or_alternative=False,
                    condition_note=None,
                    time_window=tw,
                    reader="eligibility/1.0.1",
                    date_read=date_read,
                ))
            if thr.get("max_age_years") is not None:
                op = "<=" if thr.get("max_inclusive", True) else "<"
                rows.append(_make_row(
                    nct_id=nct_id,
                    raw_text=raw_text,
                    start_char=ev["start_char"],
                    end_char=ev["end_char"],
                    section=ev["section_kind"],
                    cohort_label=ev.get("cohort_label"),
                    measure="age",
                    comparison=op,
                    limit=float(thr["max_age_years"]),
                    limit_high=None,
                    text_value=None,
                    unit="years",
                    side="must_have",
                    is_conditional_or_alternative=False,
                    condition_note=None,
                    time_window=tw,
                    reader="eligibility/1.0.1",
                    date_read=date_read,
                ))
    return rows


def _extract_language_rules(
    nct_id: str,
    raw_text: str,
    elig_row: dict[str, Any],
    date_read: str,
) -> list[dict[str, Any]]:
    """Reuse eligibility/ language_or_literacy evidence spans directly."""
    rows: list[dict[str, Any]] = []
    lang_dom = (elig_row.get("domains") or {}).get("language_or_literacy") or {}
    for ev in lang_dom.get("evidence") or []:
        start_c = ev["start_char"]
        end_c = ev["end_char"]
        thr = ev.get("extracted_thresholds") or {}
        langs = thr.get("languages") or []
        accomm = thr.get("accommodation")
        effect = ev.get("effect")
        side = "must_not_have" if effect == "strictly_excluded" else "must_have"
        summary = ", ".join(langs) if langs else (str(accomm) if accomm else "language_or_literacy")
        if accomm:
            summary = f"{summary} ({accomm})"
        rows.append(_make_row(
            nct_id=nct_id,
            raw_text=raw_text,
            start_char=start_c,
            end_char=end_c,
            section=ev["section_kind"],
            cohort_label=ev.get("cohort_label"),
            measure="language",
            comparison="text_rule",
            limit=None,
            limit_high=None,
            text_value=summary,
            unit=None,
            side=side,
            is_conditional_or_alternative=bool(accomm),
            condition_note=accomm,
            time_window=None,
            reader="eligibility/1.0.1",
            date_read=date_read,
        ))
    return rows


def _extract_time_window_rules(
    nct_id: str,
    raw_text: str,
    clause: ClauseSpan,
    date_read: str,
) -> list[dict[str, Any]]:
    """Extract standalone time-window limits such as 'within 30 days' or 'for at least 30 days'."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    side = _clause_side(clause)
    for tm in _TIME_WINDOW_RE.finditer(txt):
        val_s = tm.group("v1") or tm.group("v2")
        unit_s = tm.group("u1") or tm.group("u2")
        if val_s is None or unit_s is None:
            continue
        val = float(val_s)
        unit_norm = unit_s.lower()
        if unit_norm.startswith("yr") or unit_norm.startswith("year"):
            unit_canon = "years"
        elif unit_norm.startswith("mo"):
            unit_canon = "months"
        elif unit_norm.startswith("wk") or unit_norm.startswith("week"):
            unit_canon = "weeks"
        elif unit_norm.startswith("hr") or unit_norm.startswith("hour"):
            unit_canon = "hours"
        else:
            unit_canon = "days"
        phrase = re.sub(r"\s+", " ", tm.group(0).strip())
        comp = "within" if tm.group("v1") is not None else "at_least"
        rows.append(_make_row(
            nct_id=nct_id,
            raw_text=raw_text,
            start_char=clause.start_char,
            end_char=clause.end_char,
            section=clause.section_kind,
            cohort_label=clause.cohort_label,
            measure="time_window",
            comparison=comp,
            limit=val,
            limit_high=None,
            text_value=phrase,
            unit=unit_canon,
            side=side,
            is_conditional_or_alternative=False,
            condition_note=None,
            time_window=phrase,
            reader=READER_VERSION,
            date_read=date_read,
        ))
    return rows


def extract_rules_for_study(
    study: dict[str, Any],
    *,
    date_read: str = DEFAULT_DATE_READ,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract all Part 2 rules for one CT.gov API v2 study plus eligibility/ summary.

    Returns (list_of_rule_rows, eligibility_package_summary).
    """
    ps = study.get("protocolSection") or {}
    ident = ps.get("identificationModule") or {}
    elig_mod = ps.get("eligibilityModule") or {}
    nct_id = str(ident.get("nctId") or "").strip().upper()
    raw_text = elig_mod.get("eligibilityCriteria")

    elig_row = build_eligibility_row(study)
    elig_summary: dict[str, Any] = {
        "nct_id": nct_id,
        "eligibility_parse_status": elig_row.get("eligibility_parse_status"),
        "section_layout": elig_row.get("section_layout"),
        "raw_criteria_present": isinstance(raw_text, str) and bool(raw_text.strip()),
        "raw_criteria_char_len": len(raw_text) if isinstance(raw_text, str) else 0,
        "eligibility_renal_thresholds": ((elig_row.get("domains") or {}).get("renal_function") or {}).get("extracted_thresholds") or {},
        "eligibility_renal_status": ((elig_row.get("domains") or {}).get("renal_function") or {}).get("status"),
        "eligibility_cardiac_thresholds": ((elig_row.get("domains") or {}).get("cardiac_function") or {}).get("extracted_thresholds") or {},
        "eligibility_cardiac_status": ((elig_row.get("domains") or {}).get("cardiac_function") or {}).get("status"),
        "eligibility_age_thresholds": ((elig_row.get("domains") or {}).get("free_text_age_cutoff") or {}).get("extracted_thresholds") or {},
        "eligibility_language_status": ((elig_row.get("domains") or {}).get("language_or_literacy") or {}).get("status"),
    }

    if not isinstance(raw_text, str) or not raw_text.strip():
        return [], elig_summary

    sectioned = parse_eligibility_sections(raw_text)
    rows: list[dict[str, Any]] = []
    for clause in sectioned.clauses:
        rows.extend(_extract_renal_rules(nct_id, raw_text, clause, date_read))
        rows.extend(_extract_potassium_rules(nct_id, raw_text, clause, date_read))
        rows.extend(_extract_lvef_rules(nct_id, raw_text, clause, date_read))
        rows.extend(_extract_bp_rules(nct_id, raw_text, clause, date_read))
        rows.extend(_extract_age_rules(nct_id, raw_text, clause, elig_row, date_read))
        rows.extend(_extract_time_window_rules(nct_id, raw_text, clause, date_read))

    rows.extend(_extract_language_rules(nct_id, raw_text, elig_row, date_read))

    # Also detect qualitative renal exclusions (no numeric eGFR/CrCl) as informational metadata
    # in elig_summary, never mixing them into numeric eGFR rules.
    has_qual_renal = bool(
        ((elig_row.get("domains") or {}).get("renal_function") or {}).get("status") == "strictly_excluded"
    )
    elig_summary["has_qualitative_renal_exclusion"] = has_qual_renal

    # Validate exact substring invariant on every emitted row.
    for row in rows:
        s, e, q = row["start_char"], row["end_char"], row["quote"]
        if raw_text[s:e] != q:
            raise AssertionError(f"Quote mismatch in {nct_id} [{s}:{e}]")

    # Deduplicate exact duplicate time_window rows within same clause.
    seen: set[tuple[Any, ...]] = set()
    unique_rows: list[dict[str, Any]] = []
    for r in rows:
        key = (
            r["nct_id"],
            r["measure"],
            r["comparison"],
            r["limit"],
            r["limit_high"],
            r["text_value"],
            r["unit"],
            r["side"],
            r["start_char"],
            r["end_char"],
        )
        if key not in seen:
            seen.add(key)
            unique_rows.append(r)

    return unique_rows, elig_summary
