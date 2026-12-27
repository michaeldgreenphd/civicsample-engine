"""Company spelling and role selection in the Industry generator."""

import pytest

import generate_industry_sponsors as gis


@pytest.mark.parametrize(("registered", "expected"), [
    ("Octapharma", "Octapharma"),
    ("Avid Radiopharmaceuticals", "Avid Radiopharmaceuticals"),
    ("Italfarmaco", "Italfarmaco"),
    ("AMAG Pharmaceuticals", "AMAG"),
    ("Example USA", "Example USA"),
    ("Yakult U.S.A.", "Yakult U.S.A."),
    ("Example ASA", "Example ASA"),
    ("Example CASA", "Example CASA"),
    ("Example-Pharma", "Example-Pharma"),
    ("Example/SA", "Example/SA"),
    ("Example U.S.A., Inc.", "Example U.S.A."),
    ("Example ASA, Ltd.", "Example ASA"),
    ("Octapharma AG", "Octapharma"),
    ("Example Medical,Inc.", "Example Medical"),
    ("  Example   Medical,\tCompany  LLC ", "Example Medical"),
    ("Example Medical Co., Ltd.", "Example Medical"),
    ("Example Medical S.A.", "Example Medical"),
    ("Example Medical A/S", "Example Medical"),
    ("Example Medical, s.p.a.", "Example Medical"),
    ("Example Medical L.L.C.", "Example Medical"),
    ("Example Medical pharma", "Example Medical"),
    ("Example Medical PHARMACEUTICAL", "Example Medical"),
    ("AG", "AG"),
    ("Company Ltd", "Company"),
    ("", ""),
])
def test_removes_only_separate_endings(registered, expected):
    assert gis.strip_legal_suffix(registered) == expected
    assert gis.canon_sponsor(registered) == expected


@pytest.mark.parametrize("via_lead", [True, False])
def test_preserve_registered_spellings_for_the_privacy_screen(via_lead):
    name = "Octapharma AG"
    record = {
        "sponsor_class": "INDUSTRY" if via_lead else "OTHER",
        "lead_sponsor_name": name if via_lead else "Example University",
        "collaborators": [
            {"name": "Other Medical", "class": "INDUSTRY"},
            {"name": name, "class": "INDUSTRY"},
        ],
    }
    company, lead = gis.assign_industry_company(record)
    assert (company, lead) == ("Octapharma", via_lead)
    assert gis.industry_company_literals(record, company) == [name]
