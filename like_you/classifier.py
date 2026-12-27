"""Part 5: Single-characteristic trial placement across the four causes.

Given one trial bundle and one characteristic of a person, returns exactly one
state:
  - RULE          (posted entry rule kept them out; quote attached)
  - TOOK PART     (count posted; fair comparison note if non-US / no benchmark)
  - FEW           (US-only trial below NCHS-reliable US HF benchmark with 95% CI)
  - NOT REPORTED  (no count posted, or allowed lab/function with no count table)
  - CAN'T TELL    (different/qualitative measure, catch-all bracket, or 0 with no fair US benchmark)

Never merges multiple characteristics into a single score or yes/no.
Never uses race as a stand-in for biology and never infers race.
Turned away is returned beside the classification as a cohort-level gap note
because public registry data cannot assign it to one person.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from like_you.stats_math import clopper_pearson_ci

REPO_ROOT = Path(__file__).resolve().parents[1]
NHANES_RESULTS_PATH = REPO_ROOT / "like_you" / "data" / "nhanes_results.json"

STATES: tuple[str, ...] = ("TOOK PART", "RULE", "FEW", "NOT REPORTED", "CAN'T TELL")
LAB_CHARACTERISTICS: frozenset[str] = frozenset(
    {"kidney", "creatinine_clearance", "lvef", "potassium", "sbp", "dbp"}
)

# Maps user-facing characteristic name to rule measure name in rules.json.
_CHAR_TO_RULE_MEASURE: dict[str, str] = {
    "kidney": "egfr",
    "creatinine_clearance": "creatinine_clearance",
    "lvef": "lvef",
    "potassium": "potassium",
    "sbp": "sbp",
    "dbp": "dbp",
    "age": "age",
}

_RACE_MAP_TO_NHANES: dict[str, str] = {
    "white": "non_hispanic_white",
    "black_african_american": "non_hispanic_black",
    "asian": "non_hispanic_asian",
}

_SEX_MAP_TO_NHANES: dict[str, str] = {
    "female": "female",
    "male": "male",
}

_STRUCT_AGE_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(year|years|month|months|week|weeks|day|days)$", re.IGNORECASE)
_UNIT_YEARS: dict[str, float] = {
    "year": 1.0,
    "years": 1.0,
    "month": 1.0 / 12.0,
    "months": 1.0 / 12.0,
    "week": 1.0 / 52.0,
    "weeks": 1.0 / 52.0,
    "day": 1.0 / 365.0,
    "days": 1.0 / 365.0,
}


def load_nhanes_results(path: Path = NHANES_RESULTS_PATH) -> dict[str, Any] | None:
    """Load Part 6 NHANES aggregate outputs, returning None if not yet generated."""
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_struct_age(raw: str | None) -> float | None:
    if not isinstance(raw, str):
        return None
    m = _STRUCT_AGE_RE.match(raw.strip())
    if not m:
        return None
    return float(m.group(1)) * _UNIT_YEARS[m.group(2).lower()]


def _value_matches_comparison(val: float, comparison: str | None, limit: float | None, limit_high: float | None) -> bool:
    """Evaluate exact strict vs inclusive numeric inequality."""
    if limit is None or comparison is None:
        return False
    if comparison == "<":
        return val < limit
    if comparison == "<=":
        return val <= limit
    if comparison == ">":
        return val > limit
    if comparison == ">=":
        return val >= limit
    if comparison == "=":
        return val == limit
    if comparison == "between" and limit_high is not None:
        return limit <= val <= limit_high
    return False


def _age_unit_factor(unit: str | None) -> float:
    """Convert an age rule unit to years."""
    if not unit:
        return 1.0
    ul = str(unit).strip().lower()
    if ul.startswith("month") or ul.startswith("mo"):
        return 1.0 / 12.0
    if ul.startswith("week") or ul.startswith("wk"):
        return 1.0 / 52.0
    if ul.startswith("day"):
        return 1.0 / 365.0
    return 1.0


def _norm_rule_limits(rule: dict[str, Any], *, is_age: bool) -> tuple[float | None, float | None]:
    """Return numeric (limit, limit_high), converting age rules into years."""
    lim = rule.get("limit")
    lim_hi = rule.get("limit_high")
    factor = _age_unit_factor(rule.get("unit")) if is_age else 1.0
    lo = float(lim) * factor if lim is not None else None
    hi = float(lim_hi) * factor if lim_hi is not None else None
    return lo, hi


# Compatible unit sets (case-insensitive) for direct numeric comparison.
# For eGFR, "mL/min" and None on explicit eGFR rules are retained as 1:1 clinical shorthand
# per Part 1a/Part 6 (displaying unit_in_quote verbatim without assuming 1.73), while
# dimensionally distinct units (for example mL/kg*min, mL/min/m2, cc/hr, mL, mg/min/1.73m2)
# and potassium "mEq/dL" (10x concentration difference) are routed to CAN'T TELL.
_COMPATIBLE_UNITS: dict[str, frozenset[str]] = {
    "egfr": frozenset({"ml/min/1.73m2", "ml/min/1.732m2", "ml/min"}),
    "creatinine_clearance": frozenset({"ml/min", "cc/min"}),
    "potassium": frozenset({"mmol/l", "meq/l"}),
    "lvef": frozenset({"%"}),
    "sbp": frozenset({"mmhg"}),
    "dbp": frozenset({"mmhg"}),
    "age": frozenset({"years", "year", "months", "month", "mo", "weeks", "week", "wk", "days", "day"}),
}


def _is_compatible_unit(measure: str, unit: Any) -> bool:
    """Return True iff `unit` is absent or directly comparable for `measure`."""
    if unit is None or str(unit).strip() == "":
        return True
    allowed = _COMPATIBLE_UNITS.get(measure)
    if allowed is None:
        return True
    return str(unit).strip().lower() in allowed


def _rule_excludes(rule: dict[str, Any], value: float, *, is_age: bool = False) -> bool:
    """Return True iff an unconditional numeric rule excludes `value`."""
    if rule.get("is_conditional_or_alternative"):
        return False
    comp = rule.get("comparison")
    lo, hi = _norm_rule_limits(rule, is_age=is_age)
    if comp is None or lo is None:
        return False
    matched = _value_matches_comparison(float(value), str(comp), lo, hi)
    side = rule.get("side")
    if side == "must_not_have":
        return matched
    if side == "must_have":
        return not matched
    return False


def _find_excluding_rule(
    exact_rules: list[dict[str, Any]],
    value: float,
    *,
    is_age: bool = False,
) -> dict[str, Any] | None:
    """Evaluate unconditional exclusions and mandatory/alternative inclusion criteria.

    - Step A: Any unconditional must_not_have rule matching `value` excludes it immediately.
    - Step B: Mandatory unconditional must_have rules (`is_alternative_pathway` falsy) are
      evaluated with logical AND: failing any mandatory clause returns that rule.
    - Step C: Explicit alternative pathways (`is_alternative_pathway` truthy) are grouped by
      clause (`start_char`) with valid lower+upper bounds paired inside a clause. `value`
      passes iff at least one alternative pathway passes; otherwise return the first failing rule.
    """
    uncond = [r for r in exact_rules if not r.get("is_conditional_or_alternative")]
    for rule in uncond:
        if rule.get("side") == "must_not_have" and _rule_excludes(rule, value, is_age=is_age):
            return rule

    must_have = [
        r
        for r in uncond
        if r.get("side") == "must_have" and r.get("comparison") is not None and r.get("limit") is not None
    ]
    if not must_have:
        return None

    mandatory = [r for r in must_have if not r.get("is_alternative_pathway")]
    for rule in mandatory:
        if _rule_excludes(rule, value, is_age=is_age):
            return rule

    alternatives = [r for r in must_have if r.get("is_alternative_pathway")]
    if not alternatives:
        return None

    by_clause: dict[Any, list[dict[str, Any]]] = {}
    for r in alternatives:
        by_clause.setdefault(r.get("start_char"), []).append(r)

    def _is_valid_pair(c_lo: str, l_lo: float, c_hi: str, l_hi: float) -> bool:
        return (l_lo < l_hi) or (l_lo == l_hi and c_lo == ">=" and c_hi == "<=")

    raw_pathways: list[list[dict[str, Any]]] = []
    for cl_rules in by_clause.values():
        if len(cl_rules) == 2:
            c0, c1 = str(cl_rules[0].get("comparison")), str(cl_rules[1].get("comparison"))
            l0, _ = _norm_rule_limits(cl_rules[0], is_age=is_age)
            l1, _ = _norm_rule_limits(cl_rules[1], is_age=is_age)
            if l0 is not None and l1 is not None:
                if c0 in (">", ">=") and c1 in ("<", "<=") and _is_valid_pair(c0, l0, c1, l1):
                    raw_pathways.append([cl_rules[0], cl_rules[1]])
                    continue
                if c1 in (">", ">=") and c0 in ("<", "<=") and _is_valid_pair(c1, l1, c0, l0):
                    raw_pathways.append([cl_rules[1], cl_rules[0]])
                    continue
        for r in cl_rules:
            raw_pathways.append([r])

    seen_sig: set[tuple[tuple[str, float | None, float | None], ...]] = set()
    pathways: list[list[dict[str, Any]]] = []
    for pw in raw_pathways:
        sig = tuple(
            (str(r.get("comparison")), *_norm_rule_limits(r, is_age=is_age))
            for r in pw
        )
        if sig not in seen_sig:
            seen_sig.add(sig)
            pathways.append(pw)

    if len(pathways) == 2 and len(pathways[0]) == 1 and len(pathways[1]) == 1:
        r0, r1 = pathways[0][0], pathways[1][0]
        c0, c1 = str(r0.get("comparison")), str(r1.get("comparison"))
        l0, _ = _norm_rule_limits(r0, is_age=is_age)
        l1, _ = _norm_rule_limits(r1, is_age=is_age)
        if l0 is not None and l1 is not None:
            if c0 in (">", ">=") and c1 in ("<", "<=") and _is_valid_pair(c0, l0, c1, l1):
                pathways = [[r0, r1]]
            elif c1 in (">", ">=") and c0 in ("<", "<=") and _is_valid_pair(c1, l1, c0, l0):
                pathways = [[r1, r0]]

    first_fail: dict[str, Any] | None = None
    for pw in pathways:
        pw_fail: dict[str, Any] | None = None
        for r in pw:
            if _rule_excludes(r, value, is_age=is_age):
                pw_fail = r
                break
        if pw_fail is None:
            return None
        if first_fail is None:
            first_fail = pw_fail
    return first_fail


def _find_triggered_conditional_rule(
    exact_rules: list[dict[str, Any]],
    value: float,
    *,
    is_age: bool = False,
) -> dict[str, Any] | None:
    """Return a conditional rule triggered by `value` (so caller returns CAN'T TELL, not RULE)."""
    cond_rules = [
        r
        for r in exact_rules
        if r.get("is_conditional_or_alternative")
        and r.get("comparison") is not None
        and r.get("limit") is not None
    ]
    if not cond_rules:
        return None
    for r in cond_rules:
        if r.get("side") == "must_not_have":
            lo, hi = _norm_rule_limits(r, is_age=is_age)
            if lo is not None and _value_matches_comparison(float(value), str(r.get("comparison")), lo, hi):
                return r
    has_uncond_must_have = any(
        (not r.get("is_conditional_or_alternative")) and r.get("side") == "must_have"
        for r in exact_rules
    )
    if not has_uncond_must_have:
        cond_mh = [r for r in cond_rules if r.get("side") == "must_have"]
        if cond_mh:
            any_pass = False
            for r in cond_mh:
                lo, hi = _norm_rule_limits(r, is_age=is_age)
                if lo is not None and _value_matches_comparison(float(value), str(r.get("comparison")), lo, hi):
                    any_pass = True
                    break
            if not any_pass:
                return cond_mh[0]
    return None


def _lookup_benchmark(
    nhanes: dict[str, Any] | None,
    group_family: str,
    group_key: str,
) -> dict[str, Any] | None:
    """Return NCHS-reliable benchmark dict if available and unsuppressed."""
    if not nhanes:
        return None
    shares = (nhanes.get("hf_demographic_shares") or {}).get(group_family) or {}
    entry = shares.get(group_key)
    if not isinstance(entry, dict):
        return None
    if entry.get("suppressed") or entry.get("estimate") is None:
        return None
    return entry


def _compare_us_count(
    *,
    count: int | float,
    total: int | float,
    us_only: bool,
    benchmark: dict[str, Any] | None,
    benchmark_note: str | None = None,
) -> tuple[str, str, dict[str, Any] | None]:
    """Classify a valid (count, total) pair into TOOK PART, FEW, or CAN'T TELL."""
    c_int = int(round(float(count)))
    t_int = int(round(float(total)))
    if t_int <= 0:
        return "CAN'T TELL", "table total is zero or missing", None
    share = c_int / t_int
    cp_lo, cp_hi = clopper_pearson_ci(c_int, t_int)
    if not us_only:
        if c_int == 0:
            return (
                "CAN'T TELL",
                "0 enrolled; no fair comparison here (study has sites outside the US or none listed)",
                {"trial_share": share, "trial_ci_low": cp_lo, "trial_ci_high": cp_hi},
            )
        return (
            "TOOK PART",
            "no fair comparison here (study has sites outside the US or none listed)",
            {"trial_share": share, "trial_ci_low": cp_lo, "trial_ci_high": cp_hi},
        )
    if benchmark is None:
        if c_int == 0:
            return (
                "CAN'T TELL",
                "0 enrolled; no sound US benchmark available for this group",
                {"trial_share": share, "trial_ci_low": cp_lo, "trial_ci_high": cp_hi},
            )
        return (
            "TOOK PART",
            "no sound US benchmark available for this group",
            {"trial_share": share, "trial_ci_low": cp_lo, "trial_ci_high": cp_hi},
        )

    b_est = float(benchmark["estimate"])
    b_lo = float(benchmark["ci_low"])
    b_hi = float(benchmark["ci_high"])
    comp_meta = {
        "trial_share": round(share, 6),
        "trial_ci_low": round(cp_lo, 6),
        "trial_ci_high": round(cp_hi, 6),
        "benchmark_source": "CDC NHANES 2011-2023 US adults >=20 with self-reported heart failure",
        "benchmark_share": round(b_est, 6),
        "benchmark_ci_low": round(b_lo, 6),
        "benchmark_ci_high": round(b_hi, 6),
        "benchmark_note": benchmark_note,
    }
    if c_int == 0 or (share < 0.80 * b_est and cp_hi < b_lo):
        reason = (
            "0 enrolled in a US-only study"
            if c_int == 0
            else "US-only study share is below 80% of the US heart failure benchmark and upper 95% interval is below benchmark lower bound"
        )
        return "FEW", reason, comp_meta
    return "TOOK PART", "US-only study compared with US heart failure benchmark", comp_meta


def place_trial(
    trial_bundle: dict[str, Any],
    characteristic: str,
    value: Any,
    *,
    nhanes: dict[str, Any] | None = None,
    turned_away_gap: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Place one trial for one single characteristic value.

    `trial_bundle` holds keys:
      - trial: row from trials.json
      - rules: list of rule rows for this trial from rules.json
      - took_part: row from took_part.json
      - has_qualitative_renal_exclusion: bool (optional)
    """
    trial = trial_bundle["trial"]
    rules: list[dict[str, Any]] = trial_bundle.get("rules") or []
    took_part = trial_bundle["took_part"]
    nct_id = trial["nct_id"]
    us_only = bool(trial.get("us_only"))
    has_results = bool(trial.get("has_results"))

    base: dict[str, Any] = {
        "nct_id": nct_id,
        "characteristic": characteristic,
        "value": value,
        "state": None,
        "detail_label": None,
        "count": None,
        "total": None,
        "quote": None,
        "rule_measure": None,
        "rule_comparison": None,
        "rule_limit": None,
        "rule_unit": None,
        "comparison": None,
        "bracket_label": None,
        "bracket_width_years": None,
        "note": None,
        "turned_away_gap": turned_away_gap,
    }

    # 1. Continuous lab / physiological measures.
    if characteristic in LAB_CHARACTERISTICS:
        num_val = float(value)
        rule_measure = _CHAR_TO_RULE_MEASURE[characteristic]
        exact_rules = [r for r in rules if r.get("measure") == rule_measure]
        compat_rules = [r for r in exact_rules if _is_compatible_unit(rule_measure, r.get("unit"))]
        incompat_rules = [r for r in exact_rules if not _is_compatible_unit(rule_measure, r.get("unit"))]
        excl_rule = _find_excluding_rule(compat_rules, num_val, is_age=False)
        if excl_rule is not None:
            r_unit = excl_rule.get("unit_in_quote") if excl_rule.get("unit_in_quote") is not None else excl_rule.get("unit")
            base.update({
                "state": "RULE",
                "detail_label": "excluded by posted rule",
                "quote": excl_rule.get("quote"),
                "rule_measure": excl_rule.get("measure"),
                "rule_comparison": excl_rule.get("comparison"),
                "rule_limit": excl_rule.get("limit"),
                "rule_unit": r_unit,
                "note": f"Posted {excl_rule.get('section')} rule ({excl_rule.get('side')}): {excl_rule.get('comparison')} {excl_rule.get('limit')} {r_unit or 'no unit written in quote'}".strip(),
            })
            return base

        # Conditional rules triggered by this value return CAN'T TELL rather than RULE or NOT REPORTED.
        cond_hit = _find_triggered_conditional_rule(compat_rules, num_val, is_age=False)
        if cond_hit is not None:
            c_unit = cond_hit.get("unit_in_quote") if cond_hit.get("unit_in_quote") is not None else cond_hit.get("unit")
            base.update({
                "state": "CAN'T TELL",
                "detail_label": "conditional rule depends on other factors",
                "quote": cond_hit.get("quote"),
                "rule_measure": cond_hit.get("measure"),
                "rule_comparison": cond_hit.get("comparison"),
                "rule_limit": cond_hit.get("limit"),
                "rule_unit": c_unit,
                "note": (
                    f"Conditional rule ({cond_hit.get('condition_note') or 'extra condition'}): "
                    "cannot tell from this characteristic alone."
                ),
            })
            return base

        if incompat_rules:
            bad_rule = incompat_rules[0]
            bad_unit = bad_rule.get("unit_in_quote") if bad_rule.get("unit_in_quote") is not None else bad_rule.get("unit")
            base.update({
                "state": "CAN'T TELL",
                "detail_label": "rule unit is incompatible or ambiguous",
                "quote": bad_rule.get("quote"),
                "rule_measure": bad_rule.get("measure"),
                "rule_comparison": bad_rule.get("comparison"),
                "rule_limit": bad_rule.get("limit"),
                "rule_unit": bad_unit,
                "note": f"Posted rule uses unit '{bad_unit}', which cannot be compared directly with this input.",
            })
            return base

        # Check kidney fallback ambiguity: if querying eGFR and NO unconditional eGFR rule exists,
        # but a CrCl rule or qualitative renal exclusion exists, return CAN'T TELL.
        uncond_exact = [r for r in compat_rules if not r.get("is_conditional_or_alternative")]
        if characteristic == "kidney" and not uncond_exact:
            crcl_rules = sorted(
                (r for r in rules if r.get("measure") == "creatinine_clearance"),
                key=lambda r: bool(r.get("is_conditional_or_alternative")),
            )
            if crcl_rules:
                crcl_unit = crcl_rules[0].get("unit_in_quote") if crcl_rules[0].get("unit_in_quote") is not None else crcl_rules[0].get("unit")
                base.update({
                    "state": "CAN'T TELL",
                    "detail_label": "rule uses creatinine clearance, not eGFR",
                    "quote": crcl_rules[0].get("quote"),
                    "rule_measure": "creatinine_clearance",
                    "rule_comparison": crcl_rules[0].get("comparison"),
                    "rule_limit": crcl_rules[0].get("limit"),
                    "rule_unit": crcl_unit,
                    "note": "Creatinine clearance (mL/min) is not converted to eGFR (mL/min/1.73 m2).",
                })
                return base
            if trial_bundle.get("has_qualitative_renal_exclusion"):
                base.update({
                    "state": "CAN'T TELL",
                    "detail_label": "qualitative kidney rule with no numeric limit",
                    "note": "Study text mentions excluding kidney disease or renal impairment without a numeric eGFR threshold.",
                })
                return base

        cond_notes = [r.get("condition_note") or r.get("quote") for r in compat_rules if r.get("is_conditional_or_alternative")]
        extra_note = (
            "Conditional or historical rule also present; not triggered by this value."
            if cond_notes
            else None
        )
        if not has_results:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "allowed, number not reported",
                "note": "Study still recruiting or has no posted results yet." + (f" {extra_note}" if extra_note else ""),
            })
            return base

        base.update({
            "state": "NOT REPORTED",
            "detail_label": "allowed, number not reported",
            "note": (
                "No unconditional posted rule blocks this value, and registry results do not report "
                "how many enrolled participants had a value near it."
                + (f" {extra_note}" if extra_note else "")
            ),
        })
        return base

    # 2. Age (years, converting any rule in months/weeks/days).
    if characteristic == "age":
        age_val = float(value)
        age_rules = [r for r in rules if r.get("measure") == "age"]
        compat_age = [r for r in age_rules if _is_compatible_unit("age", r.get("unit"))]
        incompat_age = [r for r in age_rules if not _is_compatible_unit("age", r.get("unit"))]
        excl_age = _find_excluding_rule(compat_age, age_val, is_age=True)
        if excl_age is not None:
            a_unit = excl_age.get("unit_in_quote") if excl_age.get("unit_in_quote") is not None else excl_age.get("unit")
            base.update({
                "state": "RULE",
                "detail_label": "excluded by posted age rule",
                "quote": excl_age.get("quote"),
                "rule_measure": "age",
                "rule_comparison": excl_age.get("comparison"),
                "rule_limit": excl_age.get("limit"),
                "rule_unit": a_unit or "years",
                "note": "Free-text eligibility rule excludes this age.",
            })
            return base

        # Also check official structured CT.gov minimumAge / maximumAge fields.
        s_min = _parse_struct_age(trial.get("structured_min_age"))
        s_max = _parse_struct_age(trial.get("structured_max_age"))
        if s_min is not None and age_val < s_min:
            base.update({
                "state": "RULE",
                "detail_label": "excluded by posted minimum age",
                "quote": f"minimumAge: {trial.get('structured_min_age')}",
                "rule_measure": "age",
                "rule_comparison": ">=",
                "rule_limit": s_min,
                "rule_unit": "years",
                "note": "Structured ClinicalTrials.gov minimumAge field excludes this age.",
            })
            return base
        if s_max is not None and age_val > s_max:
            base.update({
                "state": "RULE",
                "detail_label": "excluded by posted maximum age",
                "quote": f"maximumAge: {trial.get('structured_max_age')}",
                "rule_measure": "age",
                "rule_comparison": "<=",
                "rule_limit": s_max,
                "rule_unit": "years",
                "note": "Structured ClinicalTrials.gov maximumAge field excludes this age.",
            })
            return base

        cond_age = _find_triggered_conditional_rule(compat_age, age_val, is_age=True)
        if cond_age is not None:
            ca_unit = cond_age.get("unit_in_quote") if cond_age.get("unit_in_quote") is not None else cond_age.get("unit")
            base.update({
                "state": "CAN'T TELL",
                "detail_label": "conditional age rule depends on other factors",
                "quote": cond_age.get("quote"),
                "rule_measure": "age",
                "rule_comparison": cond_age.get("comparison"),
                "rule_limit": cond_age.get("limit"),
                "rule_unit": ca_unit,
                "note": (
                    f"Conditional age rule ({cond_age.get('condition_note') or 'extra condition'}): "
                    "cannot tell from age alone."
                ),
            })
            return base

        if incompat_age:
            bad_age = incompat_age[0]
            bad_age_unit = bad_age.get("unit_in_quote") if bad_age.get("unit_in_quote") is not None else bad_age.get("unit")
            base.update({
                "state": "CAN'T TELL",
                "detail_label": "rule unit is incompatible or ambiguous",
                "quote": bad_age.get("quote"),
                "rule_measure": "age",
                "rule_comparison": bad_age.get("comparison"),
                "rule_limit": bad_age.get("limit"),
                "rule_unit": bad_age_unit,
                "note": f"Posted rule uses unit '{bad_age_unit}', which cannot be compared directly with age in years.",
            })
            return base

        if not has_results:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "study still recruiting, results not yet posted",
                "note": "No posted baseline age results yet.",
            })
            return base

        age_block = took_part.get("age") or {}
        if not age_block.get("has_categorical_groups"):
            status = age_block.get("age_report_status")
            detail = (
                "average age only; age groups not posted"
                if status == "reported_continuous_only"
                else f"age groups not posted ({status})"
            )
            base.update({
                "state": "NOT REPORTED",
                "detail_label": detail,
                "note": age_block.get("continuous_only_note"),
            })
            return base

        # Match posted half-open brackets [lo_years, hi_years).
        matching: list[dict[str, Any]] = []
        for b in age_block.get("brackets") or []:
            lo = b.get("lo_years")
            hi = b.get("hi_years")
            if lo is not None and age_val >= float(lo) and (hi is None or age_val < float(hi)):
                matching.append(b)
        if len(matching) != 1:
            base.update({
                "state": "CAN'T TELL",
                "detail_label": "posted age groups do not isolate this age clearly",
                "note": f"Matched {len(matching)} bracket(s) for age {age_val}.",
            })
            return base

        br = matching[0]
        lo = br.get("lo_years")
        hi = br.get("hi_years")
        width = br.get("width_years")
        cnt = br.get("count")
        total = age_block.get("table_total")
        label = br.get("label")
        # Catch-all brackets (e.g., ">= 18 years" or "18 to 85 years") cannot tell whether older adults took part.
        if (lo is not None and float(lo) < 50.0) and (hi is None or (width is not None and float(width) > 25.0)):
            base.update({
                "state": "CAN'T TELL",
                "detail_label": "age group is too wide to tell",
                "count": cnt,
                "total": total,
                "bracket_label": label,
                "bracket_width_years": width,
                "note": f"Posted bracket '{label}' spans too many years to isolate age {int(age_val)}.",
            })
            return base
        if cnt is None or total is None:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "bracket count not posted",
                "bracket_label": label,
                "bracket_width_years": width,
            })
            return base

        # Only apply US HF benchmark when the posted bracket matches an exact NHANES age bin.
        bench = None
        if lo == 65.0 and hi is None:
            bench = _lookup_benchmark(nhanes, "age_brackets", "65_plus")
        elif lo == 75.0 and hi is None:
            bench = _lookup_benchmark(nhanes, "age_brackets", "75_plus")
        elif lo == 65.0 and hi == 75.0:
            bench = _lookup_benchmark(nhanes, "age_brackets", "65_to_74")
        elif lo == 20.0 and hi == 65.0:
            bench = _lookup_benchmark(nhanes, "age_brackets", "20_to_64")

        state, reason, comp = _compare_us_count(
            count=cnt,
            total=total,
            us_only=us_only,
            benchmark=bench,
            benchmark_note=f"Matched posted bracket '{label}' (width {width} years)." if width is not None else f"Matched open-ended bracket '{label}'.",
        )
        base.update({
            "state": state,
            "detail_label": reason,
            "count": cnt,
            "total": total,
            "bracket_label": label,
            "bracket_width_years": width,
            "comparison": comp,
            "note": (
                f"Count is for the entire posted bracket '{label}' (width: "
                f"{'open upper band' if width is None else f'{width} years'}), not age {int(age_val)} alone."
            ),
        })
        return base

    # 3. Sex ("female" or "male").
    if characteristic == "sex":
        sex_key = str(value).strip().lower()
        if sex_key in ("woman", "women", "female", "f"):
            sex_key = "female"
        elif sex_key in ("man", "men", "male", "m"):
            sex_key = "male"
        struct_sex = str(trial.get("structured_sex") or "").upper()
        if (sex_key == "female" and struct_sex == "MALE") or (sex_key == "male" and struct_sex == "FEMALE"):
            base.update({
                "state": "RULE",
                "detail_label": f"study is restricted to {struct_sex.lower()} participants",
                "quote": f"sex: {struct_sex}",
                "rule_measure": "sex",
                "rule_comparison": "=",
                "rule_limit": None,
                "note": "Structured ClinicalTrials.gov sex eligibility excludes this group.",
            })
            return base
        if not has_results:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "study still recruiting, results not yet posted",
            })
            return base
        sex_block = took_part.get("sex") or {}
        if not sex_block.get("reported"):
            base.update({
                "state": "NOT REPORTED",
                "detail_label": f"sex not reported ({sex_block.get('sex_report_status')})",
            })
            return base
        entry = sex_block.get(sex_key) or {}
        cnt = entry.get("count")
        total = sex_block.get("known_total")
        if entry.get("state") == "category_not_listed" or cnt is None:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": f"{sex_key} row not listed in sex table",
                "total": total,
            })
            return base
        bench = _lookup_benchmark(nhanes, "sex", _SEX_MAP_TO_NHANES.get(sex_key, ""))
        state, reason, comp = _compare_us_count(
            count=cnt,
            total=total or 0,
            us_only=us_only,
            benchmark=bench,
        )
        base.update({
            "state": state,
            "detail_label": reason,
            "count": cnt,
            "total": total,
            "comparison": comp,
        })
        return base

    # 4. Race (OMB category key).
    if characteristic == "race":
        race_key = str(value).strip().lower()
        if not has_results:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "study still recruiting, results not yet posted",
            })
            return base
        race_block = took_part.get("race") or {}
        if not race_block.get("reported"):
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "race breakdown not reported",
            })
            return base
        entry = (race_block.get("groups") or {}).get(race_key) or {}
        cnt = entry.get("count")
        total = race_block.get("table_total")
        if entry.get("state") == "category_not_listed" or cnt is None:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "this race category was not listed as a row in the posted table",
                "total": total,
            })
            return base
        nh_key = _RACE_MAP_TO_NHANES.get(race_key)
        bench = _lookup_benchmark(nhanes, "race_ethnicity", nh_key) if nh_key else None
        bench_note = (
            "Caution: ClinicalTrials.gov race counts include Hispanic and non-Hispanic people together, "
            "while NHANES RIDRETH3 separates non-Hispanic race groups."
            if bench is not None
            else None
        )
        state, reason, comp = _compare_us_count(
            count=cnt,
            total=total or 0,
            us_only=us_only,
            benchmark=bench,
            benchmark_note=bench_note,
        )
        base.update({
            "state": state,
            "detail_label": reason,
            "count": cnt,
            "total": total,
            "comparison": comp,
            "note": bench_note,
        })
        return base

    # 5. Ethnicity.
    if characteristic == "ethnicity":
        eth_key = str(value).strip().lower()
        if not has_results:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "study still recruiting, results not yet posted",
            })
            return base
        eth_block = took_part.get("ethnicity") or {}
        if not eth_block.get("reported"):
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "ethnicity breakdown not reported",
            })
            return base
        entry = (eth_block.get("groups") or {}).get(eth_key) or {}
        cnt = entry.get("count")
        total = eth_block.get("table_total")
        if entry.get("state") == "category_not_listed" or cnt is None:
            base.update({
                "state": "NOT REPORTED",
                "detail_label": "this ethnicity category was not listed as a row in the posted table",
                "total": total,
            })
            return base
        bench = _lookup_benchmark(nhanes, "race_ethnicity", "hispanic_latino") if eth_key == "hispanic_latino" else None
        state, reason, comp = _compare_us_count(
            count=cnt,
            total=total or 0,
            us_only=us_only,
            benchmark=bench,
        )
        base.update({
            "state": state,
            "detail_label": reason,
            "count": cnt,
            "total": total,
            "comparison": comp,
        })
        return base

    raise ValueError(f"Unsupported characteristic: {characteristic!r}")


def build_example_payload(
    bundles_by_id: dict[str, dict[str, Any]],
    *,
    nhanes: dict[str, Any] | None = None,
    turned_away_gap: dict[str, Any] | None = None,
    target_nct_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Build export/v1/example.json for the app's worked example patient.

    Patient characteristics checked strictly one at a time:
      - woman (sex = female)
      - age 78 (age = 78)
      - LVEF 32% (lvef = 32)
      - kidney number 23 then 29 (kidney = 23, kidney = 29)
      - potassium 4.6 then 4.7 (potassium = 4.6, potassium = 4.7)
    """
    queries: list[tuple[str, str, Any]] = [
        ("sex_female", "sex", "female"),
        ("age_78", "age", 78),
        ("lvef_32", "lvef", 32),
        ("kidney_23", "kidney", 23),
        ("kidney_29", "kidney", 29),
        ("potassium_4_6", "potassium", 4.6),
        ("potassium_4_7", "potassium", 4.7),
    ]
    ncts = target_nct_ids or sorted(bundles_by_id)
    results_by_trial: dict[str, dict[str, Any]] = {}
    for nct in ncts:
        bundle = bundles_by_id[nct]
        results_by_trial[nct] = {
            q_label: place_trial(bundle, ch, val, nhanes=nhanes, turned_away_gap=turned_away_gap)
            for q_label, ch, val in queries
        }
    return {
        "schema_version": "like_you_example/1.0",
        "description": (
            "Worked single-characteristic example checks (never combined into one score). "
            "FINEARTS-HF (NCT04435626) gives RULE for LVEF 32, RULE for kidney 23, "
            "and NOT REPORTED (allowed, number not reported) for kidney 29."
        ),
        "queries": [
            {"label": q_label, "characteristic": ch, "value": val}
            for q_label, ch, val in queries
        ],
        "turned_away_gap": turned_away_gap,
        "trials": results_by_trial,
    }
