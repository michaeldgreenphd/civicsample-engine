"""Fictional examples for verbatim QTc evidence. No participant records are used."""
from __future__ import annotations

import pytest

from eligibility import extract_qtc_pairs, parse_eligibility_sections, parse_eligibility_text


@pytest.mark.parametrize("separator", [" or ", " / ", ", ", " and ", ", or ", "; "])
@pytest.mark.parametrize("measure", ["QTc", "QTcB", "QTcF"])
def test_quoted_pairs_preserve_offsets_in_the_original_text(measure: str, separator: str) -> None:
    first = rf"{measure} \<= 438.5 msec for women"
    second = "≤ 489 ms for men"
    text = "Inclusion Criteria:\r\n- Visit 7 ✔\r\n- " + first + separator + second + "."
    ((left, right),) = extract_qtc_pairs(parse_eligibility_sections(text))
    assert (left.measure, left.comparison, left.value_ms, left.group_text) == (measure, r"\<=", 438.5, "women")
    assert (right.measure, right.comparison, right.value_ms, right.group_text) == (None, "≤", 489, "men")
    for reading, expected in ((left, first), (right, second)):
        assert reading.verbatim_text == expected
        assert text[reading.start_char:reading.end_char] == expected


@pytest.mark.parametrize("noun", ["participants", "subjects", "patients", "adults", "individuals", "volunteers"])
def test_qualified_group_keeps_its_full_quote(noun: str) -> None:
    left = f"QTcB > 431 ms in female {noun}"
    right = f"> 461 ms (male {noun})"
    ((a, b),) = extract_qtc_pairs(parse_eligibility_sections(left + " and " + right))
    assert (a.verbatim_text, b.verbatim_text) == (left, right)
    assert (a.group_text, b.group_text) == ("female", "male")


def test_repeated_measure_and_group_words_before_the_number() -> None:
    text = ("Exclusion Criteria:\n"
            "* QTcB for males > 492 milliseconds, qtcb for females > 432 milliseconds\n"
            "* QTc ≥ 454 ms (Female) or ≥ 454 ms (Male)")
    one, two = extract_qtc_pairs(parse_eligibility_sections(text))
    assert [(a.measure, a.value_ms, a.group_text) for a in one] == [
        ("QTcB", 492, "males"), ("qtcb", 432, "females"),
    ]
    assert [(b.value_ms, b.group_text) for b in two] == [(454, "Female"), (454, "Male")]
    for reading in (*one, *two):
        assert text[reading.start_char:reading.end_char] == reading.verbatim_text


@pytest.mark.parametrize("text", [
    None, "",
    "QTcB > 432 ms for men",                                  # no second comparison
    "QTc > 483 ms for men and > 487 ms for males",            # same words in a different form
    "QTc > 494 ms for women or > 429 ms",                     # incomplete group information
    "QTc > 494 ms or > 429 ms for men",
    "QTc > 497 ms for women or > 441 for men",                # no second unit
    "QTc > 497 for women or > 441 ms for men",
    "QTc > 497 ms for women or > 441 hours for men",          # different units
    "QTcF > 411 ms for men or QTcB > 418 ms for women",      # different corrections
    "QTc > 411 ms for men or heart rate > 418 ms for women",  # other measurement
    "QTc > 411 ms for men or\n- > 418 ms for women",          # different items
    "QTc > 411 ms for men. > 418 ms for women",               # separate sentences
    "QTc for men > 411 ms for women or > 418 ms for males",   # conflicting words
    "QTc > 423 ms for women and < 408 ms for membership",    # partial word
    "QTc > 423 ms for women or > 1441 ms for men",            # outside engine token grammar
    "QTc > 423 ms for women or > 410 ms (men",                # incomplete parentheses
    "QTc > 411 ms for men or QTc > 418 ms for women or > 488 ms for men",
])
def test_do_not_complete_a_missing_or_ambiguous_pair(text: str | None) -> None:
    assert extract_qtc_pairs(parse_eligibility_sections(text)) == ()


@pytest.mark.parametrize("continuation", [
    " or > 440 for women",
    " or > 1440 ms for women",
    " and QTc ≥ 44 ms for women",
    ", or QTc (women) < 440 seconds",
    r" / for women \> 440",
    "; QTcF > 440",
])
def test_do_not_truncate_a_list_at_an_incomplete_third_comparison(continuation: str) -> None:
    prefix = "QTc > 423 ms for women or > 410 ms for men"
    assert extract_qtc_pairs(parse_eligibility_sections(prefix + continuation)) == ()


def test_a_different_measure_after_the_pair_is_not_a_third_qtc_comparison() -> None:
    pair = "QTc > 423 ms for women or > 410 ms for men"
    ((left, right),) = extract_qtc_pairs(parse_eligibility_sections(pair + " and heart rate > 100"))
    assert (left.value_ms, right.value_ms) == (423, 410)


def test_separate_pairs_keep_their_order_without_reusing_a_name() -> None:
    text = ("QTcF < 413 ms for women and QTcF < 476 ms for men. "
            "At a later visit QTcB > 488 ms in males or > 451 ms in females.")
    pairs = extract_qtc_pairs(parse_eligibility_sections(text))
    assert [(a.measure, b.measure) for a, b in pairs] == [("QTcF", "QTcF"), ("QTcB", None)]
    assert pairs[0][1].end_char < pairs[1][0].start_char


def test_opt_in_reader_leaves_the_existing_assessment_alone() -> None:
    document = parse_eligibility_text("Inclusion Criteria:\n- QTcF ≤ 427 ms in women or ≤ 413 ms in men")
    before = document.to_dict()
    assert before["domains"]["cardiac_function"]["extracted_thresholds"] == {"qtc_max_ms": 427}
    ((left, right),) = extract_qtc_pairs(document.sectioned)
    assert (left.value_ms, right.value_ms) == (427, 413)
    assert document.to_dict() == before
