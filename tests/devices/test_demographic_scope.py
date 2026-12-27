"""Exercise the proposed sidecar without connecting it to production data."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[2] / "docs/astra/demographic_scope"
SCHEMA = json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))
EXAMPLES = json.loads((ROOT / "examples.json").read_text(encoding="utf-8"))


def validate(rows: list[dict[str, Any]]) -> None:
    validator = Draft202012Validator(SCHEMA)
    seen = set()
    for row in rows:
        validator.validate(row)
        key = tuple(row[k] for k in ("submission_number", "source_sha256", "cohort_id", "field"))
        if key in seen:
            raise ValueError("duplicate key")
        seen.add(key)
        unknown, total = row["unknown_count"], row["denominator"]
        if unknown is not None and total is not None and unknown > total:
            raise ValueError("unknown count exceeds denominator")


def test_examples() -> None:
    Draft202012Validator.check_schema(SCHEMA)
    assert len(EXAMPLES) == 3
    validate(EXAMPLES)
    validate([dict(EXAMPLES[0], submission_number="P990001/S021", field="age",
                   denominator=None, unknown_count=None, unit=None)])


@pytest.mark.parametrize("change", [
    {"scope": "subgroup"}, {"denominator": 0}, {"unknown_count": -1},
    {"unit": None}, {"quote": "word " * 40 + "word"}, {"page": ""},
    {"reported": "N"}, {"field": "country"}, {"unknown": 0},
])
def test_malformed(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        validate([EXAMPLES[0] | change])


def test_cross_field_checks() -> None:
    with pytest.raises(ValueError, match="exceeds"):
        validate([dict(EXAMPLES[0], unknown_count=121)])
    with pytest.raises(ValueError, match="duplicate"):
        validate(EXAMPLES * 2)
