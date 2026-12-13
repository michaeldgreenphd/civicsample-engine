"""The individual-sponsor rule (sponsors/individual_sponsors.py) and its use in
the industry list (scripts/generate_industry_sponsors.py shown_companies).

Every name here is invented. A real person's name never belongs in this file.
"""
from __future__ import annotations

import csv
import pathlib
from typing import Any

import pytest

import generate_industry_sponsors as gis
from sponsors import individual_sponsors as ind


# ── the screen ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,expected", [
    ("Jane Example, MD", "degree"),
    ("Jane Example, M.D.", "degree"),
    ("Example, Jane, PhD", "degree"),
    ("Dr. Jane Example", "title"),
    ("Professor Example", "title"),
    ("Jane Example", "name_shape"),
    ("Jane Q. Example", "name_shape"),
    ("Jane Q Example", "name_shape"),
    ("Ana de la Ejemplo", "name_shape"),
    ("Ásdís Dæmisdóttir", "name_shape"),          # letters outside ASCII
    ("Anne-Marie O'Example", "name_shape"),
    ("Sam McExample", "name_shape"),
    ("JANE EXAMPLE", "name_shape"),              # all capitals, read in title case
])
def test_the_screen_flags_names_that_read_as_a_person(name: str, expected: str) -> None:
    assert ind.screen(name) == expected


@pytest.mark.parametrize("name", [
    "Examplecorp",                               # one word
    "Example Widgets Incorporated",              # organization word
    "Example Medical Devices",
    "Example Pharma",
    "Example Labs",
    "Example AG",                                # legal-form suffix
    "Example S.A.",
    "Example & Sample",                          # a character no personal name carries
    "Example 2000",
    "Example Nordic",                            # a regional subsidiary
    "Example Sample Widget Gadget Thing",        # five words
    "EXA",
    "Dr. Example Laboratories",                  # a title, but an organization word too
    "",
])
def test_the_screen_passes_names_that_read_as_an_organization(name: str) -> None:
    assert ind.screen(name) is None


def test_the_screen_reads_every_registered_form_behind_a_shown_name() -> None:
    # The industry build strips "Inc" before grouping, so "Example Widgets"
    # is shown; the registered form carries the suffix that marks a company.
    assert ind.screen("Example Widgets") == "name_shape"
    assert ind.screen("Example Widgets", ["Example Widgets, Inc."]) is None
    # A degree on any registered form flags the shown name.
    assert ind.screen("Jane Example", ["Jane Example, MD"]) == "degree"


def test_normalize_and_key_ignore_case_spacing_and_unicode_form() -> None:
    assert ind.normalize("  Jane   EXAMPLE ") == "jane example"
    composed, decomposed = "\u00c1sd\u00eds", "A\u0301sdi\u0301s"
    assert ind.name_key(composed) == ind.name_key(decomposed)
    assert ind.name_key("Jane Example") == ind.name_key("jane  example")
    assert len(ind.name_key("x")) == 64


# ── the reviewed list ────────────────────────────────────────────────────────

def _write(path: pathlib.Path, rows: list[list[str]], header: list[str] | None = None) -> str:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header or ["name_sha256", "decision", "name", "note"])
        w.writerows(rows)
    return str(path)


def test_the_committed_list_loads() -> None:
    reviews, sha = ind.load_reviews()
    assert len(sha) == 64
    assert all(r.name == "" for r in reviews.values() if r.state == ind.REVIEWED_PERSON)


def test_the_committed_list_keeps_the_flagged_top_ten_sponsor_listed() -> None:
    # On the 2026-11-22 records the screen flags one top-ten sponsor; without
    # this review the weekly build stops (shown_companies' top-ten guard).
    reviews, _ = ind.load_reviews()
    assert ind.screen("Boehringer Ingelheim") == "name_shape"
    assert ind.classify("Boehringer Ingelheim", [], reviews) == ind.REVIEWED_ORGANIZATION


def test_a_valid_list_loads_both_decisions(tmp_path: pathlib.Path) -> None:
    path = _write(tmp_path / "r.csv", [
        [ind.name_key("Jane Example"), "person", "", "registered as an individual"],
        [ind.name_key("Example Widgets"), "organization", "Example Widgets", "a device maker"],
    ])
    reviews, sha = ind.load_reviews(path)
    assert reviews[ind.name_key("Jane Example")].state == ind.REVIEWED_PERSON
    assert reviews[ind.name_key("Example Widgets")].state == ind.REVIEWED_ORGANIZATION
    assert sha == ind.hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


@pytest.mark.parametrize("row,message", [
    ([ind.name_key("Jane Example"), "person", "Jane Example", "why"], "must leave the name column empty"),
    ([ind.name_key("Example Widgets"), "organization", "Other Widgets", "why"], "does not hash"),
    ([ind.name_key("Example Widgets"), "organization", "Example Widgets", " "], "needs a note"),
    ([ind.name_key("Example Widgets"), "company", "Example Widgets", "why"], "decision must be one of"),
    (["not-a-digest", "person", "", "why"], "not a SHA-256"),
])
def test_a_bad_row_raises(tmp_path: pathlib.Path, row: list[str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ind.load_reviews(_write(tmp_path / "r.csv", [row]))


def test_a_name_reviewed_twice_raises_whatever_the_decisions(tmp_path: pathlib.Path) -> None:
    key = ind.name_key("Example Widgets")
    path = _write(tmp_path / "r.csv", [[key, "organization", "Example Widgets", "a"], [key, "person", "", "b"]])
    with pytest.raises(ValueError, match="reviewed twice"):
        ind.load_reviews(path)


def test_a_missing_column_raises(tmp_path: pathlib.Path) -> None:
    with pytest.raises(ValueError, match="missing columns"):
        ind.load_reviews(_write(tmp_path / "r.csv", [], header=["name_sha256", "decision", "name"]))


# ── states and labels ────────────────────────────────────────────────────────

def test_a_review_wins_over_the_screen_in_both_directions() -> None:
    reviews = {
        ind.name_key("Jane Example"): ind.Review(ind.name_key("Jane Example"), ind.REVIEWED_ORGANIZATION,
                                                 "Jane Example", "a brand name"),
        ind.name_key("Examplecorp"): ind.Review(ind.name_key("Examplecorp"), ind.REVIEWED_PERSON, "", "a person"),
    }
    assert ind.classify("Jane Example", [], reviews) == ind.REVIEWED_ORGANIZATION
    assert ind.classify("Examplecorp", [], reviews) == ind.REVIEWED_PERSON
    assert ind.classify("Sam Example", [], reviews) == ind.UNREVIEWED_CANDIDATE
    assert ind.classify("Example Pharma", [], reviews) == ind.NOT_SCREENED


def test_labels_keep_the_states_apart() -> None:
    assert ind.label("Jane Example", ind.REVIEWED_PERSON) == "Individual sponsor"
    assert ind.label("Jane Example", ind.REVIEWED_PERSON, pooled=True) == "Individual sponsors"
    assert ind.label("Jane Example", ind.UNREVIEWED_CANDIDATE) == "Name not shown (may be a person)"
    assert ind.label("Jane Example", ind.UNREVIEWED_CANDIDATE, pooled=True) == "Names not shown (may be people)"
    assert ind.label("Example Pharma", ind.NOT_SCREENED) == "Example Pharma"
    assert ind.label("Jane Example", ind.REVIEWED_ORGANIZATION) == "Jane Example"
    with pytest.raises(ValueError):
        ind.label("x", "collapsed")


# ── the industry list ────────────────────────────────────────────────────────

TOP = [f"Bigco{i}" for i in range(gis.TOP_N_SPONSORS)]


def _rows(extra: dict[str, tuple[int, list[str]]]) -> list[dict[str, Any]]:
    """100 - i trials for each top company, then `extra` {company: (n, registered forms)}."""
    rows = []
    for i, c in enumerate(TOP):
        rows += [{"company": c, "company_literals": [c + " Inc"]} for _ in range(100 - i)]
    for c, (n, forms) in extra.items():
        rows += [{"company": c, "company_literals": forms} for _ in range(n)]
    return rows


def test_hidden_names_pool_below_the_top_ten_and_counts_are_kept() -> None:
    rows = _rows({
        "Jane Example": (3, ["Jane Example"]),             # unreviewed candidate
        "Sam Sample": (2, ["Sam Sample, MD"]),              # reviewed person
        "Alex Placeholder": (4, ["Alex Placeholder"]),      # reviewed organization
        "Example Widgets": (5, ["Example Widgets, Inc."]),  # suffix on the registered form
        "Smallco": (1, ["Smallco Ltd"]),
    })
    reviews = {
        ind.name_key("Sam Sample"): ind.Review(ind.name_key("Sam Sample"), ind.REVIEWED_PERSON, "", "n"),
        ind.name_key("Alex Placeholder"): ind.Review(ind.name_key("Alex Placeholder"), ind.REVIEWED_ORGANIZATION,
                                                     "Alex Placeholder", "n"),
    }
    companies, company_n, shown, report = gis.shown_companies(rows, reviews, "f" * 64)
    assert companies[:10] == TOP and company_n[:10] == list(range(100, 90, -1))
    assert companies[10:] == ["Example Widgets", "Alex Placeholder", "Names not shown (may be people)",
                              "Individual sponsors", "Smallco"]
    assert company_n[10:] == [5, 4, 3, 2, 1]
    assert shown["Jane Example"] == "Names not shown (may be people)"
    assert shown["Sam Sample"] == "Individual sponsors"
    assert "Jane Example" not in companies and "Sam Sample" not in companies
    assert sum(company_n) == len(rows)
    assert report["companies_by_state"] == {"reviewed_person": 1, "reviewed_organization": 1,
                                            "unreviewed_candidate": 1, "not_screened": 12}
    assert report["trials_by_state"] == {"reviewed_person": 2, "reviewed_organization": 4,
                                         "unreviewed_candidate": 3, "not_screened": sum(range(91, 101)) + 6}
    assert report["reviews_sha256"] == "f" * 64 and report["companies_before_pooling"] == 15


def test_a_pooled_entry_never_enters_the_top_ten() -> None:
    # Five hidden names of 60 trials each rank below the top ten one by one;
    # pooled (300) they would beat every top company, and still list after them.
    many = {f"Jane{chr(97 + i)} Example": (60, [f"Jane{chr(97 + i)} Example"]) for i in range(5)}
    companies, company_n, _, _ = gis.shown_companies(_rows(many), {}, "0" * 64)
    assert companies[:10] == TOP
    assert companies[10:] == ["Names not shown (may be people)"] and company_n[10:] == [300]


def test_the_build_stops_rather_than_hide_a_top_ten_sponsor() -> None:
    rows = _rows({})
    rows += [{"company": "Jane Example", "company_literals": ["Jane Example"]} for _ in range(500)]
    with pytest.raises(ValueError, match="would hide 1 of the top 10"):
        gis.shown_companies(rows, {}, "0" * 64)
    key = ind.name_key("Jane Example")
    reviews = {key: ind.Review(key, ind.REVIEWED_ORGANIZATION, "Jane Example", "a brand name")}
    companies, _, _, _ = gis.shown_companies(rows, reviews, "0" * 64)
    assert companies[0] == "Jane Example"


def test_a_company_named_like_a_category_raises() -> None:
    rows = _rows({"Individual sponsors": (1, ["Individual sponsors"])})
    with pytest.raises(ValueError, match="named like a category label"):
        gis.shown_companies(rows, {}, "0" * 64)


def test_registered_forms_are_the_names_behind_the_assigned_company() -> None:
    lead = {"sponsor_class": "INDUSTRY", "lead_sponsor_name": "Example Widgets, Inc.", "collaborators": []}
    assert gis.industry_company_literals(lead, gis.canon_sponsor("Example Widgets, Inc.")) == ["Example Widgets, Inc."]
    collab = {"sponsor_class": "OTHER", "lead_sponsor_name": "Example University", "collaborators": [
        {"class": "INDUSTRY", "name": "Example Widgets Inc"},
        {"class": "INDUSTRY", "name": "Example Widgets, Inc."},
        {"class": "INDUSTRY", "name": "Zed Sample"},
        {"class": "OTHER", "name": "Example Widgets"},
    ]}
    company, via_lead = gis.assign_industry_company(collab)
    assert (company, via_lead) == ("Example Widgets", False)
    assert gis.industry_company_literals(collab, company) == ["Example Widgets Inc", "Example Widgets, Inc."]
