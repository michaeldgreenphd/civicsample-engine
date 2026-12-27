"""Part 5: Build like_you/human_check.csv for manual human review (blank human columns)."""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = REPO_ROOT / "like_you" / "export" / "v1" / "rules.json"
OUT_CSV = REPO_ROOT / "like_you" / "human_check.csv"
SEED = 20261231

QUOTAS: tuple[tuple[str, tuple[str, ...], int], ...] = (
    ("kidney", ("egfr", "creatinine_clearance"), 25),
    ("lvef", ("lvef",), 15),
    ("potassium", ("potassium",), 10),
    ("blood_pressure", ("sbp", "dbp"), 10),
)

MEASURE_LABEL: dict[str, str] = {
    "egfr": "eGFR",
    "creatinine_clearance": "creatinine clearance",
    "lvef": "left ventricular ejection fraction",
    "potassium": "blood potassium",
    "sbp": "systolic blood pressure",
    "dbp": "diastolic blood pressure",
}

OP_PHRASE: dict[str, str] = {
    "<": "below",
    "<=": "at or below",
    ">": "above",
    ">=": "at or above",
    "=": "equal to",
}

HEADERS: tuple[str, ...] = (
    "study_number",
    "link",
    "exact_quote",
    "what_the_reader_took",
    "right_or_wrong",
    "the_correct_value",
    "who_checked",
    "date",
)


def _fmt_num(val: Any) -> str:
    if val is None:
        return ""
    num = float(val)
    return str(int(num)) if num.is_integer() else f"{num:g}"


def summarize_rule_plain(rule: dict[str, Any]) -> str:
    """Format one rule row as a single plain-English sentence using unit_in_quote only."""
    measure = MEASURE_LABEL.get(rule["measure"], rule["measure"])
    side_phrase = "Participants must have" if rule["side"] == "must_have" else "Study excludes participants with"
    comp = rule["comparison"]
    if comp == "between" and rule.get("limit_high") is not None:
        bound_phrase = f"between {_fmt_num(rule.get('limit'))} and {_fmt_num(rule.get('limit_high'))}"
    else:
        bound_phrase = f"{OP_PHRASE.get(comp, comp)} {_fmt_num(rule.get('limit'))}"

    uq = rule.get("unit_in_quote")
    if uq is None or not str(uq).strip():
        unit_phrase = "with no unit written in the quote"
    else:
        clean_uq = str(uq).replace("\\", "").strip()
        unit_phrase = clean_uq

    qualifiers: list[str] = []
    if rule.get("is_conditional_or_alternative"):
        note = str(rule.get("condition_note") or "").strip().rstrip(". (")
        qualifiers.append(f"conditional ({note})" if note else "conditional")
    elif rule.get("is_alternative_pathway"):
        qualifiers.append("one alternative pathway")

    sec = rule.get("section") or "unheaded"
    tail = f" [{', '.join(qualifiers)}; {sec} section]" if qualifiers else f" [{sec} section]"
    if unit_phrase == "%":
        return f"{side_phrase} {measure} {bound_phrase}%{tail}."
    if unit_phrase.startswith("with "):
        return f"{side_phrase} {measure} {bound_phrase} {unit_phrase}{tail}."
    return f"{side_phrase} {measure} {bound_phrase} {unit_phrase}{tail}."


def build_human_check() -> list[dict[str, str]]:
    """Sample 60 rule rows with fixed seed and write like_you/human_check.csv."""
    rules = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    rng = random.Random(SEED)
    rows: list[dict[str, str]] = []

    for group_name, measures, quota in QUOTAS:
        pool = sorted(
            (r for r in rules if r["measure"] in measures),
            key=lambda r: (r["nct_id"], r["measure"], r["start_char"], r["end_char"]),
        )
        if len(pool) < quota:
            raise RuntimeError(f"Group {group_name} has only {len(pool)} rules, need {quota}")
        picked = rng.sample(pool, quota)
        for r in picked:
            rows.append({
                "study_number": r["nct_id"],
                "link": f"https://clinicaltrials.gov/study/{r['nct_id']}",
                "exact_quote": r["quote"],
                "what_the_reader_took": summarize_rule_plain(r),
                "right_or_wrong": "",
                "the_correct_value": "",
                "who_checked": "",
                "date": "",
            })

    with OUT_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(HEADERS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {OUT_CSV}: {len(rows)} rows (seed={SEED})")
    return rows


def main() -> None:
    """CLI entrypoint for building like_you/human_check.csv."""
    build_human_check()


if __name__ == "__main__":
    main()
