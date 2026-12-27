"""Part 2: Deterministic entry-rule reader reusing eligibility/ where applicable.

Version 1.1.0 (refined strictly from the 120-trial blind audit findings in
like_you/data/rule_audit_120_results.json; v1.0.0 baseline scores remain frozen
there, and v1.1.0 is validated independently on 60 fresh disjoint trials).

Never edits eligibility/. Runs eligibility.sections.parse_eligibility_sections
and eligibility.table.build_eligibility_row first, then extracts exact
quote-backed rows for:
  - egfr (mL/min/1.73m2 or mL/min, kept separate from creatinine_clearance)
  - creatinine_clearance (mL/min, kept separate from egfr)
  - potassium (mmol/L or mEq/L; rejects salt/drug doses)
  - lvef (%; handles EF abbreviation, decimals < 1.0, spaced operators, mixed bounds)
  - age (years/days; preserves exact < vs <= and > vs >=)
  - sbp and dbp (mmHg; handles slash notation, value-before-label, double negation)
  - language (reuses eligibility/ spans plus deterministic language/literacy fallback)
  - time_window (eligibility lookback/stability/washout/treatment windows only;
    excludes life-expectancy prognosis, age limits, and visit schedule labels)

Handles ClinicalTrials.gov API v2 markdown-escaped comparators (\\<, \\>, \\<=, \\>=)
while preserving exact character offsets against raw_text so every stored row
satisfies: raw_text[start_char:end_char] == quote.
"""
from __future__ import annotations

import dataclasses
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eligibility.sections import ClauseSpan, parse_eligibility_sections
from eligibility.table import build_eligibility_row

READER_VERSION = "like_you_rules_reader/1.3.0"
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

# Avoid literal em-dash bytes in source while still matching Unicode dashes in CT.gov text.
_DASH_ALT = "-|\u2013|\u2014"

# Order matters: longer / multi-word / spaced operators must appear before single "<" / ">" / "=".
_OP_PAT = (
    r"(?:\\?>\s*or\s*=(?:\s+to\b)?|\\?<\s*or\s*=(?:\s+to\b)?|\\?>\s*/\s*=|\\?<\s*/\s*=|"
    r"\\?>\s*=|\\?<\s*=|≤|≥|\\?<|\\?>|=|"
    r"equal\s+to\s+or\s+greater\s+than|equal\s+or\s+greater\s+than|greater\s+than\s+or\s+equal\s+to|"
    r"more\s+than\s+or\s+equal\s+to|"
    r"equal\s+to\s+or\s+less\s+than|equal\s+or\s+less\s+than|less\s+than\s+or\s+equal\s+to|"
    r"no\s+more\s+than|not\s+more\s+than|not\s+exceeding|no\s+older\s+than|not\s+older\s+than|"
    r"at\s+most|up\s+to|"
    r"no\s+less\s+than|not\s+less\s+than|not\s+younger\s+than|at\s+least|"
    r"less\s+than|fewer\s+than|lower\s+than|younger\s+than|below|under|"
    r"greater\s+than|more\s+than|higher\s+than|older\s+than|above|over|exceeding)"
)
_POST_OP_PAT = (
    r"(?:or\s+(?:lower|less|below|younger|under)|"
    r"or\s+(?:higher|greater|more|above|older|over)|"
    r"and\s+(?:lower|less|below|younger|under)|"
    r"and\s+(?:higher|greater|more|above|older|over))"
)

_NEG_STEM_IN_INCLUSION_RE = re.compile(
    r"^\s*(?:(?:\*(?!\*)|[-\+\u2022\u25e6\u25aa\u25b8\u2023\u2013\u2014]|\([0-9a-zA-Z]{1,4}\)|[0-9a-zA-Z]{1,3}[.)])\s+)?"
    r"(?:(?:who|that|and|with)\s+)?"
    r"(?:(?:all\s+)?(?:participants?|patients?|subjects?|individuals?|adults?|women|men)\s+)?"
    r"(?:(?:must|may|shall|should|can)\s+not\s+(?:have|be|exhibit|present\s+with)\b|"
    r"cannot\s+(?:have|be)\b|"
    r"(?:have|has)\s+no\s+(?:history\s+of|evidence\s+of|prior|previous|known|active|current|documented)?\b|"
    r"no\s+(?:history\s+of|evidence\s+of|prior|previous|known|active|current|documented|clinical|concurrent|planned)\b|"
    r"absence\s+of\b|free\s+(?:of|from)\b|without\b)",
    re.IGNORECASE,
)

_CLAUSE_EXPLICIT_EXCL_RE = re.compile(
    r"\b(?:is\s+excluded|are\s+excluded|will\s+be\s+excluded|are\s+ineligible|is\s+ineligible|"
    r"not\s+eligible|excluded\s+if|must\s+not\b|may\s+not\b|cannot\b)\b",
    re.IGNORECASE,
)

_DONOR_HEADER_RE = re.compile(r"\bdonor\s+(?:organ\s+)?(?:selection\s+|eligibility\s+)?criteria\b", re.IGNORECASE)
_NON_ELIG_SECTION_RE = re.compile(
    r"^\s*(?:\d+[.)]\s*)?(?:monitoring|essential\s+medications?|follow[- ]?up\s+schedule|study\s+visits?)\s*:?\s*$",
    re.IGNORECASE,
)

_NUMBER_WORDS: dict[str, float] = {
    "one": 1.0,
    "two": 2.0,
    "three": 3.0,
    "four": 4.0,
    "five": 5.0,
    "six": 6.0,
    "seven": 7.0,
    "eight": 8.0,
    "nine": 9.0,
    "ten": 10.0,
    "twelve": 12.0,
    "eighteen": 18.0,
}

_TIME_UNIT_PAT = r"(?:years?|yrs?|months?|mos?|mths?|weeks?|wks?|days?|hours?|hrs?)"
_TIME_NUM_PAT = r"(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|twelve)"

_TIME_WINDOW_RE = re.compile(
    rf"(?:"
    rf"(?:within|in|during)\s+(?:the\s+)?(?:last|past|prior|preceding|previous|next|upcoming)?\s*"
    rf"(?:(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>|at\s+least|at\s+most|no\s+more\s+than|less\s+than|more\s+than|longer\s+than)\s*)?"
    rf"(?:[a-z]+\s*\(\s*)?(?P<v1>{_TIME_NUM_PAT})\s*\)?\s*(?:-\s*)?(?:calendar\s+|consecutive\s+)?(?P<u1>{_TIME_UNIT_PAT})\b|"
    rf"(?:for\s+)?(?:at\s+least|minimum\s+of|more\s+than|greater\s+than|longer\s+than|less\s+than|fewer\s+than|up\s+to|\\?>=|\\?<=|≥|≤|\\?>|\\?<)\s*"
    rf"(?:[a-z]+\s*\(\s*)?(?P<v2>{_TIME_NUM_PAT})\s*\)?\s*(?:-\s*)?(?:calendar\s+|consecutive\s+)?(?P<u2>{_TIME_UNIT_PAT})\b|"
    rf"(?:last|past|prior|preceding|previous|next|over\s+the\s+past|over\s+the\s+next|for\s+(?:the\s+)?(?:past|last|prior|preceding|next))\s+"
    rf"(?:(?:[a-z]+\s*\(\s*)?(?P<v3>{_TIME_NUM_PAT})\s*\)?\s*)?(?:-\s*)?(?:calendar\s+|consecutive\s+)?(?P<u3>{_TIME_UNIT_PAT})\b|"
    rf"(?:within|during)\s+(?:the\s+)?(?:a|an|past|last|prior|previous|next)\s+(?P<u6>year|month|week|day)\b|"
    rf"(?P<v4>\d+(?:\.\d+)?)\s*(?:-\s*)?(?:calendar\s+|consecutive\s+)?(?P<u4>{_TIME_UNIT_PAT})\s+(?:prior\s+to|before|preceding|of\s+stable|stable|washout|run[- ]?in|without|after\s+discharge)\b|"
    rf"\bfor\s+(?P<v5>{_TIME_NUM_PAT})\s*(?:-\s*)?(?:calendar\s+|consecutive\s+)?(?P<u5>months?|mos?|mths?|weeks?|wks?|days?|hours?|hrs?)\b"
    rf")",
    re.IGNORECASE,
)

_PROGNOSIS_CONTEXT_RE = re.compile(
    r"\b(?:life[- ]?expectancy|expected\s+survival|limit\s+survival|compromise\s+survival|"
    r"predicted\s+survival|prognosis|death\s+in\b|survival\s+without|survival\s+less\s+than|"
    r"expected\s+to\s+die|expected\s+termination|survive\s+less|survive\s+at\s+least|"
    r"remaining\s+life|mortality\s+within|end[- ]of[- ]life)\b",
    re.IGNORECASE,
)

_AGE_WINDOW_GUARD_RE = re.compile(
    r"(?:^\s*(?:of\s+age|old|or\s+older|or\s+younger|or\s+above|or\s+below|and\s+older|and\s+younger|without\s+upper\s+limit|yo\b|y/o\b)\b|"
    r"\b(?:aged?|years?\s+of\s+age|years?\s+old|older\s+than|younger\s+than|under\s+age|over\s+age|"
    r"age\s*(?:is|of|:|=|\\?>|\\?<|>=|<=|≥|≤))\s*$|"
    r"\b(?:gestational\s+age|legal\s+age|schooling|education|sleep|ross\s+vs|for\s+patients\s*\\?<=)\b)",
    re.IGNORECASE,
)

_PRIOR_HISTORY_RE = re.compile(
    r"\b(?:history\s+of|prior\s+|previous\s+|documented\s+prior|in\s+the\s+past|"
    r"within\s+(?:the\s+)?(?:last|past|prior|preceding)\s+\d+)\b",
    re.IGNORECASE,
)
_IF_NOT_ON_RE = re.compile(
    r"\b(?:if\s+(?:not\s+on|not\s+taking|on|receiving|taking|treated|without|patient\s+is|participant\s+is|subjects?\s+(?:is|are)|in\s+sinus|in\s+af|with\s+atrial)|"
    r"(?<!days\s)(?<!weeks\s)(?<!months\s)(?<!hours\s)(?:allowed|permitted|eligible)\s+if\b|"
    r"(?:that\s+was\s+)?not\s+due\s+to\s+acute\s+kidney\s+injury\s+that\s+resolved|"
    r"for\s+(?:patients?|participants?|subjects?)\s+(?:with|without|on|not\s+on|who)|"
    r"in\s+(?:patients?|participants?|subjects?)\s+(?:with|without|on|not\s+on|receiving|taking)|"
    r"unless\b|except\b|in\s+the\s+setting\s+of\b|"
    r"part\s+[1-9a-z]|cohort\s+[1-9a-z]|arm\s+[1-9a-z]|group\s+[1-9a-z])\b",
    re.IGNORECASE,
)

_NON_RESP_COND_RE = re.compile(
    r"(?:who\s+are\s+|and\s+(?:are\s+)?|that\s+is\s+)?(?:non[- ]?responsive|unresponsive|refractory)\s+to\s+"
    r"(?:diuretic|management|medical|therapy|treatment)[^.;\r\n]{0,60}",
    re.IGNORECASE,
)
_ON_DIALYSIS_FOR_BEFORE_RE = re.compile(
    r"\breceiving\s+(?:chronic\s+)?(?:hemo)?dialysis(?:\s+therapy)?\s+for\b",
    re.IGNORECASE,
)
_ON_DIALYSIS_AFTER_RE = re.compile(
    r"\bon\s+(?:chronic\s+)?(?:renal\s+)?dialysis\b",
    re.IGNORECASE,
)
_COMPOUND_OTHER_MEASURE_RE = re.compile(
    r"\b(?:creatinine|cr\b|scr\b|egfr|gfr|crcl|potassium|k\+|s-k|sodium|na\+?|bun\b|urea|"
    r"alt\b|ast\b|bilirubin|hemoglobin|hgb|platelets?|wbc|bmi|weight|"
    r"sbp|dbp|blood\s+pressure|\bbp\b|heart\s+rate|\bhr\b|qrs|qtc|lvef|ejection\s+fraction|\bef\b|"
    r"nt-?probnp|bnp|troponin|nyha|age)\b"
    r".{0,55}?(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>|=|\bless\s+than\b|\bgreater\s+than\b|\bmore\s+than\b|\babove\b|\bbelow\b)\s*\d",
    re.IGNORECASE,
)
_SUBSTUDY_HEADER_RE = re.compile(r"\bsub[- ]?study\b", re.IGNORECASE)
_ALT_PATHWAY_RE = re.compile(
    r"\b(?:cohort|group|pathway|stratum)\s+[1-9a-c]\b|\b(?:hfref|hfpef)\b|"
    r"1\)\s*[^\r\n]*?\bor\s+2\)|(?:;|\s)\bor\s*$|^\s*(?:(?:\*|[-+•]|\d+[.)])\s*)?or\b|"
    r"(?:lvef|ejection\s+fraction|\bef\b)[^\r\n.;]{0,55}\bor\b[^\r\n.;]{0,55}(?:lvef|ejection\s+fraction|\bef\b|\\?<|\\?>|≤|≥)",
    re.IGNORECASE,
)

# Longest-first verbatim renal unit pattern (captures sponsor typos without rewriting them).
_RENAL_UNIT_PAT = (
    r"(?:millilit(?:er|re)s?\s+per\s+minute\s+per\s+1\.7[23]\s+meter\s+square\s*\(\s*m[lL]\s*/\s*min\s*/\s*1\.73\s*m\\?\^?2\s*\)|"
    r"millilit(?:er|re)s?\s*(?:\([^)\r\n]{1,12}\))?\s*(?:/|\s+per\s+)\s*(?:minutes?|min)\s*(?:\([^)\r\n]{1,12}\)|\[[^\]\r\n]{1,12}\])?(?:\s*(?:/|\s+per\s+)\s*1\.732?\s*(?:square\s*meters?(?:\s*\([^)\r\n]{1,10}\))?|meters?(?:\s*\([^)\r\n]{1,10}\))?\s*(?:\\?\^?2|²)|m(?:\\?\^?2|²)))?|"
    r"(?:m[lL]|mg)\s*/+\s*(?:minute|min)\s*(?:/|\s+per\s+)\s*1\.732?\s*(?:square\s*meters?|m(?:\\?\^?2|²))|"
    r"(?:m[lL]|mg)\s*/+\s*(?:minute|min)\s*/\s*1\.732?\\?\^?2|"
    r"ml[•·.]min-1\s*/\s*1\.73\s*m(?:\\?\^?2|²)|"
    r"m[lL]\s*/\s*1\.73\s*m(?:\\?\^?2|²)|"
    r"m[lL]\s*/+\s*(?:minute|min)\s*/\s*m(?:\\?\^?2|²)|"
    r"m[lL]\s*/\s*kg\\?\*\s*min|"
    r"m[lL]\s*(?:/+|\s+per\s+)\s*(?:minutes?|min)|"
    r"ml[•·.]min-1|"
    r"cc\s*/\s*(?:hr|hour|min|minute)|"
    r"m[lL]\b)"
)
_POTASSIUM_UNIT_PAT = (
    r"(?:mmol\s*/\s*l(?:\s*\(\s*meq\s*/\s*l\s*\))?|"
    r"milliequivalents?\s*(?:\(\s*meq\s*\))?\s*/\s*dl|"
    r"meq\s*/\s*dl|"
    r"meq\s*/\s*l)"
)

_EGFR_LABEL_RE = re.compile(
    r"\b(?:e-?gfr|estimated\s+glomerular\s+filtration\s+rate|estimated\s+gfr|mdrd|ckd[- ]?epi|"
    r"glomerular\s+filtration\s+rate|\bgfr\b)\b",
    re.IGNORECASE,
)
_CRCL_LABEL_RE = re.compile(
    r"\b(?:crcl|cr\.?\s*cl\.?|creatinine\s+clearance|cockcroft[- ]?gault)\b",
    re.IGNORECASE,
)
_EGFR_DEFINING_HINT_RE = re.compile(r"\b(?:mdrd|ckd[- ]?epi)\b|1\.73\s*m", re.IGNORECASE)
_MDRD_FORMULA_RE = re.compile(r"^\s*=\s*175\s*(?:[x*•·]|\\?\*|times)\s*\(?s?cr\b|140\s*[-]\s*age", re.IGNORECASE)

_POTASSIUM_LABEL_RE = re.compile(
    r"\b(?:serum\s+|plasma\s+|blood\s+|venous\s+|local\s+)?(?:potassium|hyperkal(?:a)?emia|hypokal(?:a)?emia|"
    r"lab[- ]?k|s[- ]?k|k\s*\+(?!\s*[a-z]))\b",
    re.IGNORECASE,
)
_DRUG_SALT_CONTEXT_RE = re.compile(
    r"\b(?:losartan|potassium\s+(?:chloride|citrate|bicarbonate|gluconate|sparing|supplements?|binders?|binding|intake|diet)|"
    r"tablets?|capsules?|oral\s+potassium)\b",
    re.IGNORECASE,
)

_LVEF_LABEL_RE = re.compile(
    r"\b(?:lvef|left\s+ventricular\s+ejection\s+fraction|ejection\s+fraction|\bef\b|hfpef)\b",
    re.IGNORECASE,
)
_LVEF_NON_VALUE_RE = re.compile(
    r"\b(?:increase|decrease|change|drop|decline|reduction|improvement|delta|gain|loss|differ(?:ence)?)"
    r"\s+(?:in\s+)?(?:lvef|left\s+ventricular\s+ejection\s+fraction|ejection\s+fraction|\bef\b)"
    r"|\b(?:by|of)\s*(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>)?\s*\d+(?:\.\d+)?\s*%\s*(?:or\s+more\s+)?(?:increase|decrease|drop|decline|reduction|change)",
    re.IGNORECASE,
)
_LVEF_REDUCED_EVENT_RE = re.compile(
    r"\bcould\s+have\s+reduced\s+the\s+(?:left\s+ventricular\s+)?(?:ejection\s+fraction|lvef|ef)\b",
    re.IGNORECASE,
)

_SBP_LABEL_RE = re.compile(
    r"\b(?:systolic\s+blood\s+pressure|blood\s+systolic\s+pressure|systolic\s+bp|systolic\s+pressure|\bsbp\b|\bsystole\b)\b",
    re.IGNORECASE,
)
_DBP_LABEL_RE = re.compile(
    r"\b(?:diastolic\s+blood\s+pressure|blood\s+diastolic\s+pressure|diastolic\s+bp|diastolic\s+pressure|\bdbp\b|\bdiastole\b)\b",
    re.IGNORECASE,
)
_BP_SLASH_RE = re.compile(
    rf"(?P<op>{_OP_PAT})?\s*(?P<sbp>\d{{2,3}})\s*/\s*(?P<op2>{_OP_PAT})?\s*(?P<dbp>\d{{2,3}})\s*(?P<unit>mm\s*hg|mmhg|millimeters?\s+of\s+mercury)?\b",
    re.IGNORECASE,
)
_BP_CONTEXT_RE = re.compile(
    r"\b(?:blood\s+pressure|\bbp\b|\bsbp\b|\bdbp\b|hypotension|hypertension|htn|systolic|diastolic)\b",
    re.IGNORECASE,
)
_PRESSURE_FALSE_POS_RE = re.compile(
    r"\b(?:pasp|rvsp|pa\s+systolic|pulmonary\s+artery|pulmonary\s+systolic|pcwp|wedge\s+pressure|cvp|rap|jvp|map\b|mean\s+arterial|airway\s+pressure|pap\b)\b",
    re.IGNORECASE,
)

_LANG_NAMES = (
    r"english|spanish|french|german|dutch|chinese|mandarin|cantonese|japanese|"
    r"korean|italian|portuguese|arabic|russian|hindi|polish|swedish|danish|"
    r"norwegian|finnish|greek|turkish|hebrew|vietnamese|tagalog"
)
_LANG_FALLBACK_RE = re.compile(
    rf"\b(?:(?:non[- ])?(?:{_LANG_NAMES})\s+(?:speaking|language|proficiency|restriction|barrier)|"
    rf"(?:speak|speaks|speaking|read|reads|reading|write|writes|writing|understand|understands|comprehend|comprehends|fluent|proficient)\b[^\r\n.;]{{0,45}}\b(?:{_LANG_NAMES})\b|"
    rf"\b(?:{_LANG_NAMES})\b[^\r\n.;]{{0,25}}\b(?:language|proficiency|literacy|fluency)\b|"
    rf"\b(?:illiterate|literacy\s+(?:limitations?|barrier|level)|(?:,\s*|\band\s+)literacy\b))",
    re.IGNORECASE,
)


def _norm_op(raw_op: str | None) -> str | None:
    """Normalize raw/markdown-escaped/spaced comparator tokens to canonical ASCII symbols."""
    if not raw_op:
        return None
    cleaned = raw_op.strip().lower().replace("\\", "")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if cleaned in (
        "<=",
        "< =",
        "< or =",
        "< or = to",
        "</=",
        "< / =",
        "≤",
        "less than or equal to",
        "equal to or less than",
        "equal or less than",
        "no more than",
        "not more than",
        "not exceeding",
        "no older than",
        "not older than",
        "at most",
        "up to",
        "or lower",
        "or less",
        "or below",
        "or younger",
        "or under",
        "and lower",
        "and less",
        "and below",
    ):
        return "<="
    if cleaned in (
        ">=",
        "> =",
        "> or =",
        "> or = to",
        ">/=",
        "> / =",
        "≥",
        "greater than or equal to",
        "more than or equal to",
        "equal to or greater than",
        "equal or greater than",
        "no less than",
        "not less than",
        "not younger than",
        "at least",
        "or higher",
        "or greater",
        "or more",
        "or above",
        "or older",
        "or over",
        "and higher",
        "and greater",
        "and more",
        "and above",
        "and older",
        "and over",
    ):
        return ">="
    if cleaned in ("<", "less than", "fewer than", "lower than", "younger than", "below", "under"):
        return "<"
    if cleaned in (">", "greater than", "more than", "higher than", "older than", "above", "over", "exceeding"):
        return ">"
    if cleaned == "=":
        return "="
    return None


def _parse_num_word(tok: str) -> float | None:
    tl = tok.strip().lower()
    if tl in _NUMBER_WORDS:
        return _NUMBER_WORDS[tl]
    try:
        return float(tl)
    except ValueError:
        return None


def _clause_side(clause: ClauseSpan) -> str:
    """Determine whether a clause states a must_have or must_not_have rule."""
    if clause.section_kind == "exclusion":
        return "must_not_have"
    if clause.section_kind == "inclusion":
        if _NEG_STEM_IN_INCLUSION_RE.search(clause.verbatim_text):
            return "must_not_have"
        return "must_have"
    if _CLAUSE_EXPLICIT_EXCL_RE.search(clause.verbatim_text):
        return "must_not_have"
    return "must_have"


def _extract_time_window_text(text: str) -> str | None:
    """Extract first concise non-prognosis time-window phrase from a clause."""
    for m in _TIME_WINDOW_RE.finditer(text):
        before = text[max(0, m.start() - 45) : m.start()]
        after = text[m.end() : min(len(text), m.end() + 35)]
        if _PROGNOSIS_CONTEXT_RE.search(before) or _PROGNOSIS_CONTEXT_RE.search(after):
            continue
        if _AGE_WINDOW_GUARD_RE.search(after) or _AGE_WINDOW_GUARD_RE.search(before):
            continue
        return re.sub(r"\s+", " ", m.group(0).strip())
    return None


def _canonical_renal_unit(unit_in_quote: str | None) -> str | None:
    """Map verbatim renal unit text to canonical label without assuming missing 1.73 m2."""
    if not unit_in_quote:
        return None
    ul = unit_in_quote.lower().replace("\\", "")
    if "1.732" in ul:
        return "mL/min/1.732m2"
    if "1.73" in ul:
        if ul.strip().startswith("mg"):
            return "mg/min/1.73m2"
        return "mL/min/1.73m2"
    if "m2" in ul or "m^2" in ul or "m²" in ul:
        return "mL/min/m2"
    if "kg" in ul:
        return "mL/kg*min"
    if "cc" in ul and ("hr" in ul or "hour" in ul):
        return "cc/hr"
    if "cc" in ul:
        return "cc/min"
    if "min" in ul:
        return "mL/min"
    if ul.strip() == "ml":
        return "mL"
    return unit_in_quote.strip()


def _canonical_potassium_unit(unit_in_quote: str | None) -> str | None:
    """Map verbatim potassium unit text without rewriting mEq/dL sponsor typos to mmol/L."""
    if not unit_in_quote:
        return None
    ul = unit_in_quote.lower()
    if "dl" in ul:
        return "mEq/dL"
    if "mmol" in ul:
        return "mmol/L"
    if "meq" in ul:
        return "mEq/L"
    return unit_in_quote.strip()


def _is_alternative_pathway(
    clause: ClauseSpan,
    text: str,
    side: str,
    is_cond: bool,
    *,
    follows_or_clause: bool = False,
) -> bool:
    """Return True only when an unconditional must_have rule is an explicit OR/cohort alternative."""
    if side != "must_have" or is_cond:
        return False
    if clause.cohort_label is not None or follows_or_clause:
        return True
    return bool(_ALT_PATHWAY_RE.search(text))


def _is_compound_and_exclusion(text: str, local_start: int, local_end: int) -> tuple[bool, str | None]:
    """Detect binary cross-measure AND exclusions (NOT (A AND B) cannot be evaluated from A alone)."""
    sanitized = re.sub(r"\band\s*/\s*or\b", " OR ", text, flags=re.IGNORECASE)
    pos = 0
    for seg in re.split(r"(;|(?<!\d)\.(?!\d)|\r|\n|\bor\b)", sanitized, flags=re.IGNORECASE):
        seg_end = pos + len(seg)
        if pos <= local_start < seg_end or pos < local_end <= seg_end:
            if not re.search(r"\band\b", seg, re.IGNORECASE):
                return False, None
            # Skip prose serial lists ("exclude A, B, C and D") where items are independent exclusions.
            if seg.count(",") >= 2:
                return False, None
            parts = re.split(r"\band\b", seg, flags=re.IGNORECASE)
            matched_parts = [p for p in parts if _COMPOUND_OTHER_MEASURE_RE.search(p)]
            if len(matched_parts) >= 2:
                return True, "compound AND exclusion requiring additional criterion"
            return False, None
        pos = seg_end
    return False, None


def _is_conditional_clause(
    text: str,
    local_start: int,
    local_end: int,
    *,
    side: str = "must_have",
    section_header: str | None = None,
) -> tuple[bool, str | None]:
    """Detect whether a specific comparison is conditional on another criterion, subgroup, or history."""
    if section_header and _SUBSTUDY_HEADER_RE.search(section_header):
        return True, f"specific to substudy: {section_header.strip()[:70]}"
    if side == "must_not_have" and section_header and re.search(r"\bfor\s+(?:hfref|hfpef)\b", section_header, re.IGNORECASE):
        return True, f"specific to cohort: {section_header.strip()[:70]}"

    prefix = text[:local_start]
    after = text[local_end : min(len(text), local_end + 110)]
    before = text[max(0, local_start - 80) : local_start]

    if re.search(r"^\s*(?:,\s*)?if\s+not\s+on\b", after, re.IGNORECASE):
        m = re.search(r"if\s+not\s+on[^,.;]{0,70}", after, re.IGNORECASE)
        return True, m.group(0).strip() if m else "conditional medication rule"
    if re.search(r"\birrespective\s+of\b", after, re.IGNORECASE):
        return False, None

    # Diuretic non-response / refractory-to-management qualifiers (Part 1b & 1c).
    m_nr = _NON_RESP_COND_RE.search(text[max(0, local_start - 30) : min(len(text), local_end + 130)])
    if m_nr:
        return True, re.sub(r"\s+", " ", m_nr.group(0).strip())

    # Dialysis-for-threshold phrasing before the match (NCT02901314, NCT03657459).
    if _ON_DIALYSIS_FOR_BEFORE_RE.search(before):
        return True, "applies to patients receiving chronic hemodialysis therapy"

    # Non-OR "on dialysis" immediately attached to the threshold (NCT04252287),
    # while leaving "eGFR < 15 or on dialysis" unconditional.
    tail_short = re.split(r"[.;\r\n]", after, maxsplit=1)[0]
    m_od = _ON_DIALYSIS_AFTER_RE.search(tail_short)
    if m_od and not re.search(r"\bor\b", tail_short[: m_od.start()], re.IGNORECASE):
        return True, "applies only to patients on dialysis"

    # Study-part, non-patient interview cohort, and disease/biomarker subgroup headers.
    if re.search(r"\b(?:for\s+)?(?:subjects?|patients?|participants?)\s+in\s+parts?\s+[a-z0-9]\b", prefix, re.IGNORECASE) or re.search(r"\(\s*parts?\s+[a-z0-9][^)]{0,30}\)", text, re.IGNORECASE):
        return True, "applies to a specific study part"
    if re.search(r"^\s*(?:(?:\*|[-+•]|\d+[.)])\s*)?(?:clinicians?|administrators?|surrogate/family|caregivers?)\b", prefix, re.IGNORECASE):
        return True, "non-patient clinician or caregiver interview cohort"
    if re.search(r"^\s*(?:(?:\*|[-+•]|\d+[.)])\s*)?(?:for\s+)?(?:patients?|participants?|subjects?)\s+with\b[^:\r\n]{1,75}:", prefix, re.IGNORECASE):
        return True, "subgroup-specific criterion"
    if re.search(r"^\s*(?:(?:\*|[-+•]|\d+[.)])\s*)?for\s+(?:pneumonia|copd|complicated\s+urinary|other\s+infection|hypertensive\s+urgency|hf\s+subjects)\s*:", prefix, re.IGNORECASE):
        return True, "subgroup-specific criterion"
    if re.search(r"\bfor\s+(?:patients?|participants?|subjects?)\s+with\b[^.;\r\n]{0,65},\s*(?:this\s+regimen|treatment\s+with|stable\s+dose)", text, re.IGNORECASE):
        return True, "medication regimen requirement for subgroup"
    if re.search(r"\b(?:in|for)\s+(?:patients?|participants?|subjects?)\s+with\s*$", before, re.IGNORECASE):
        return True, "subgroup-specific threshold"
    if re.search(r"\bfor\s+both\b[^;\r\n]{0,35}$", before, re.IGNORECASE):
        return True, "threshold reference for biomarker correction"
    if re.search(r"\bif\s+pcwp\b", after, re.IGNORECASE):
        return True, "conditional on PCWP level"

    if re.search(
        r"\b(?:unless|even\s+if|(?:will\s+be|are|is)\s+eligible\s+if|concomitant\s+use\s+of\s+[\w\-]+\s+in\s+(?:patients?|participants?|subjects?)\s+with)\b",
        before,
        re.IGNORECASE,
    ):
        return True, "conditional exception or medication clause"
    if re.search(r"(?<!excluded\s)(?<!ineligible\s)\bif\s+(?:the\s+)?(?:screening\s+|baseline\s+)?(?:(?:systolic\s+blood\s+pressure|sbp|dbp|blood\s+pressure|bp)\s+(?:is\s+(?:between\s+)?)?)?$", text[max(0, local_start - 55) : local_start], re.IGNORECASE):
        return True, "conditional threshold clause"
    if _PRIOR_HISTORY_RE.search(before):
        if re.search(r"\b(?:prior|previous|history\s+of)\b", before, re.IGNORECASE):
            m = re.search(r"(?:prior|previous|history\s+of)[^,.;]{0,55}", before, re.IGNORECASE)
            return True, m.group(0).strip() if m else "prior history criterion"
    tail_clause = re.split(r"(?:;|(?<!\d)\.(?!\d))|(?:\bor\b\s*(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>|\d))", after, maxsplit=1)[0]
    m_after = _IF_NOT_ON_RE.search(tail_clause)
    if m_after:
        return True, m_after.group(0).strip()

    if side == "must_have":
        if re.search(r"\bat\s+least\s+one\s+of\s+the\s+following\b", prefix, re.IGNORECASE):
            return True, "alternative criterion in at-least-one list"
        if re.search(r"\(\s*[12]\s*\)", prefix) and re.search(r"\(\s*1\s*\)\s*[^;\r\n]*?\bor\s*\(\s*2\s*\)", text, re.IGNORECASE):
            return True, "alternative OR inclusion branch"
        if re.search(r",?\s*\bor\s+(?:hf\s+decompensation|heart\s+failure\s+hospitalization|hospitalization\s+for|nt-?probnp|bnp|documented\s+history)\b", after, re.IGNORECASE):
            return True, "alternative OR inclusion branch"

    if side == "must_not_have":
        is_cmp, cmp_note = _is_compound_and_exclusion(text, local_start, local_end)
        if is_cmp:
            return True, cmp_note

    if re.search(r"\b(?:e\.g\.|such\s+as|for\s+example)\s*$", before, re.IGNORECASE):
        return True, "example"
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
    unit_in_quote: str | None,
    side: str,
    is_conditional_or_alternative: bool,
    is_alternative_pathway: bool = False,
    condition_note: str | None,
    time_window: str | None,
    reader: str,
    date_read: str,
) -> dict[str, Any]:
    """Construct a rule row and enforce the exact character-slice quote invariant."""
    quote = raw_text[start_char:end_char]
    if not quote or raw_text[start_char:end_char] != quote:
        raise ValueError(f"{nct_id}: quote slice mismatch [{start_char}:{end_char}]")
    if unit_in_quote is not None and unit_in_quote not in quote:
        raise ValueError(f"{nct_id}: unit_in_quote {unit_in_quote!r} not in quote {quote!r}")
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
        "unit_in_quote": unit_in_quote,
        "side": side,
        "is_conditional_or_alternative": is_conditional_or_alternative,
        "is_alternative_pathway": is_alternative_pathway,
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
    allow_decimal_percent: bool = False,
    reject_mdrd_formula: bool = False,
) -> list[dict[str, Any]]:
    """Scan immediately after a measure label for numeric comparisons or ranges."""
    window_end = min(len(text), label_end + 170)
    tail = text[label_end:window_end]
    # Stop before another lab/vital keyword so chained scanning never crosses into heart rate, BNP, creatinine, DBP, etc.
    stop_m = re.search(
        r"[;\r\n]|(?:\band\s*/\s*or\b|\band\b|\bor\b|,)\s*(?:in\s+)?(?:a\s+|the\s+)?(?:(?:mean|sitting|supine|standing|ambulatory|office|clinic|resting)\s+){0,3}"
        r"(?:potassium|k\+|sodium|hemoglobin|hgb|platelets?|alt\b|ast\b|bilirubin|crcl|creatinine\s+clearance|creatinine\b|"
        r"egfr|lvef|nyha|nt-?probnp|bnp|sbp|dbp|bmi|systolic|diastolic|heart\s+rate|\bhr\b|pulse|bpm|"
        r"beats\s+per\s+minute|serum\s+creatinine|bun\b|qtc|temperature|respiratory\s+rate)",
        tail,
        re.IGNORECASE,
    )
    if stop_m:
        tail = tail[: stop_m.start()]

    if reject_mdrd_formula and _MDRD_FORMULA_RE.search(tail[:60]):
        return []

    found: list[dict[str, Any]] = []

    # 1. Explicit dual-operator range: ">= 25 and <= 60", ">= 20% and < 50%", "> 15 but < 60 mL/min/1.73m2".
    dual_re = re.compile(
        r"^(?:[^0-9<>≤≥\-]{0,55}?)"
        rf"(?P<op1>{_OP_PAT})\s*(?P<lo>\d+(?:\.\d+)?)\s*(?P<u1>{unit_pat})?\s*"
        rf"(?:and|but|to|through)\s*(?P<op2>{_OP_PAT})\s*(?P<hi>\d+(?:\.\d+)?)\s*(?P<u2>{unit_pat})?",
        re.IGNORECASE,
    )
    dm = dual_re.search(tail)
    if dm:
        lo_v = float(dm.group("lo"))
        hi_v = float(dm.group("hi"))
        op1 = _norm_op(dm.group("op1"))
        op2 = _norm_op(dm.group("op2"))
        u1 = dm.group("u1").strip() if dm.group("u1") else None
        u2 = dm.group("u2").strip() if dm.group("u2") else None
        shared_u = u2 or u1
        if allow_decimal_percent and 0.05 <= lo_v < 1.0:
            lo_v = round(lo_v * 100.0, 2)
        if allow_decimal_percent and 0.05 <= hi_v < 1.0:
            hi_v = round(hi_v * 100.0, 2)
        if op1 and op2 and min_val <= lo_v <= max_val and min_val <= hi_v <= max_val:
            return [
                {"comparison": op1, "limit": lo_v, "limit_high": None, "unit_in_quote": u1 or shared_u, "local_start": label_end + dm.start("op1"), "local_end": label_end + (dm.end("u1") if u1 else dm.end("lo"))},
                {"comparison": op2, "limit": hi_v, "limit_high": None, "unit_in_quote": u2 or shared_u, "local_start": label_end + dm.start("op2"), "local_end": label_end + (dm.end("u2") if u2 else dm.end("hi"))},
            ]

    # 2. Explicit inclusive range: "between 30 and 60", "4.0-5.5 mmol/L", "30 to 60".
    range_re = re.compile(
        r"^(?:[^0-9<>≤≥\-]{0,55}?)"
        r"(?:between\s+|of\s+|is\s+|:|\s|\(|,)*"
        r"(?P<lo>\d+(?:\.\d+)?)\s*(?P<u1>" + unit_pat + r")?\s*"
        r"(?:to|through|and|" + _DASH_ALT + r")\s*"
        r"(?P<hi_op>\\?<\s*=|\\?<|<|<=|≤)?\s*(?P<hi>\d+(?:\.\d+)?)\s*(?P<unit>" + unit_pat + r")?",
        re.IGNORECASE,
    )
    rm = range_re.search(tail)
    if rm and not re.search(r"%\s*(?:decline|drop|change|reduction)", tail[rm.end() : rm.end() + 20], re.IGNORECASE):
        lo = float(rm.group("lo"))
        hi = float(rm.group("hi"))
        u_rng = (rm.group("unit") or rm.group("u1") or "").strip() or None
        u_lo = (rm.group("u1") or "").strip() or u_rng
        if allow_decimal_percent and 0.05 <= lo < 1.0 and 0.05 <= hi < 1.0:
            lo = round(lo * 100.0, 2)
            hi = round(hi * 100.0, 2)
        if min_val <= lo <= max_val and min_val <= hi <= max_val and lo <= hi:
            after_hi = tail[rm.end() : rm.end() + 22]
            if not re.match(r"^\s*(?:days?|weeks?|wks?|months?|mos?|years?|yrs?|hours?|hrs?|minutes?|min\b|mg/dl|g/dl|pg/ml|kg/m|bpm|beats)", after_hi, re.IGNORECASE):
                hi_op = _norm_op(rm.group("hi_op"))
                if hi_op == "<":
                    return [
                        {"comparison": ">=", "limit": lo, "limit_high": None, "unit_in_quote": u_lo, "local_start": label_end + rm.start(), "local_end": label_end + rm.end("lo")},
                        {"comparison": "<", "limit": hi, "limit_high": None, "unit_in_quote": u_rng, "local_start": label_end + rm.start("hi_op"), "local_end": label_end + rm.end()},
                    ]
                found.append({
                    "comparison": "between",
                    "limit": lo,
                    "limit_high": hi,
                    "unit_in_quote": u_rng,
                    "local_start": label_end + rm.start(),
                    "local_end": label_end + rm.end(),
                })
                return found

    # 3. Single comparison(s), optionally chained with "or" / "and".
    single_re = re.compile(
        rf"(?P<op>{_OP_PAT})\s*(?P<val>\d+(?:\.\d+)?)\s*(?:(?P<unit>{unit_pat}))?(?:\s*(?P<post_op>{_POST_OP_PAT}))?"
        rf"|(?P<val2>\d+(?:\.\d+)?)\s*(?:(?P<unit2>{unit_pat}))?\s*(?P<post_op2>{_POST_OP_PAT})",
        re.IGNORECASE,
    )
    # Strip parenthetical text only if it does NOT contain a comparator + number (so "(>=50%)" and "(40% or higher)" stay visible!).
    prefix_skip = re.match(
        r"^(?:\s*\((?!\s*(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>|\d+(?:\.\d+)?\s*%))[^)\r\n]{1,50}\)|\s*\[[^\]\r\n]{1,15}\])*"
        r"(?:\s*(?:of|is|was|level|value|at\s+screening|at\s+baseline|by\s+ckd[- ]?epi|by\s+mdrd|:|\(|,))*",
        tail,
        re.IGNORECASE,
    )
    start_offset = prefix_skip.end() if prefix_skip else 0
    scan_segment = tail[start_offset:]
    for idx, sm in enumerate(single_re.finditer(scan_segment)):
        if not found and sm.start() > 50:
            break
        if found and not allow_chained_or:
            break
        if found:
            between_prev = scan_segment[found[-1]["local_end"] - label_end - start_offset : sm.start()]
            if not re.search(r"\b(?:or|and)\b", between_prev, re.IGNORECASE):
                break
            after_unit = scan_segment[sm.end() : sm.end() + 40]
            if re.match(r"^\s*(?:blood\s+pressure|bp\s+lowering|medications?|drugs?|agents?|consecutive|measurements?|minutes?|days?|weeks?|months?|years?|hrs?|hours?|mg\b|g/dl|pg/ml|kg/m|bpm|beats|(?:right\s+)?ventricular\s*(?:\(rv\)\s*)?pacing|rv\s+pacing|pacing\b)", after_unit, re.IGNORECASE):
                continue
        raw_val = sm.group("val") or sm.group("val2")
        if raw_val is None:
            continue
        val = float(raw_val)
        if allow_decimal_percent and 0.05 <= val < 1.0:
            val = round(val * 100.0, 2)
        if not (min_val <= val <= max_val):
            continue
        if reject_mdrd_formula and val == 175.0 and re.match(r"^\s*(?:[x*•·]|times)\s*\(?s?cr\b", scan_segment[sm.end() : sm.end() + 20], re.IGNORECASE):
            continue
        after_check = scan_segment[sm.end() : sm.end() + 40]
        if re.match(r"^\s*(?:days?|weeks?|wks?|months?|mos?|years?|yrs?|hours?|hrs?|minutes?|min\b|consecutive|medications?|agents?|drugs?|kg/m|pg/ml|g/dl|bpm|beats\s+per|(?:right\s+)?ventricular\s*(?:\(rv\)\s*)?pacing|rv\s+pacing|pacing\b)", after_check, re.IGNORECASE):
            continue
        raw_op = sm.group("op") or sm.group("post_op2") or sm.group("post_op")
        op = _norm_op(sm.group("op")) if (sm.group("op") and sm.group("post_op")) else _norm_op(raw_op)
        if op is None:
            continue
        raw_unit = (sm.group("unit") or sm.group("unit2") or "").strip() or None
        found.append({
            "comparison": op,
            "limit": val,
            "limit_high": None,
            "unit_in_quote": raw_unit,
            "local_start": label_end + start_offset + sm.start(),
            "local_end": label_end + start_offset + sm.end(),
        })
    # Propagate trailing unit across chained bounds like "< 3.0 or > 5.5 mEq/L".
    if len(found) > 1:
        trailing_u = next((item["unit_in_quote"] for item in reversed(found) if item["unit_in_quote"]), None)
        if trailing_u:
            for item in found:
                if item["unit_in_quote"] is None:
                    item["unit_in_quote"] = trailing_u
    return found


_EMBEDDED_EXCL_RE = re.compile(
    r"\b(?:investigators?\s+will\s+exclude|will\s+exclude|are\s+excluded|will\s+be\s+excluded)\b",
    re.IGNORECASE,
)


def _effective_clause_side(clause: ClauseSpan, match_start: int, base_side: str) -> str:
    """Flip inclusion clause to must_not_have when preceded by an embedded exclude or 'no subsequent' phrase."""
    if clause.section_kind == "inclusion":
        prefix = clause.verbatim_text[:match_start]
        if _EMBEDDED_EXCL_RE.search(prefix):
            return "must_not_have"
        if base_side == "must_have" and re.search(r"\b(?:provided\s+)?no\s+subsequent\b[^.;\r\n]{0,55}$", prefix, re.IGNORECASE):
            return "must_not_have"
    return base_side


def _extract_renal_rules(
    nct_id: str,
    raw_text: str,
    clause: ClauseSpan,
    date_read: str,
    *,
    section_header: str | None = None,
) -> list[dict[str, Any]]:
    """Extract separate eGFR and CrCl rules from one clause, rejecting MDRD formulas."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)

    def _is_percent_change(end_pos: int) -> bool:
        return bool(re.match(r"^\s*%\s*(?:decline|decrease|drop|reduction|change|increase)?\b", txt[end_pos : end_pos + 22], re.IGNORECASE))

    egfr_hint = bool(_EGFR_DEFINING_HINT_RE.search(txt))
    has_cg = bool(re.search(r"cockcroft[- ]?gault", txt, re.IGNORECASE))

    # Prefix-wrapped renal range like "30 mL/min/1.73m^2 </= eGFR </= 60 mL/min/1.73m^2".
    renal_prefix_re = re.compile(
        rf"(?P<lo>\d+(?:\.\d+)?)\s*(?P<u1>{_RENAL_UNIT_PAT})?\s*(?P<op1>\\?<\s*=|\\?<\s*/\s*=|≤|\\?<)\s*"
        rf"(?:e-?gfr|estimated\s+glomerular\s+filtration\s+rate|\bgfr\b|crcl|creatinine\s+clearance)"
        rf"(?:\s*\([^)\r\n]{{1,20}}\))?\s*(?P<op2>\\?<\s*=|\\?<\s*/\s*=|≤|\\?<)\s*(?P<hi>\d+(?:\.\d+)?)\s*(?P<u2>{_RENAL_UNIT_PAT})?",
        re.IGNORECASE,
    )
    for prm in renal_prefix_re.finditer(txt):
        lo_v = float(prm.group("lo"))
        hi_v = float(prm.group("hi"))
        op1_raw = _norm_op(prm.group("op1"))
        op2_raw = _norm_op(prm.group("op2"))
        lo_op = ">=" if op1_raw == "<=" else ">"
        hi_op = op2_raw or "<="
        u_raw = (prm.group("u2") or prm.group("u1") or "").strip() or None
        u_canon = _canonical_renal_unit(u_raw)
        is_crcl = bool(re.search(r"crcl|creatinine\s+clearance", prm.group(0), re.IGNORECASE))
        eff_measure = "creatinine_clearance" if (has_cg or (is_crcl and not egfr_hint)) else "egfr"
        if 5.0 <= lo_v <= 180.0 and 5.0 <= hi_v <= 180.0:
            eff_side = _effective_clause_side(clause, prm.start(), side)
            is_cond, cond_note = _is_conditional_clause(txt, prm.start(), prm.end(), side=eff_side, section_header=section_header)
            is_alt = _is_alternative_pathway(clause, txt, eff_side, is_cond)
            for op_s, lim_v, u_tok in ((lo_op, lo_v, (prm.group("u1") or "").strip() or u_raw), (hi_op, hi_v, u_raw)):
                rows.append(_make_row(
                    nct_id=nct_id, raw_text=raw_text, start_char=clause.start_char, end_char=clause.end_char,
                    section=clause.section_kind, cohort_label=clause.cohort_label, measure=eff_measure,
                    comparison=op_s, limit=lim_v, limit_high=None, text_value=None,
                    unit=_canonical_renal_unit(u_tok), unit_in_quote=u_tok,
                    side=eff_side, is_conditional_or_alternative=is_cond, is_alternative_pathway=is_alt,
                    condition_note=cond_note, time_window=tw, reader=READER_VERSION, date_read=date_read,
                ))

    for measure, label_re in (
        ("egfr", _EGFR_LABEL_RE),
        ("creatinine_clearance", _CRCL_LABEL_RE),
    ):
        for lm in label_re.finditer(txt):
            lbl_low = lm.group(0).lower()
            if lbl_low in ("mdrd", "ckd-epi", "ckd epi", "cockcroft-gault", "cockcroft gault"):
                prev = txt[max(0, lm.start() - 55) : lm.start()]
                if _EGFR_LABEL_RE.search(prev) or _CRCL_LABEL_RE.search(prev):
                    continue
            if lbl_low.startswith("estimated"):
                prev = txt[max(0, lm.start() - 15) : lm.start()]
                if re.search(r"e-?gfr\s*\(\s*$", prev, re.IGNORECASE):
                    continue
            if lbl_low.startswith("glomerular") or lbl_low == "gfr":
                prev = txt[max(0, lm.start() - 40) : lm.start()]
                if re.search(r"(?:estimated|filtration\s+rate\s*\(\s*|e-?gfr\s*\(\s*)$", prev, re.IGNORECASE):
                    continue
            eff_measure = measure
            if has_cg:
                eff_measure = "creatinine_clearance"
            elif measure == "creatinine_clearance" and egfr_hint:
                eff_measure = "egfr"
            eff_side = _effective_clause_side(clause, lm.start(), side)
            matches = _extract_value_comparisons_after_label(
                txt,
                lm.end(),
                unit_pat=_RENAL_UNIT_PAT,
                min_val=5.0,
                max_val=180.0,
                allow_chained_or=False,
                reject_mdrd_formula=True,
            )
            for item in matches:
                if _is_percent_change(item["local_end"]):
                    continue
                if item["comparison"] == "=" and item["limit"] == 175.0:
                    continue
                u_quote = item.get("unit_in_quote")
                u_canon = _canonical_renal_unit(u_quote)
                is_cond, cond_note = _is_conditional_clause(txt, lm.start(), item["local_end"], side=eff_side, section_header=section_header)
                is_alt = _is_alternative_pathway(clause, txt, eff_side, is_cond)
                rows.append(_make_row(
                    nct_id=nct_id,
                    raw_text=raw_text,
                    start_char=clause.start_char,
                    end_char=clause.end_char,
                    section=clause.section_kind,
                    cohort_label=clause.cohort_label,
                    measure=eff_measure,
                    comparison=item["comparison"],
                    limit=item["limit"],
                    limit_high=item["limit_high"],
                    text_value=None,
                    unit=u_canon,
                    unit_in_quote=u_quote,
                    side=eff_side,
                    is_conditional_or_alternative=is_cond,
                    is_alternative_pathway=is_alt,
                    condition_note=cond_note,
                    time_window=tw,
                    reader=READER_VERSION,
                    date_read=date_read,
                ))
    # If the exact same numeric clause produced both egfr and creatinine_clearance (e.g. "Creatinine clearance (eGFR) <30"),
    # keep egfr only (Cockcroft-Gault clauses already mapped both to creatinine_clearance above).
    egfr_sigs = {
        (r["comparison"], r["limit"], r["limit_high"], r["start_char"], r["end_char"])
        for r in rows
        if r["measure"] == "egfr"
    }
    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        sig = (r["comparison"], r["limit"], r["limit_high"], r["start_char"], r["end_char"])
        if r["measure"] == "creatinine_clearance" and sig in egfr_sigs:
            continue
        dedup[(r["measure"], *sig)] = r
    return list(dedup.values())


def _extract_potassium_rules(
    nct_id: str,
    raw_text: str,
    clause: ClauseSpan,
    date_read: str,
    *,
    section_header: str | None = None,
) -> list[dict[str, Any]]:
    """Extract serum/plasma potassium limits verbatim without rewriting mEq/dL sponsor typos."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    if re.search(r"\bshould\s+be\s+initiated\s+on\b", txt, re.IGNORECASE):
        return rows
    if _DRUG_SALT_CONTEXT_RE.search(txt) and not re.search(r"\b(?:serum|plasma|blood|local|s[- ]?k|lab[- ]?k)\s*(?:potassium|k\+)\b|\b(?:hypokal|hyperkal)", txt, re.IGNORECASE):
        if not re.search(r"(?:potassium|k\+|s[- ]?k|lab[- ]?k)[^\r\n.;]{0,40}(?:mmol/l|meq/l|meq/dl)", txt, re.IGNORECASE):
            return rows
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)
    for lm in _POTASSIUM_LABEL_RE.finditer(txt):
        eff_side = _effective_clause_side(clause, lm.start(), side)
        if eff_side == "must_not_have" and re.search(r"\bdo\s+not\s+develop\b", txt[: lm.start()], re.IGNORECASE):
            eff_side = "must_have"
        matches = _extract_value_comparisons_after_label(
            txt,
            lm.end(),
            unit_pat=_POTASSIUM_UNIT_PAT,
            min_val=1.5,
            max_val=8.5,
            allow_chained_or=True,
        )
        for item in matches:
            after_seg = txt[item["local_end"] : item["local_end"] + 16]
            if re.match(r"^\s*(?:mg\b|g\b|mcg\b|tablets?|capsules?|ml\b)", after_seg, re.IGNORECASE):
                continue
            u_quote = item.get("unit_in_quote")
            u_canon = _canonical_potassium_unit(u_quote)
            is_cond, cond_note = _is_conditional_clause(txt, lm.start(), item["local_end"], side=eff_side, section_header=section_header)
            local_pre = txt[max(0, lm.start() - 35) : lm.start()]
            if re.search(r"\b(?:prior|previous|history\s+of|documented\s+prior)\b", local_pre, re.IGNORECASE):
                is_cond = True
                cond_note = cond_note or "prior history of potassium value"
            if re.search(r"in\s+the\s+setting\s+of", txt[item["local_end"] : item["local_end"] + 50], re.IGNORECASE):
                is_cond = True
                cond_note = cond_note or "in the setting of specific medication history"
            is_alt = _is_alternative_pathway(clause, txt, eff_side, is_cond)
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
                unit=u_canon,
                unit_in_quote=u_quote,
                side=eff_side,
                is_conditional_or_alternative=is_cond,
                is_alternative_pathway=is_alt,
                condition_note=cond_note,
                time_window=tw,
                reader=READER_VERSION,
                date_read=date_read,
            ))
    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        dedup[(r["measure"], r["comparison"], r["limit"], r["limit_high"], r["start_char"], r["end_char"])] = r
    return list(dedup.values())


def _is_rvef_context(txt: str, start_pos: int, end_pos: int) -> bool:
    """Return True if an ejection-fraction match refers to the right ventricle (RVEF)."""
    prev_35 = txt[max(0, start_pos - 35) : start_pos]
    next_18 = txt[end_pos : min(len(txt), end_pos + 18)]
    if re.search(r"\b(?:right\s+ventric(?:ular|le)?|rv)\s*$", prev_35, re.IGNORECASE):
        return True
    if re.match(r"^\s*\(\s*rvef\b", next_18, re.IGNORECASE):
        return True
    if re.search(r"\brvef\b", txt[start_pos:end_pos], re.IGNORECASE):
        return True
    return False


def _extract_lvef_rules(
    nct_id: str,
    raw_text: str,
    clause: ClauseSpan,
    date_read: str,
    *,
    section_header: str | None = None,
) -> list[dict[str, Any]]:
    """Extract quantitative LVEF / EF percentage limits, rejecting right-ventricular (RVEF) criteria."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    if _LVEF_REDUCED_EVENT_RE.search(txt):
        return rows
    if _LVEF_NON_VALUE_RE.search(txt) and not re.search(r"(?:lvef|ejection\s+fraction)\s*(?:of\s+)?(?:\([^)]*\)\s*)?(?:\\?<=|\\?>=|≤|≥|\\?<|\\?>)\s*\d+", txt, re.IGNORECASE):
        return rows
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)

    # Prefix-wrapped range like "25% <= Left Ventricular Ejection Fraction (LVEF) <= 40%".
    prefix_range_re = re.compile(
        r"(?P<lo>\d+(?:\.\d+)?)\s*(?P<u1>%)?\s*(?P<op1>\\?<\s*=|≤|\\?<)\s*(?:(?P<rv>right\s+ventric(?:ular|le)?|rv)\s+|left\s+ventricular\s+)?(?:ejection\s+fraction|lvef|ef)"
        r"(?:\s*\([^)\r\n]{1,12}\))?\s*(?P<op2>\\?<\s*=|≤|\\?<)\s*(?P<hi>\d+(?:\.\d+)?)\s*(?P<u2>%)",
        re.IGNORECASE,
    )
    for prm in prefix_range_re.finditer(txt):
        if prm.group("rv") or _is_rvef_context(txt, prm.start(), prm.end()):
            continue
        lo_v = float(prm.group("lo"))
        hi_v = float(prm.group("hi"))
        op1_raw = _norm_op(prm.group("op1"))
        op2_raw = _norm_op(prm.group("op2"))
        lo_op = ">=" if op1_raw == "<=" else ">"
        hi_op = op2_raw or "<="
        if 5.0 <= lo_v <= 90.0 and 5.0 <= hi_v <= 90.0:
            eff_side = _effective_clause_side(clause, prm.start(), side)
            is_cond, cond_note = _is_conditional_clause(txt, prm.start(), prm.end(), side=eff_side, section_header=section_header)
            is_alt = _is_alternative_pathway(clause, txt, eff_side, is_cond)
            for op_s, lim_v, u_tok in ((lo_op, lo_v, prm.group("u1") or prm.group("u2")), (hi_op, hi_v, prm.group("u2"))):
                rows.append(_make_row(
                    nct_id=nct_id, raw_text=raw_text, start_char=clause.start_char, end_char=clause.end_char,
                    section=clause.section_kind, cohort_label=clause.cohort_label, measure="lvef",
                    comparison=op_s, limit=lim_v, limit_high=None, text_value=None,
                    unit="%" if u_tok else None, unit_in_quote=u_tok,
                    side=eff_side, is_conditional_or_alternative=is_cond, is_alternative_pathway=is_alt,
                    condition_note=cond_note, time_window=tw, reader=READER_VERSION, date_read=date_read,
                ))

    for lm in _LVEF_LABEL_RE.finditer(txt):
        lbl_low = lm.group(0).lower()
        if _is_rvef_context(txt, lm.start(), lm.end()):
            continue
        if lbl_low == "hfpef" and re.search(r"\bprobability\s+of\s*$", txt[max(0, lm.start() - 20) : lm.start()], re.IGNORECASE):
            continue
        # Skip bare "(EF)" acronym label, NOT "(EF<0.40)" or "(EF >= 40%)".
        if lbl_low == "ef":
            prev = txt[max(0, lm.start() - 25) : lm.start()]
            after_ef = txt[lm.end() : lm.end() + 4]
            if re.search(r"(?:ejection\s+fraction|lvef)\s*\(\s*$", prev, re.IGNORECASE) and re.match(r"^\s*\)", after_ef):
                continue
        matches = _extract_value_comparisons_after_label(
            txt,
            lm.end(),
            unit_pat=r"%",
            min_val=5.0,
            max_val=90.0,
            allow_chained_or=True,
            allow_decimal_percent=True,
        )
        for item in matches:
            if lbl_low == "ef" and re.search(r"\b(?:ahi|events?|apnea)\b", txt[lm.end() : item["local_start"]], re.IGNORECASE):
                continue
            if re.search(r"\b(?:increase|decrease|change|drop|decline|reduction|improvement)\b", txt[max(0, item["local_start"] - 20) : item["local_end"] + 25], re.IGNORECASE):
                continue
            matched_span = txt[item["local_start"] : min(len(txt), item["local_end"] + 6)]
            if lbl_low in ("ef", "hfpef") and ("%" not in matched_span) and (not re.search(r"0\.\d", matched_span)):
                continue
            u_quote = item.get("unit_in_quote")
            eff_side = _effective_clause_side(clause, lm.start(), side)
            if eff_side == "must_have" and re.search(r"\bnever\s*$", txt[max(0, item["local_start"] - 15) : item["local_start"]], re.IGNORECASE):
                eff_side = "must_not_have"
            is_cond, cond_note = _is_conditional_clause(txt, lm.start(), item["local_end"], side=eff_side, section_header=section_header)
            if lbl_low == "hfpef":
                is_cond = True
                cond_note = cond_note or "HFpEF shorthand threshold"
            is_alt = _is_alternative_pathway(clause, txt, eff_side, is_cond)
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
                unit="%" if u_quote else None,
                unit_in_quote=u_quote,
                side=eff_side,
                is_conditional_or_alternative=is_cond,
                is_alternative_pathway=is_alt,
                condition_note=cond_note,
                time_window=tw,
                reader=READER_VERSION,
                date_read=date_read,
            ))
    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        dedup[(r["measure"], r["comparison"], r["limit"], r["limit_high"], r["start_char"], r["end_char"])] = r
    return list(dedup.values())


def _extract_bp_rules(
    nct_id: str,
    raw_text: str,
    clause: ClauseSpan,
    date_read: str,
    *,
    section_header: str | None = None,
) -> list[dict[str, Any]]:
    """Extract systolic (sbp) and diastolic (dbp) blood pressure rules with verbatim unit_in_quote."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    if _PRESSURE_FALSE_POS_RE.search(txt) and not re.search(r"\b(?:systolic\s+blood\s+pressure|diastolic\s+blood\s+pressure|sbp|dbp)\b", txt, re.IGNORECASE):
        return rows
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)

    eff_side = side
    if side == "must_not_have" and re.search(
        r"\bcannot\s+be\s+(?:managed|controlled|maintained)\s+to\s+(?:ensure|maintain|achieve)\b|"
        r"\b(?:systolic|diastolic|blood)\s+pressure\s+(?:needs|must)\s+to\s+be\b|"
        r"\b(?:systolic|diastolic|blood)\s+pressure\s+must\s+be\b",
        txt,
        re.IGNORECASE,
    ):
        eff_side = "must_have"

    # 1. Slash BP pairs (e.g., "<90/50 mmHg", ">170/>110", "(SBP >160/100 mmHg)", ">=140/90 mmHg").
    slash_spans: list[tuple[int, int]] = []
    for sm in _BP_SLASH_RE.finditer(txt):
        sbp_v = float(sm.group("sbp"))
        dbp_v = float(sm.group("dbp"))
        if not (50.0 <= sbp_v <= 260.0 and 20.0 <= dbp_v <= 160.0 and sbp_v > dbp_v):
            continue
        raw_u = sm.group("unit").strip() if sm.group("unit") else None
        ctx = txt[max(0, sm.start() - 55) : min(len(txt), sm.end() + 25)]
        if not raw_u and not _BP_CONTEXT_RE.search(ctx):
            continue
        op = _norm_op(sm.group("op"))
        op2 = _norm_op(sm.group("op2")) or op
        if op is None:
            continue
        slash_spans.append((sm.start(), sm.end()))
        pair_side = _effective_clause_side(clause, sm.start(), eff_side)
        is_cond, cond_note = _is_conditional_clause(txt, sm.start(), sm.end(), side=pair_side, section_header=section_header)
        is_alt = _is_alternative_pathway(clause, txt, pair_side, is_cond)
        for measure, val, eff_op in (("sbp", sbp_v, op), ("dbp", dbp_v, op2 or op)):
            rows.append(_make_row(
                nct_id=nct_id, raw_text=raw_text, start_char=clause.start_char, end_char=clause.end_char,
                section=clause.section_kind, cohort_label=clause.cohort_label, measure=measure,
                comparison=eff_op, limit=val, limit_high=None, text_value=None,
                unit="mmHg" if raw_u else None, unit_in_quote=raw_u,
                side=pair_side, is_conditional_or_alternative=is_cond, is_alternative_pathway=is_alt,
                condition_note=cond_note, time_window=tw, reader=READER_VERSION, date_read=date_read,
            ))

    # 2. Value-before-label: "less than 95 mmHg systolic blood pressure", ">200 mm Hg systolic".
    val_before_re = re.compile(
        rf"(?P<op>{_OP_PAT})\s*(?P<val>\d{{2,3}})\s*(?P<unit>mm\s*hg|mmhg|millimeters?\s+of\s+mercury)\s*(?P<lbl>systolic|diastolic)(?:\s+(?:blood\s+)?pressure|\s+bp)?\b",
        re.IGNORECASE,
    )
    for vm in val_before_re.finditer(txt):
        if any(a <= vm.start() <= b for a, b in slash_spans):
            continue
        val = float(vm.group("val"))
        op = _norm_op(vm.group("op"))
        raw_u = vm.group("unit").strip() if vm.group("unit") else None
        is_sbp = vm.group("lbl").lower().startswith("syst")
        lo_b, hi_b = (50.0, 260.0) if is_sbp else (20.0, 160.0)
        if op and lo_b <= val <= hi_b:
            v_side = _effective_clause_side(clause, vm.start(), eff_side)
            is_cond, cond_note = _is_conditional_clause(txt, vm.start(), vm.end(), side=v_side, section_header=section_header)
            is_alt = _is_alternative_pathway(clause, txt, v_side, is_cond)
            rows.append(_make_row(
                nct_id=nct_id, raw_text=raw_text, start_char=clause.start_char, end_char=clause.end_char,
                section=clause.section_kind, cohort_label=clause.cohort_label,
                measure="sbp" if is_sbp else "dbp",
                comparison=op, limit=val, limit_high=None, text_value=None,
                unit="mmHg" if raw_u else None, unit_in_quote=raw_u,
                side=v_side, is_conditional_or_alternative=is_cond, is_alternative_pathway=is_alt,
                condition_note=cond_note, time_window=tw, reader=READER_VERSION, date_read=date_read,
            ))

    # 3. Label-before-value explicit SBP / DBP / systolic / diastolic mentions.
    bare_sys = re.compile(r"\b(?:systolic\s+blood\s+pressure|blood\s+systolic\s+pressure|systolic\s+bp|systolic\s+pressure|\bsbp\b|\bsystole\b|\bsystolic\b)\b", re.IGNORECASE)
    bare_dia = re.compile(r"\b(?:diastolic\s+blood\s+pressure|blood\s+diastolic\s+pressure|diastolic\s+bp|diastolic\s+pressure|\bdbp\b|\bdiastole\b|\bdiastolic\b)\b", re.IGNORECASE)
    for measure, label_re, lo_b, hi_b in (
        ("sbp", bare_sys, 50.0, 260.0),
        ("dbp", bare_dia, 20.0, 160.0),
    ):
        for lm in label_re.finditer(txt):
            if lm.group(0).lower() in ("sbp", "dbp"):
                prev = txt[max(0, lm.start() - 32) : lm.start()]
                if re.search(r"(?:systolic|diastolic)\s+(?:blood\s+pressure|bp)\s*\(\s*$", prev, re.IGNORECASE):
                    continue
            if lm.group(0).lower() in ("systolic", "diastolic"):
                prev = txt[max(0, lm.start() - 20) : lm.start()]
                if re.search(r"\b(?:pulmonary|pa|rv|heart\s+failure)\s*$", prev, re.IGNORECASE):
                    continue
                nxt = txt[lm.end() : lm.end() + 20]
                if re.match(r"^\s+(?:blood\s+pressure|bp|pressure|dysfunction|heart\s+failure|hf)", nxt, re.IGNORECASE):
                    continue
            if any(a <= lm.start() <= b or a <= lm.end() <= b for a, b in slash_spans):
                continue
            matches = _extract_value_comparisons_after_label(
                txt,
                lm.end(),
                unit_pat=r"mm\s*hg|mmhg|millimeters?\s+of\s+mercury",
                min_val=lo_b,
                max_val=hi_b,
                allow_chained_or=True,
            )
            for item in matches:
                span_tail = txt[item["local_start"] : min(len(txt), item["local_end"] + 28)]
                after_val = txt[item["local_end"] : min(len(txt), item["local_end"] + 28)]
                if lm.group(0).lower() in ("systolic", "diastolic") and not re.search(r"mm\s*hg|mercury", span_tail, re.IGNORECASE):
                    continue
                if measure == "sbp" and re.match(r"^\s*(?:mm\s*hg\s+|mmhg\s+|millimeters?\s+of\s+mercury\s+)?diastol", after_val, re.IGNORECASE):
                    continue
                if measure == "dbp" and re.match(r"^\s*(?:mm\s*hg\s+|mmhg\s+|millimeters?\s+of\s+mercury\s+)?systol", after_val, re.IGNORECASE):
                    continue
                if re.search(r"bpm|beats", span_tail, re.IGNORECASE):
                    continue
                u_quote = item.get("unit_in_quote")
                l_side = _effective_clause_side(clause, lm.start(), eff_side)
                is_cond, cond_note = _is_conditional_clause(txt, item["local_start"], item["local_end"], side=l_side, section_header=section_header)
                is_alt = _is_alternative_pathway(clause, txt, l_side, is_cond)
                rows.append(_make_row(
                    nct_id=nct_id, raw_text=raw_text, start_char=clause.start_char, end_char=clause.end_char,
                    section=clause.section_kind, cohort_label=clause.cohort_label, measure=measure,
                    comparison=item["comparison"], limit=item["limit"], limit_high=item["limit_high"],
                    text_value=None, unit="mmHg" if u_quote else None, unit_in_quote=u_quote, side=l_side,
                    is_conditional_or_alternative=is_cond, is_alternative_pathway=is_alt,
                    condition_note=cond_note, time_window=tw, reader=READER_VERSION, date_read=date_read,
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
    *,
    section_header: str | None = None,
) -> list[dict[str, Any]]:
    """Extract chronological age bounds preserving exact < vs <= and > vs >=."""
    rows: list[dict[str, Any]] = []
    txt = clause.verbatim_text
    side = _clause_side(clause)
    tw = _extract_time_window_text(txt)

    clean_for_age = re.sub(
        r"\bor\s+legal\s+age\s+of\s+majority\s+if\s+\\?>\s*\d+\s*(?:years?|yrs?)?",
        lambda m: " " * len(m.group(0)),
        txt,
        flags=re.IGNORECASE,
    )
    if re.search(r"\b(?:gestational\s+age|age\s+at\s+(?:diagnosis|onset|menopause|menarche)|within\s+(?:the\s+)?(?:past|last)\s+\d+\s*years?)\b", clean_for_age, re.IGNORECASE):
        if not re.search(r"\b(?:aged?\s*(?:\\?>=|\\?<=|≥|≤|\\?>|\\?<)\s*\d+|\d+\s*years?\s+(?:of\s+age|and\s+older|or\s+older))", clean_for_age, re.IGNORECASE):
            return rows

    is_repro_cond = bool(re.search(r"\b(?:childbearing|contracepti|hysterectom|bilateral\s+tubal|menopaus)\b", txt, re.IGNORECASE))
    is_substudy_cond = bool(section_header and _SUBSTUDY_HEADER_RE.search(section_header))
    is_interview_cond = bool(re.search(r"^\s*(?:(?:\*|[-+•]|\d+[.)])\s*)?(?:clinicians?|administrators?|surrogate/family|caregivers?)\b", txt, re.IGNORECASE))
    cond_flag = is_repro_cond or is_substudy_cond or is_interview_cond
    cond_note = (
        f"specific to substudy: {section_header.strip()[:70]}" if is_substudy_cond and section_header
        else ("non-patient clinician or caregiver interview cohort" if is_interview_cond
              else ("childbearing or contraception definition" if is_repro_cond else None))
    )
    is_alt = _is_alternative_pathway(clause, txt, side, cond_flag)

    # 1. Word-and-digit or numeric ranges: "eighteen (18) to eighty (80) years of age", "Age 18 - 80", "age 18 to 80".
    age_range_re = re.compile(
        r"(?:\b(?:age[ds]?|between)\s*(?:of\s+|is\s+|:|=|between\s+)?)?"
        r"(?:[a-z]+\s*\(\s*)?(?P<lo>\d+(?:\.\d+)?)\s*\)?\s*(?P<u_lo>years?|yrs?)?\s*"
        r"(?:to|through|and|" + _DASH_ALT + r")\s*"
        r"(?:[a-z]+\s*\(\s*)?(?P<hi>\d+(?:\.\d+)?)\s*\)?\s*(?P<rng_u>years?|yrs?)?\s*(?:of\s+age|old|inclusive)?\b",
        re.IGNORECASE,
    )
    for mr in age_range_re.finditer(clean_for_age):
        seg = mr.group(0)
        has_age_kw = bool(re.search(r"\b(?:age[ds]?|between|of\s+age|old)\b", seg, re.IGNORECASE))
        if not has_age_kw:
            continue
        if not mr.group("rng_u") and not re.search(r"\bage[ds]?\b", seg, re.IGNORECASE):
            continue
        if re.search(r"\b(?:within|past|last|prior|for|history)\b", clean_for_age[max(0, mr.start() - 25) : mr.start()], re.IGNORECASE):
            continue
        lo_v = float(mr.group("lo"))
        hi_v = float(mr.group("hi"))
        u_quote = (mr.group("rng_u") or mr.group("u_lo") or "").strip() or None
        if 0.0 <= lo_v <= hi_v <= 125.0:
            rows.append(_make_row(
                nct_id=nct_id, raw_text=raw_text, start_char=clause.start_char, end_char=clause.end_char,
                section=clause.section_kind, cohort_label=clause.cohort_label, measure="age",
                comparison="between", limit=lo_v, limit_high=hi_v, text_value=None,
                unit="years" if u_quote else None, unit_in_quote=u_quote,
                side=side, is_conditional_or_alternative=cond_flag, is_alternative_pathway=is_alt,
                condition_note=cond_note, time_window=tw, reader=READER_VERSION, date_read=date_read,
            ))
            return rows

    _age_u = r"years?|yrs?|months?|mos?|weeks?|wks?|days?"
    age_multi_re = re.compile(
        rf"\b(?:over|under|above|below)\s+the\s+age\s+of\s+(?P<v7>\d+(?:\.\d+)?)\b"
        rf"|\b(?:age[ds]?\s*(?::\s*)?)?(?P<v8>\d+(?:\.\d+)?)\s*\+(?:\s*(?P<u8>years?|yrs?|yo|y/o)(?:\s+old|\s+of\s+age)?)?"
        rf"|(?P<op9>\\?>=|\\?<=|≥|≤|\\?>|\\?<)\s*(?P<v9>\d+(?:\.\d+)?)\s*(?P<u9>yo|y/o)\b"
        rf"|(?P<op1>{_OP_PAT})\s*(?P<v1>\d+(?:\.\d+)?)\s*(?P<u1>{_age_u})\s*(?:of\s+age|old)\b"
        rf"|\bage[ds]?\s*(?:of\s+|is\s+|:\s*|=\s*|must\s+be\s+)*(?:(?P<eq2>equal\s+to)\s+)?(?P<op2>{_OP_PAT})?\s*(?P<v2>\d+(?:\.\d+)?)\s*(?P<u2>{_age_u})?(?:\s*(?:of\s+age\s+|old\s+)?(?P<post2>{_POST_OP_PAT}))?"
        rf"|\b(?P<v3>\d+(?:\.\d+)?)\s*(?P<u3>{_age_u})\s+(?:of\s+age\s+|old\s+)?(?P<post3>{_POST_OP_PAT})"
        rf"|\b(?:adults?|patients?|subjects?|individuals?|participants?)\s*(?P<op4>{_OP_PAT})\s*(?P<v4>\d+(?:\.\d+)?)\s*(?P<u4>{_age_u})\b"
        rf"|(?P<op5>\\?>=|\\?<=|≥|≤|\\?>|\\?<)\s*(?P<v5>\d+(?:\.\d+)?)\s*(?P<u5>years?|yrs?)?(?:\s*(?:of\s+age|old))?\b"
        rf"|\b(?P<v6>\d+(?:\.\d+)?)\s*(?P<u6>years?|yrs?|months?|mos?|weeks?|wks?|days?)\s+old\b",
        re.IGNORECASE,
    )
    _non_patient_before = re.compile(
        r"\b(?:gestational|diagnosed|diagnosis|onset|prior|history|past|last|within|survival|expectancy|schooling|education|follow[- ]?up|duration|lead|device|pacemaker|icd|crt|implant(?:ed)?|catheter|post[- ]?menopausal|bnp|nt-?probnp|most\s+recent|lab(?:oratory)?|sample|specimen|ecg|echo(?:cardiogram)?|x-?ray|mri)\b",
        re.IGNORECASE,
    )
    _non_patient_after = re.compile(
        r"\b(?:lead|device|pacemaker|icd|crt|implant(?:ed)?|catheter|duration|post[- ]?menopausal)\b",
        re.IGNORECASE,
    )
    for am in age_multi_re.finditer(clean_for_age):
        before_35 = clean_for_age[max(0, am.start() - 35) : am.start()]
        before_55 = clean_for_age[max(0, am.start() - 55) : am.start()]
        after_35 = clean_for_age[am.end() : min(len(clean_for_age), am.end() + 35)]
        if _non_patient_before.search(before_55) or _non_patient_after.search(after_35[:25]):
            continue
        if re.search(r"\bpost[- ]?menopausal\b", before_55, re.IGNORECASE):
            continue
        op_tok = None
        val_s = None
        raw_u: str | None = None
        if am.group("v7") is not None:
            val_s = am.group("v7")
            op_tok = ">" if re.match(r"^\s*(?:over|above)", am.group(0), re.IGNORECASE) else "<"
        elif am.group("v8") is not None:
            has_age_prefix = bool(re.search(r"\bage[ds]?\b", am.group(0), re.IGNORECASE))
            if not has_age_prefix and not am.group("u8"):
                continue
            val_s = am.group("v8")
            raw_u = am.group("u8")
            op_tok = ">="
        elif am.group("v9") is not None:
            val_s = am.group("v9")
            raw_u = am.group("u9")
            op_tok = am.group("op9")
        elif am.group("v1") is not None:
            op_tok, val_s, raw_u = am.group("op1"), am.group("v1"), am.group("u1")
        elif am.group("v2") is not None:
            op_tok = am.group("op2") or am.group("post2")
            val_s = am.group("v2")
            raw_u = am.group("u2")
            if re.match(r"^\s*without\s+upper\s+limit\b", after_35, re.IGNORECASE):
                op_tok = ">="
            elif op_tok is None:
                if re.search(r"\b(?:minimum|min\.?)\s*$", before_35, re.IGNORECASE):
                    op_tok = ">="
                elif re.search(r"\b(?:maximum|max\.?)\s*$", before_35, re.IGNORECASE):
                    op_tok = "<="
                elif re.search(r"\bunder\s*$", before_35, re.IGNORECASE):
                    op_tok = "<"
                elif re.search(r"\bover\s*$", before_35, re.IGNORECASE):
                    op_tok = ">"
                elif re.match(r"^\s*(?:of\s+age\s+)?(?:or|and)\s+(?:older|over|above|more)\b", after_35, re.IGNORECASE):
                    op_tok = ">="
                elif re.match(r"^\s*(?:of\s+age\s+)?(?:or|and)\s+(?:younger|under|below|less)\b", after_35, re.IGNORECASE):
                    op_tok = "<="
                elif am.group("eq2"):
                    op_tok = "="
                else:
                    continue
        elif am.group("v3") is not None:
            op_tok, val_s, raw_u = am.group("post3"), am.group("v3"), am.group("u3")
            if not raw_u.lower().startswith(("yr", "year")) and not re.search(r"\b(?:of\s+age|old)\b", am.group(0), re.IGNORECASE):
                if not re.search(r"\b(?:age|ages|aged|adult|patient|subject|individual|participant|infant|neonat|child)\b", clean_for_age, re.IGNORECASE):
                    continue
        elif am.group("v4") is not None:
            op_tok, val_s, raw_u = am.group("op4"), am.group("v4"), am.group("u4")
        elif am.group("v5") is not None:
            val_s = am.group("v5")
            raw_u = am.group("u5")
            has_year_unit = bool(raw_u)
            ctx_age = re.search(r"\b(?:age|ages|aged|adult|patient|subject|individual|participant|of\s+age|old|male|female|men|women)\b", clean_for_age, re.IGNORECASE)
            if not has_year_unit:
                if not (rows and re.search(r"\b(?:and|but|to)\s*$", before_35, re.IGNORECASE)):
                    continue
                if re.search(r"(?:%|mm\s*hg|ml/min|mg/dl|mmol|meq|kg|bpm|cm|m2|pg/ml)", clean_for_age[am.end() : am.end() + 14], re.IGNORECASE):
                    continue
            elif not ctx_age and len(clean_for_age.strip()) > 30:
                continue
            op_tok = am.group("op5")
        elif am.group("v6") is not None:
            val_s = am.group("v6")
            raw_u = am.group("u6")
            if re.search(r"\byounger\s+than\s*$", before_35, re.IGNORECASE):
                op_tok = "<"
            elif re.search(r"\bolder\s+than\s*$", before_35, re.IGNORECASE):
                op_tok = ">"
            elif re.search(r"\b(?:under|below|less\s+than)\s*$", before_35, re.IGNORECASE):
                op_tok = "<"
            elif re.search(r"\b(?:over|above|greater\s+than|more\s+than)\s*$", before_35, re.IGNORECASE):
                op_tok = ">"
            elif re.search(r"\bat\s+least\s*$", before_35, re.IGNORECASE):
                op_tok = ">="
            elif re.search(r"\b(?:at\s+most|no\s+more\s+than|not\s+older\s+than)\s*$", before_35, re.IGNORECASE):
                op_tok = "<="
            else:
                continue
        if val_s is None:
            continue
        val = float(val_s)
        u_quote = raw_u.strip() if raw_u else None
        if u_quote is None:
            unit_canon: str | None = None
        else:
            ul = u_quote.lower()
            if ul.startswith("day"):
                unit_canon = "days"
            elif ul.startswith("wk") or ul.startswith("week"):
                unit_canon = "weeks"
            elif ul.startswith("mo") or ul.startswith("month"):
                unit_canon = "months"
            else:
                unit_canon = "years"
        if unit_canon in (None, "years") and not (0.0 <= val <= 125.0):
            continue
        op = _norm_op(op_tok)
        if op is None:
            continue
        rows.append(_make_row(
            nct_id=nct_id, raw_text=raw_text, start_char=clause.start_char, end_char=clause.end_char,
            section=clause.section_kind, cohort_label=clause.cohort_label, measure="age",
            comparison=op, limit=val, limit_high=None, text_value=None,
            unit=unit_canon, unit_in_quote=u_quote,
            side=side, is_conditional_or_alternative=cond_flag, is_alternative_pathway=is_alt,
            condition_note=cond_note, time_window=tw, reader=READER_VERSION, date_read=date_read,
        ))
    if rows:
        dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
        for r in rows:
            dedup[(r["comparison"], r["limit"], r["unit"], r["start_char"], r["end_char"])] = r
        return list(dedup.values())

    # Never fall back to eligibility/ on device, lead, implant, or lab-sample age clauses.
    if _non_patient_before.search(txt) or _non_patient_after.search(txt):
        return rows
    if not re.search(r"\b(?:age[ds]?|years?\s+old|years?\s+of\s+age|adults?|elderly|yo\b|y/o\b)\b", txt, re.IGNORECASE):
        return rows
    m_fb_u = re.search(r"\b(years?|yrs?|yo|y/o)\b", txt, re.IGNORECASE)
    fb_u_quote = m_fb_u.group(1) if m_fb_u else None
    age_dom = (elig_row.get("domains") or {}).get("free_text_age_cutoff") or {}
    for ev in age_dom.get("evidence") or []:
        if ev.get("start_char") == clause.start_char and ev.get("end_char") == clause.end_char:
            thr = ev.get("extracted_thresholds") or {}
            if thr.get("min_age_years") is not None:
                op = ">=" if thr.get("min_inclusive", True) else ">"
                rows.append(_make_row(
                    nct_id=nct_id, raw_text=raw_text, start_char=ev["start_char"], end_char=ev["end_char"],
                    section=clause.section_kind, cohort_label=ev.get("cohort_label"), measure="age",
                    comparison=op, limit=float(thr["min_age_years"]), limit_high=None, text_value=None,
                    unit="years" if fb_u_quote else None, unit_in_quote=fb_u_quote,
                    side="must_have", is_conditional_or_alternative=cond_flag, is_alternative_pathway=is_alt,
                    condition_note=cond_note, time_window=tw, reader="eligibility/1.0.1", date_read=date_read,
                ))
            if thr.get("max_age_years") is not None:
                op = "<=" if thr.get("max_inclusive", True) else "<"
                rows.append(_make_row(
                    nct_id=nct_id, raw_text=raw_text, start_char=ev["start_char"], end_char=ev["end_char"],
                    section=clause.section_kind, cohort_label=ev.get("cohort_label"), measure="age",
                    comparison=op, limit=float(thr["max_age_years"]), limit_high=None, text_value=None,
                    unit="years" if fb_u_quote else None, unit_in_quote=fb_u_quote,
                    side="must_have", is_conditional_or_alternative=cond_flag, is_alternative_pathway=is_alt,
                    condition_note=cond_note, time_window=tw, reader="eligibility/1.0.1", date_read=date_read,
                ))
    return rows


def _extract_language_rules(
    nct_id: str,
    raw_text: str,
    clauses: list[ClauseSpan],
    elig_row: dict[str, Any],
    date_read: str,
) -> list[dict[str, Any]]:
    """Reuse eligibility/ language_or_literacy spans plus deterministic fallback for missed phrasings."""
    rows: list[dict[str, Any]] = []
    covered_spans: set[tuple[int, int]] = set()
    lang_dom = (elig_row.get("domains") or {}).get("language_or_literacy") or {}
    for ev in lang_dom.get("evidence") or []:
        start_c = ev["start_char"]
        end_c = ev["end_char"]
        covered_spans.add((start_c, end_c))
        thr = ev.get("extracted_thresholds") or {}
        langs = thr.get("languages") or []
        accomm = thr.get("accommodation")
        span_text = raw_text[start_c:end_c]
        is_excl = (
            ev["section_kind"] == "exclusion"
            or bool(_NEG_STEM_IN_INCLUSION_RE.search(span_text))
            or bool(re.search(r"\b(?:non[- ]english|unable\s+to\s+(?:speak|read|write|understand)|illiterate|cannot\s+(?:speak|read|write|understand))\b", span_text, re.IGNORECASE))
        )
        side = "must_not_have" if is_excl else "must_have"
        summary = ", ".join(langs) if langs else (str(accomm) if accomm else "language_or_literacy")
        if accomm:
            summary = f"{summary} ({accomm})"
        rows.append(_make_row(
            nct_id=nct_id, raw_text=raw_text, start_char=start_c, end_char=end_c,
            section=ev["section_kind"], cohort_label=ev.get("cohort_label"),
            measure="language", comparison="text_rule", limit=None, limit_high=None,
            text_value=summary, unit=None, unit_in_quote=None, side=side,
            is_conditional_or_alternative=bool(accomm), is_alternative_pathway=False,
            condition_note=accomm, time_window=None, reader="eligibility/1.0.1", date_read=date_read,
        ))
    for cl in clauses:
        if any(a <= cl.start_char < b or a < cl.end_char <= b for a, b in covered_spans):
            continue
        m = _LANG_FALLBACK_RE.search(cl.verbatim_text)
        if not m:
            continue
        side = _clause_side(cl)
        comp = "excludes_language" if side == "must_not_have" else "requires_language"
        rows.append(_make_row(
            nct_id=nct_id, raw_text=raw_text, start_char=cl.start_char, end_char=cl.end_char,
            section=cl.section_kind, cohort_label=cl.cohort_label,
            measure="language", comparison=comp, limit=None, limit_high=None,
            text_value=re.sub(r"\s+", " ", m.group(0).strip()), unit=None, unit_in_quote=None, side=side,
            is_conditional_or_alternative=False, is_alternative_pathway=False, condition_note=None,
            time_window=None, reader=READER_VERSION, date_read=date_read,
        ))
    return rows


def _extract_time_window_rules(
    nct_id: str,
    raw_text: str,
    clause: ClauseSpan,
    date_read: str,
) -> list[dict[str, Any]]:
    """Extract numeric eligibility time-window limits, excluding age, prognosis, and visit labels."""
    rows: list[dict[str, Any]] = []
    seen_local: set[tuple[str, float, str]] = set()
    txt = clause.verbatim_text
    side = _clause_side(clause)
    for tm in _TIME_WINDOW_RE.finditer(txt):
        val_s = tm.group("v1") or tm.group("v2") or tm.group("v3") or tm.group("v4") or tm.group("v5")
        unit_s = tm.group("u1") or tm.group("u2") or tm.group("u3") or tm.group("u4") or tm.group("u5") or tm.group("u6")
        if unit_s is None:
            continue
        val = 1.0 if val_s is None else _parse_num_word(val_s)
        if val is None:
            continue
        before = txt[max(0, tm.start() - 55) : tm.start()]
        after = txt[tm.end() : min(len(txt), tm.end() + 45)]
        full_ctx = before + tm.group(0) + after
        if _PROGNOSIS_CONTEXT_RE.search(full_ctx):
            continue
        if _AGE_WINDOW_GUARD_RE.search(before) or _AGE_WINDOW_GUARD_RE.search(after):
            continue
        if unit_s.lower().startswith(("yr", "year")) and re.search(r"^\s*(?:\\?>=|\\?<=|≥|≤|\\?>|\\?<)\s*\d+\s*(?:years?|yrs?)\s*$", txt.strip(" *-\t"), re.IGNORECASE):
            continue
        if unit_s.lower().startswith(("yr", "year")) and re.search(r"\b(?:age|aged|adult|older|younger|without\s+upper\s+limit)\b", full_ctx, re.IGNORECASE):
            continue
        if unit_s.lower().startswith(("wk", "week")) and re.search(r"\bgestation", full_ctx, re.IGNORECASE):
            continue
        if re.match(r"^\s*(?:follow[- ]?up|post[- ]?(?:random|therapy|discharge|implant)|study\s+visit|of\s+sleep)", after, re.IGNORECASE):
            continue
        unit_norm = unit_s.lower()
        if unit_norm.startswith("yr") or unit_norm.startswith("year"):
            unit_canon = "years"
        elif unit_norm.startswith("mo") or unit_norm.startswith("mth"):
            unit_canon = "months"
        elif unit_norm.startswith("wk") or unit_norm.startswith("week"):
            unit_canon = "weeks"
        elif unit_norm.startswith("hr") or unit_norm.startswith("hour"):
            unit_canon = "hours"
        else:
            unit_canon = "days"
        phrase = re.sub(r"\s+", " ", tm.group(0).strip())
        if tm.group("v1") is not None or tm.group("v3") is not None or tm.group("v4") is not None or tm.group("u6") is not None:
            comp = "within"
        elif tm.group("v2") is not None and re.match(r"^(?:for\s+)?(?:less\s+than|fewer\s+than|up\s+to|\\?<=|≤|\\?<)", phrase, re.IGNORECASE):
            comp = "at_most"
        else:
            comp = "at_least"
        local_key = (comp, val, unit_canon)
        if local_key in seen_local:
            continue
        seen_local.add(local_key)
        rows.append(_make_row(
            nct_id=nct_id, raw_text=raw_text, start_char=clause.start_char, end_char=clause.end_char,
            section=clause.section_kind, cohort_label=clause.cohort_label, measure="time_window",
            comparison=comp, limit=val, limit_high=None, text_value=phrase,
            unit=unit_canon, unit_in_quote=unit_s.strip(),
            side=side, is_conditional_or_alternative=False, is_alternative_pathway=False,
            condition_note=None, time_window=phrase, reader=READER_VERSION, date_read=date_read,
        ))
    return rows


_SECTION_HEADER_OVERRIDE_RE = re.compile(
    r"^\s*(?:(?:\*(?!\*)|[-\+\u2022])\s*)?(?:key\s+|main\s+|major\s+|general\s+|specific\s+)?"
    r"(inclusion|exclusion)\s+criteria\b(?!\s+\d+\s+below)(?=\s*(?:[:\-\u2013\u2014(]|\bfor\b|\bspecific\b|$))",
    re.IGNORECASE,
)


_COHORT_HEADER_OVERRIDE_RE = re.compile(
    r"^\s*(?:(?:\*(?!\*)|[-\+\u2022])\s*)?(?:"
    r"(?:inclusion|exclusion)\s+criteria\s+for\s+(?P<inc_grp>[^:\r\n]{3,55})|"
    r"(?P<grp>(?:group|cohort)\s+[0-9a-zA-Z]{1,4})\b.*|"
    r"the\s+investigators\s+will\s+also\s+study\s+subjects\s+with\b.*|"
    r"(?:\d+[.)]\s*)?based\s+on\s+one\s+of\s+the\s+ef\s+criteria\b.*"
    r")$",
    re.IGNORECASE,
)


def _override_clause_sections(clauses: list[ClauseSpan]) -> list[tuple[ClauseSpan, str | None]]:
    """Repair section_kind under hyphenated/pathway headers and track substudy/cohort subheadings."""
    adjusted: list[tuple[ClauseSpan, str | None]] = []
    override_kind: str | None = None
    active_substudy: str | None = None
    active_cohort: str | None = None
    last_section_index: int | None = None
    for cl in clauses:
        if last_section_index is not None and cl.section_index != last_section_index:
            override_kind = None
            active_substudy = None
            active_cohort = None
        last_section_index = cl.section_index
        stripped = cl.verbatim_text.strip()
        hm = _SECTION_HEADER_OVERRIDE_RE.match(stripped)
        if hm:
            override_kind = hm.group(1).lower()
            active_substudy = stripped if _SUBSTUDY_HEADER_RE.search(stripped) else None
            if re.search(r"\bfor\s+[^:\r\n]{2,55}\bgroup\b", stripped, re.IGNORECASE):
                active_cohort = stripped[:70]
            else:
                active_cohort = None
            if not re.search(r"\d", stripped):
                continue
        else:
            cm = _COHORT_HEADER_OVERRIDE_RE.match(stripped)
            if cm:
                hdr_txt = (cm.group("inc_grp") or cm.group("grp") or stripped)[:70]
                if re.search(r"will\s+also\s+study\s+subjects\s+with", stripped, re.IGNORECASE):
                    # Explicit second cohort introduced mid-section: mark earlier unlabelled clauses in this section as primary cohort.
                    for i in range(len(adjusted) - 1, -1, -1):
                        prev_cl, prev_sub = adjusted[i]
                        if prev_cl.section_index != cl.section_index:
                            break
                        if prev_cl.cohort_label is None:
                            adjusted[i] = (dataclasses.replace(prev_cl, cohort_label="primary cohort"), prev_sub)
                active_cohort = hdr_txt
                if not re.search(r"\d+\s*(?:-\s*\d+|%|mm\s*hg|ml|mmol|meq|years?|yrs?)|\\?<|\\?>|≤|≥", stripped, re.IGNORECASE):
                    continue
        if override_kind is not None and cl.section_kind != override_kind:
            cl = dataclasses.replace(cl, section_kind=override_kind)
        if active_cohort is not None and cl.cohort_label is None:
            cl = dataclasses.replace(cl, cohort_label=active_cohort)
        elif cl.cohort_label is None and cl.section_header and re.search(
            r"\b(?:for\s+[^:\r\n]{2,55}\bgroup\b|for\s+hfref\b|for\s+hfpef\b)",
            cl.section_header,
            re.IGNORECASE,
        ):
            cl = dataclasses.replace(cl, cohort_label=cl.section_header.strip()[:70])
        adjusted.append((cl, active_substudy))
    return adjusted


def extract_rules_for_study(
    study: dict[str, Any],
    *,
    date_read: str = DEFAULT_DATE_READ,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract all Part 2 rules for one CT.gov API v2 study plus eligibility/ summary."""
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
    donor_m = _DONOR_HEADER_RE.search(raw_text)
    donor_start = donor_m.start() if donor_m else None

    fixed_clauses = _override_clause_sections(list(sectioned.clauses))

    active_pairs: list[tuple[ClauseSpan, str | None]] = []
    in_non_elig = False
    for cl, sub_hdr in fixed_clauses:
        if donor_start is not None and cl.start_char >= donor_start:
            continue
        if cl.cohort_label and "donor" in cl.cohort_label.lower():
            continue
        stripped_cl = cl.verbatim_text.strip()
        if _NON_ELIG_SECTION_RE.match(stripped_cl):
            in_non_elig = True
            continue
        if in_non_elig and re.search(r"^\s*(?:\d+[.)]\s*)?(?:inclusion|exclusion|eligibility)\b", stripped_cl, re.IGNORECASE):
            in_non_elig = False
        if in_non_elig:
            continue
        eff_hdr = sub_hdr or cl.section_header
        active_pairs.append((cl, eff_hdr))

    rows: list[dict[str, Any]] = []
    prev_sec_idx: int | None = None
    prev_ended_or = False
    for clause, eff_hdr in active_pairs:
        follows_or = prev_ended_or and (prev_sec_idx == clause.section_index)
        cl_rows: list[dict[str, Any]] = []
        cl_rows.extend(_extract_renal_rules(nct_id, raw_text, clause, date_read, section_header=eff_hdr))
        cl_rows.extend(_extract_potassium_rules(nct_id, raw_text, clause, date_read, section_header=eff_hdr))
        cl_rows.extend(_extract_lvef_rules(nct_id, raw_text, clause, date_read, section_header=eff_hdr))
        cl_rows.extend(_extract_bp_rules(nct_id, raw_text, clause, date_read, section_header=eff_hdr))
        cl_rows.extend(_extract_age_rules(nct_id, raw_text, clause, elig_row, date_read, section_header=eff_hdr))
        cl_rows.extend(_extract_time_window_rules(nct_id, raw_text, clause, date_read))
        if follows_or:
            for r in cl_rows:
                if r["side"] == "must_have" and not r["is_conditional_or_alternative"]:
                    r["is_alternative_pathway"] = True
        rows.extend(cl_rows)
        prev_sec_idx = clause.section_index
        prev_ended_or = bool(re.search(r"(?:,|;|\s)\bor\s*$", clause.verbatim_text.strip(), re.IGNORECASE))

    rows.extend(_extract_language_rules(nct_id, raw_text, [cl for cl, _ in active_pairs], elig_row, date_read))

    has_qual_renal = bool(
        ((elig_row.get("domains") or {}).get("renal_function") or {}).get("status") == "strictly_excluded"
    )
    elig_summary["has_qualitative_renal_exclusion"] = has_qual_renal

    for row in rows:
        s, e, q = row["start_char"], row["end_char"], row["quote"]
        if raw_text[s:e] != q:
            raise AssertionError(f"Quote mismatch in {nct_id} [{s}:{e}]")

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
