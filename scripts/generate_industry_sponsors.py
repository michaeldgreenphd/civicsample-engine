#!/usr/bin/env python3
"""
Generate data/industry_sponsors.json for the gated Industry Sponsor
Representation view (#industry).

Rebuilds, against this repository's own weekly ClinicalTrials.gov extraction,
the industry-sponsor female-enrollment analyses from the standalone R pipeline
(sex_gender_sponsor_models_standalone v8 + parsers.R):

  Cohort (mirrors the Rmd's Option 1 / Objective 2 chain as closely as this
  dataset allows):
    - interventional studies with posted results,
    - primary completion date on/after 2009-01-01 (FDAAA window),
    - not terminated,
    - sex reported with BOTH female and male counts > 0. The R pipeline
      restricts to eligibility "All" (mixed-sex) trials; this dataset does not
      carry the eligibility-sex field, so requiring both counts positive is
      the auditable proxy for excluding single-sex-eligibility trials.
    - percent female = 100 * female / (female + male). Explicit "unknown"
      counts are reported data and are kept OUT of the denominator and never
      folded into missing (the parsers.R contract). Non-participant unit
      tables are mitigated upstream: the extractor only converts percentage
      measures using participant-unit denominators (src/utils.py
      get_measure_denom), the analogue of restrict_to_participant_counts.

  Sponsor assignment (AACT sponsorCollaboratorsModule contract: leadSponsor ->
  role "lead", collaborators -> role "collaborator", each with class + name):
    - the lead sponsor's company when the lead is INDUSTRY,
    - else the alphabetically-first INDUSTRY collaborator (the Rmd's
      lead-first, min(company) fallback).
  Company canonicalization ports the Rmd's sponsor_recode tribble (first
  pattern wins, case-insensitive) with its legal-suffix stripper as the
  fallback. The AACT fork defines the field-extraction contract above but
  carries no company-grouping rules, so there is nothing to override.

  Condition categories: the primary and secondary categories are the keyword
  classifier's (src/condition_classifier.py), except that a trial the
  classifier leaves Other / Uncategorized takes the primary area, or the
  "No disease area" category, from the reviewed placements in
  condition_placements.json when it has one. "No disease area" carries no
  area covariate flag, as "Other" carries none
  (src/condition_placements.py; --no-placements turns this off for a
  before/after comparison). The output's condition_placements block records
  the file's sha256, its source, and how many trials moved and how.

  Outputs:
    - compact per-trial rows so the frontend can recompute the heatmap and
      time-trend medians under the dashboard's global filters,
    - the top-10 sponsor list (by cohort volume) + "Other Industry",
    - the full company list for the Sponsors menu, in which a sponsor that
      reads as an individual person is listed by category, not by name:
      "Individual sponsors" once a person has reviewed it, "Names not shown
      (may be people)" while the screen flags it and nobody has
      (sponsors/individual_sponsors.py, reviewed list
      sponsors/individual_sponsor_reviews.csv). The top ten are never
      hidden; the build stops instead. The individual_sponsors block records
      the counts by state, the screen version and the list's sha256,
    - the heatmap's condition axis (top secondary categories by volume,
      excluding sex-specific categories, mirroring the Rmd's exclusion of
      sex-specific conditions),
    - per-sponsor adjusted contrasts vs Other Industry: OLS of percent female
      on a sponsor indicator holding phase, log enrollment, completion year
      (centered at 2009), country count, and seven therapeutic-area flags
      fixed - the Rmd's Section 12 two-group models - plus the pooled
      reference fit's n and R-squared,
    - sponsor_comparison: for Black, Hispanic or Latino, and female
      participants, and for each sponsor role, how each top-10 sponsor's
      average trial compares with every other sponsor's average trial over
      the same mix of therapeutic areas, a regression difference that holds
      the area, location (in or outside the United States), trial phase,
      size, year and number of countries fixed, the average trial by
      location, and each listed sponsor's average by therapeutic area
      (sponsor_comparison documents the method).

Run from the repository root: python3 scripts/generate_industry_sponsors.py
[data_dir] [--demographics PATH]. It reads the week's full records
(src.full_records; by default <data_dir>/demographics.json), not the site's
parts, which are about to drop the sponsor and status fields the cohort
needs, and writes <data_dir>/industry_sponsors.json.
"""
import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, datetime, timezone
from typing import Any

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import condition_placements, full_records  # noqa: E402
from sponsors import individual_sponsors  # noqa: E402

MIN_CELL = 10          # heatmap cells below this many trials are uncolored (Rmd ppr_min_cell)
TOP_N_SPONSORS = 10
MIN_MODEL_TRIALS = 50  # an adjusted model below this many trials is not fitted
PCD_CUTOFF = date(2009, 1, 1)
COMPARISON_AREAS_SHOWN = 12  # therapeutic areas the site lists by default, largest first

# ── Company canonicalization (ported from the Rmd's sponsor_recode tribble; ──
# first match wins, case-insensitive).
SPONSOR_RECODE = [
    (r"upjohn.*mylan.*viatris|^viatris", "Viatris"),
    (r"merck kgaa|merck serono|merck healthcare kgaa|^emd serono", "Merck KGaA"),
    (r"^organon", "Organon"),
    (r"mead johnson", "Mead Johnson"),
    (r"wyeth|hospira|array ?biopharma|king pharmaceuticals|^pharmacia|medivation|anacor|^pfizer|seagen", "Pfizer"),
    (r"glaxo|smithkline|^gsk\b|stiefel.*gsk|human genome sciences.*gsk|sirtris.*gsk", "GlaxoSmithKline"),
    (r"hoffmann-la roche|^roche\b|roche pharma|roche-genentech|roche diagnostics|roche farma", "Roche"),
    (r"merck sharp|^msd\b|schering-plough|subsidiary of merck & co|merck frosst|acceleron pharma", "Merck Sharp & Dohme"),
    (r"^sanofi|sanofi-synthelabo|aventis|genzyme|bioverativ|^ablynx|principia biopharma", "Sanofi"),
    (r"bristol-?myers|^celgene|juno therapeutics.*(bristol|celgene)|karuna.*bristol|adnexus.*bristol", "Bristol-Myers Squibb"),
    (r"^astrazeneca|medimmune|^alexion", "AstraZeneca"),
    (r"^abbvie|pharmacyclics|abbvie \(prior sponsor", "AbbVie"),
    (r"^abbott", "Abbott"),
    (r"^novartis", "Novartis"),
    (r"^janssen|johnson & johnson", "Johnson & Johnson"),
    (r"^boehringer", "Boehringer Ingelheim"),
    (r"eli lilly|^lilly\b", "Eli Lilly and Company"),
    (r"novo nordisk", "Novo Nordisk"),
    (r"^takeda", "Takeda"),
    (r"^amgen", "Amgen"),
    (r"^bayer", "Bayer"),
    (r"gilead", "Gilead Sciences"),
    (r"^biogen", "Biogen"),
    (r"^astellas", "Astellas Pharma"),
]
_RECODE_COMPILED = [(re.compile(p, re.IGNORECASE), c) for p, c in SPONSOR_RECODE]

_SUFFIX_RE = re.compile(
    r"(?:inc|corp|corporation|co|company|ltd|limited|llc|l\.l\.c|lp|l\.p|"
    r"plc|gmbh|ag|s\.?a|s\.?p\.?a|a/s|n\.?v|ulc|k\.k|s\.r\.o|sas|"
    r"pharmaceuticals?|pharma)\.?", re.IGNORECASE)


def strip_legal_suffix(name: str) -> str:
    """Remove separate legal endings while keeping at least one name token."""
    x = " ".join(name.split())
    for _ in range(4):
        # Periods belong to the token. A word boundary alone would match S.A.
        # inside U.S.A. A full token match also protects ASA and Octapharma.
        boundary = max(x.rfind(" "), x.rfind(","))
        if boundary < 0 or not _SUFFIX_RE.fullmatch(x, boundary + 1):
            break
        prefix = x[:boundary].rstrip(" ,")
        if not prefix:
            break
        x = prefix
    return x


def canon_sponsor(name):
    raw = " ".join((name or "").split())
    for rx, canonical in _RECODE_COMPILED:
        if rx.search(raw):
            return canonical
    return strip_legal_suffix(raw)


def phase_clean(p):
    z = re.sub(r"[_\s|,/]+", "", (p or "").lower())
    if "earlyphase1" in z:
        return "Phase 1"
    if z == "phase1":
        return "Phase 1"
    if "phase1phase2" in z:
        return "Phase 1/2"
    if z == "phase2":
        return "Phase 2"
    if "phase2phase3" in z:
        return "Phase 2/3"
    if z == "phase3":
        return "Phase 3"
    if z == "phase4":
        return "Phase 4"
    return "N/A or other"


PHASE_LEVELS = ["Phase 1", "Phase 1/2", "Phase 2", "Phase 2/3", "Phase 3", "Phase 4", "N/A or other"]

# Therapeutic-area flags from the dashboard's own primary condition category
# (the Rmd derives the same seven flags from MeSH terms).
AREA_BY_PRIMARY = {
    "Oncology": "is_oncology",
    "Cardiovascular": "is_cardio",
    "Mental Health": "is_mental_health",
    "Infectious Disease": "is_infectious",
    "Endocrine and Metabolic": "is_metabolic",
    "Neurology": "is_neuro",
    "Respiratory": "is_respiratory",
}
AREA_VARS = list(AREA_BY_PRIMARY.values())

# Sex-specific secondary categories excluded from the heatmap's condition axis
# (the Rmd excludes sex-specific conditions so single-sex case mix cannot
# masquerade as a sponsor effect).
SEX_SPECIFIC_SECONDARIES = {
    "Breast Cancer", "Prostate Cancer", "Infertility",
    "Pregnancy Complications", "Menopause and Hormonal",
}
EXCLUDED_SECONDARIES = SEX_SPECIFIC_SECONDARIES | {"Uncategorized", "Other", ""}


# Race/ethnicity category order shared with the frontend (indices into the
# per-trial share arrays). Shares are % of the trial's explicitly reported
# categories; "unknown_not_reported" stays out of every denominator per the
# parsers.R contract.
RACE_CATS = ["white", "black_african_american", "asian",
             "american_indian_alaska_native", "native_hawaiian_pacific_islander",
             "more_than_one_race", "other"]
ETH_CATS = ["hispanic_latino", "not_hispanic_latino"]


def demo_shares(obj, cats):
    """[share%...] of reported categories for one trial, or None."""
    if not obj or not obj.get("reported"):
        return None
    totals = obj.get("omb_totals") or {}
    vals = [max(0, totals.get(c) or 0) for c in cats]
    known = sum(vals)
    if known <= 0:
        return None
    return [round(100.0 * v / known, 1) for v in vals]


def parse_iso_date(s):
    if not s:
        return None
    s = str(s)
    for fmt, ln in (("%Y-%m-%d", 10), ("%Y-%m", 7), ("%Y", 4)):
        try:
            return datetime.strptime(s[:ln], fmt).date()
        except ValueError:
            continue
    return None


def assign_industry_company(rec):
    """Returns (company, via_lead) or (None, None).

    AACT sponsorCollaboratorsModule contract: the lead sponsor's company when
    the lead is INDUSTRY (via_lead True), else the alphabetically-first
    INDUSTRY collaborator (via_lead False - the frontend's "Lead Sponsor
    Only" role toggle drops these trials).
    """
    if (rec.get("sponsor_class") or "").upper() == "INDUSTRY" and rec.get("lead_sponsor_name"):
        return canon_sponsor(rec["lead_sponsor_name"]), True
    collabs = [c.get("name") for c in (rec.get("collaborators") or [])
               if (c.get("class") or "").upper() == "INDUSTRY" and c.get("name")]
    if collabs:
        return min(canon_sponsor(n) for n in collabs), False
    return None, None


def industry_company_literals(rec: dict[str, Any], company: str) -> list[str]:
    """The registered sponsor names behind `company` on this trial: the lead
    sponsor's name when the company came from the lead, else every INDUSTRY
    collaborator name that canonicalizes to it. The individual-sponsor screen
    reads these because canon_sponsor strips the legal suffix ("Acme Inc" ->
    "Acme") that marks a name as an organization."""
    if (rec.get("sponsor_class") or "").upper() == "INDUSTRY" and rec.get("lead_sponsor_name"):
        return [rec["lead_sponsor_name"]]
    return sorted({c.get("name") for c in (rec.get("collaborators") or [])
                   if (c.get("class") or "").upper() == "INDUSTRY" and c.get("name")
                   and canon_sponsor(c.get("name")) == company})


def shown_companies(rows: list[dict[str, Any]], reviews: dict[str, individual_sponsors.Review],
                    reviews_sha256: str) -> tuple[list[str], list[int], dict[str, str], dict[str, Any]]:
    """The volume-ranked company list as the site shows it.

    The first TOP_N_SPONSORS companies by cohort volume are the named-sponsor
    set and are listed by name; the build stops if the individual-sponsor rule
    would hide one of them, because the adjusted models name them. Below them,
    a company that a person reviewed as an individual is listed in the pooled
    entry "Individual sponsors", and one the screen flags that nobody has
    reviewed yet in "Names not shown (may be people)"
    (sponsors/individual_sponsors.py). Those entries take their place in the
    volume ranking below the top ten. Only the list changes: every entry below
    the top ten already pools into "Other Industry" in every statistic.

    Returns (companies, company_n, shown name of each company, report). The
    report holds counts by state, never a name.
    """
    counts: dict[str, int] = defaultdict(int)
    literals: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        counts[r["company"]] += 1
        literals[r["company"]].update(r.get("company_literals") or ())
    clash = sorted(c for c in counts if c in individual_sponsors.CATEGORY_LABELS)
    if clash:
        raise ValueError(f"a company is named like a category label and would merge into it: {clash}")
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    top = [c for c, _ in ranked[:TOP_N_SPONSORS]]
    state = {c: individual_sponsors.classify(c, literals[c], reviews) for c in counts}
    hidden = (individual_sponsors.REVIEWED_PERSON, individual_sponsors.UNREVIEWED_CANDIDATE)
    hidden_top = [c for c in top if state[c] in hidden]
    if hidden_top:
        raise ValueError(
            f"the individual-sponsor rule would hide {len(hidden_top)} of the top {TOP_N_SPONSORS} sponsors "
            f"({hidden_top}); record a review for each in {os.path.relpath(individual_sponsors.DEFAULT_REVIEWS_PATH)}")
    shown = {c: (c if c in top else individual_sponsors.label(c, state[c], pooled=True)) for c in counts}
    rest: dict[str, int] = defaultdict(int)
    for c, n in ranked[TOP_N_SPONSORS:]:
        rest[shown[c]] += n
    ranked_rest = sorted(rest.items(), key=lambda kv: (-kv[1], kv[0]))
    companies = top + [c for c, _ in ranked_rest]
    company_n = [counts[c] for c in top] + [n for _, n in ranked_rest]
    names_by_state = {s: 0 for s in individual_sponsors.STATES}
    trials_by_state = {s: 0 for s in individual_sponsors.STATES}
    for c, n in counts.items():
        names_by_state[state[c]] += 1
        trials_by_state[state[c]] += n
    report = {
        "rule": "sponsors/individual_sponsors.py",
        "screen_version": individual_sponsors.SCREEN_VERSION,
        "reviews_sha256": reviews_sha256,
        "companies_by_state": names_by_state,
        "trials_by_state": trials_by_state,
        "companies_before_pooling": len(counts),
    }
    return companies, company_n, shown, report


def load_records(path: str) -> tuple[str | None, str | None, list[dict]]:
    """(extracted_at, pipeline_commit, records) from the week's full records."""
    records, extracted_at, source_commit = full_records.load(path)
    print(f"  read {path}: {len(records):,} records")
    return extracted_at, source_commit, records


# Where a trial ran, in the groups of the site's Country filter
# (enrollmentScope in its app.js). The registry lists US territories as
# countries of their own; they count as the United States, as they do there.
US_JURISDICTIONS = frozenset({
    "United States", "Puerto Rico", "Guam", "American Samoa", "Northern Mariana Islands",
    "Virgin Islands", "Virgin Islands (U.S.)", "U.S. Virgin Islands",
    "United States Minor Outlying Islands",
})
LOCATION_SCOPES = ("us_only", "us_and_other", "outside_us", "none")


def location_scope(countries: set[str]) -> str:
    """Which of LOCATION_SCOPES the countries a trial lists put it in. 'none' is
    a trial that lists no country: its location is unknown, not outside the US."""
    if not countries:
        return "none"
    if countries <= US_JURISDICTIONS:
        return "us_only"
    return "us_and_other" if countries & US_JURISDICTIONS else "outside_us"


def build_cohort(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for r in records:
        if (r.get("study_type") or "").upper() != "INTERVENTIONAL":
            continue
        if (r.get("status") or "").upper() == "TERMINATED":
            continue
        pcd = parse_iso_date(r.get("primary_completion_date") or r.get("completion_date"))
        if pcd is None or pcd < PCD_CUTOFF:
            continue
        sex = r.get("sex") or {}
        totals = sex.get("totals") or {}
        f, m = totals.get("female") or 0, totals.get("male") or 0
        # Mixed-sex proxy for the Sex tier: both counts positive. Trials
        # without usable sex data stay in the cohort for the Race/Ethnicity
        # tiers (pf = None), so those tiers are no longer scaffolded on the
        # sex-reporting requirement (single-sex trials included).
        pf = 100.0 * f / (f + m) if (sex.get("reported") and f > 0 and m > 0) else None
        company, via_lead = assign_industry_company(r)
        if not company:
            continue
        results = parse_iso_date(r.get("results_date"))
        enrollment = r.get("enrollment")
        countries = {c.get("country") for c in (r.get("countries") or []) if c.get("country")}
        race_shares = demo_shares(r.get("race"), RACE_CATS)
        eth_shares = demo_shares(r.get("ethnicity"), ETH_CATS)
        if pf is None and race_shares is None and eth_shares is None:
            continue
        rows.append({
            "nct_id": r.get("nct_id"),
            "company": company,
            "company_literals": industry_company_literals(r, company),
            "via_lead": bool(via_lead),
            "pf": pf,
            "results_year": results.year if results else None,
            "pcd_year": pcd.year,
            "primary": r.get("primary_condition") or "",
            "secondary": r.get("secondary_condition") or "",
            "phase": phase_clean(r.get("phase")),
            "log_enroll": math.log(enrollment) if isinstance(enrollment, (int, float)) and enrollment and enrollment > 0 else None,
            "n_countries": len(countries),
            "scope": location_scope(countries),
            "has_unknown": 1 if (totals.get("unknown") or 0) > 0 else 0,
            "race_shares": race_shares,
            "eth_shares": eth_shares,
        })
    return rows


def fit_contrast_set(rows, top10):
    """Per-sponsor adjusted contrasts + the pooled reference fit for a row set."""
    contrasts = [c for c in (ols_contrast(rows, sp) for sp in top10) if c]
    return contrasts, pooled_fit(rows, top10)


def ols_contrast(rows, sponsor):
    """Two-group OLS: `sponsor` vs Other Industry (Rmd Section 12).

    percent_female ~ vs_other + phase dummies + pcd_year_c + log_enrollment +
    n_countries + area flags. Returns beta/lo/hi/p/n for the sponsor indicator.
    Normal-approximation p/CI (cohort n is in the thousands).
    """
    sub = [r for r in rows if r["bucket"] in (sponsor, "Other Industry") and r["log_enroll"] is not None]
    if len(sub) < MIN_MODEL_TRIALS:
        return None
    effect = sponsor_effect(sub, [r["pf"] for r in sub], [r["bucket"] == sponsor for r in sub], AREA_BY_PRIMARY)
    if effect is None:
        return None
    b, se = effect
    z = b / se if se > 0 else 0.0
    p = math.erfc(abs(z) / math.sqrt(2))
    return {"sponsor": sponsor, "n": len(sub), "beta": round(b, 2),
            "lo": round(b - 1.96 * se, 2), "hi": round(b + 1.96 * se, 2),
            "p": round(p, 4)}


def sponsor_effect(sub: list[dict[str, Any]], values: list[float], is_sponsor: list[bool],
                   areas: Iterable[str], scopes: Iterable[str] = ()) -> tuple[float, float] | None:
    """(coefficient, standard error) of a sponsor indicator in the OLS both
    adjusted figures use: `values` on the indicator, phase dummies, completion
    year, log enrollment, number of countries and one flag for each primary
    area in `areas` and each location group in `scopes`. Trials in any other
    area share the reference level, so an area left out of `areas` is treated
    as the same as the rest, and so is a group left out of `scopes`. Every row
    of `sub` must carry log_enroll.

    None when the other columns already determine the indicator: no trial of
    another sponsor, or none in an area or a location the sponsor works in once
    each has its flag. The data then hold no comparison, and least squares would
    still return a number for one."""
    y = np.array(values)
    cols, names = [np.ones(len(sub))], ["intercept"]
    cols.append(np.array([1.0 if s else 0.0 for s in is_sponsor])); names.append("vs_other")
    for lvl in PHASE_LEVELS[1:]:  # Phase 1 = reference
        v = np.array([1.0 if r["phase"] == lvl else 0.0 for r in sub])
        if v.std() > 0:
            cols.append(v); names.append(f"phase:{lvl}")
    for name, arr in (
        ("pcd_year_c", np.array([float(r["pcd_year"] - 2009) for r in sub])),
        ("log_enrollment", np.array([r["log_enroll"] for r in sub])),
        ("n_countries", np.array([float(r["n_countries"]) for r in sub])),
    ):
        if arr.std() > 0:
            cols.append(arr); names.append(name)
    for area in areas:
        v = np.array([1.0 if r["primary"] == area else 0.0 for r in sub])
        if v.std() > 0:
            cols.append(v); names.append(f"area:{area}")
    for scope in scopes:
        v = np.array([1.0 if r["scope"] == scope else 0.0 for r in sub])
        if v.std() > 0:
            cols.append(v); names.append(f"scope:{scope}")
    X = np.column_stack(cols)
    i = names.index("vs_other")
    beta, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    if np.linalg.matrix_rank(np.delete(X, i, axis=1)) == rank:
        return None
    resid = y - X @ beta
    dof = len(sub) - rank
    s2 = float(resid @ resid) / dof
    xtx_inv = np.linalg.pinv(X.T @ X)
    se = math.sqrt(s2 * xtx_inv[i, i])
    return float(beta[i]), se


def pooled_fit(rows, top10):
    sub = [r for r in rows if r["log_enroll"] is not None]
    y = np.array([r["pf"] for r in sub])
    cols, names = [np.ones(len(sub))], ["intercept"]
    for sp in top10:  # Other Industry = reference
        cols.append(np.array([1.0 if r["bucket"] == sp else 0.0 for r in sub])); names.append(sp)
    for lvl in PHASE_LEVELS[1:]:
        v = np.array([1.0 if r["phase"] == lvl else 0.0 for r in sub])
        if v.std() > 0:
            cols.append(v); names.append(f"phase:{lvl}")
    cols.append(np.array([float(r["pcd_year"] - 2009) for r in sub])); names.append("pcd_year_c")
    cols.append(np.array([r["log_enroll"] for r in sub])); names.append("log_enrollment")
    cols.append(np.array([float(r["n_countries"]) for r in sub])); names.append("n_countries")
    for area in AREA_BY_PRIMARY:
        v = np.array([1.0 if r["primary"] == area else 0.0 for r in sub])
        if v.std() > 0:
            cols.append(v); names.append(area)
    X = np.column_stack(cols)
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    ss_res = float(resid @ resid)
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot
    k = X.shape[1] - 1
    adj = 1 - (1 - r2) * (len(sub) - 1) / (len(sub) - k - 1)
    return {"n": len(sub), "r2": round(r2, 4), "adj_r2": round(adj, 4)}


# ── Sponsor comparison (the Industry tab's first view) ──────────────────────
# Each measure is one trial's own share of its participants, so every trial
# counts once whatever its size:
#   black_african_american, hispanic_latino: the share among participants whose
#     race (or ethnicity) the trial reported by category; "unknown" stays out of
#     the denominator (demo_shares).
#   female: female / (female + male), from trials that enrolled both. Trials in
#     the sex-specific conditions are left out, as on the heatmap, so a sponsor
#     with many breast cancer trials does not read as enrolling more women.
# None means the trial does not report the measure; it is then in no count and
# no average of that measure.
COMPARISON_MEASURES: dict[str, Callable[[dict[str, Any]], float | None]] = {
    "black_african_american": lambda r: r["race_shares"][RACE_CATS.index("black_african_american")]
    if r["race_shares"] is not None else None,
    "hispanic_latino": lambda r: r["eth_shares"][ETH_CATS.index("hispanic_latino")]
    if r["eth_shares"] is not None else None,
    "female": lambda r: None if r["secondary"] in SEX_SPECIFIC_SECONDARIES else r["pf"],
}
# Catch-all primary categories: compared like any other, but never among the
# areas the site lists by default.
CATCH_ALL_AREAS = {"Other", "Uncategorized", condition_placements.NO_DISEASE, ""}


def _status(lo: float, hi: float) -> str:
    """'lower' or 'higher' when the 95% interval leaves out zero, else
    'unclear'. Read from the unrounded bounds, so a bound published as 0.0 can
    still belong to a clear difference."""
    return "lower" if hi < 0 else "higher" if lo > 0 else "unclear"


def _interval(diff: float, se: float) -> dict[str, Any]:
    lo, hi = diff - 1.96 * se, diff + 1.96 * se
    return {"diff": round(diff, 3), "lo": round(lo, 3), "hi": round(hi, 3), "status": _status(lo, hi)}


def matched_difference(mine: dict[str, list[float]], others: dict[str, list[float]]) -> dict[str, Any]:
    """One sponsor's average trial against the other sponsors' average trial
    over the same mix of therapeutic areas. `mine` and `others` hold the trial
    shares by area.

    The other sponsors' trials are averaged within each area, and those
    averages are combined with the sponsor's own trials per area as weights
    (direct standardization). A sponsor that mostly runs oncology trials is
    then held against other sponsors' oncology trials, not against the industry
    at large.

    The 95% interval is a normal approximation that treats trials as
    independent. It carries both sources of variation: the sponsor's trials
    around the other sponsors' area averages, and those averages themselves.
    It is one interval per comparison, not adjusted for making ten of them.

    An area in which fewer than two trials of other sponsors report the measure
    gives nothing to compare with. The sponsor's trials there are left out of
    every figure and counted in `n_unmatched`. Below MIN_CELL trials the result
    is the count and the status 'too_few', with no average.
    """
    areas = [a for a, v in mine.items() if v and len(others.get(a, ())) >= 2]
    n = sum(len(mine[a]) for a in areas)
    out: dict[str, Any] = {"n": n, "n_unmatched": sum(len(v) for v in mine.values()) - n}
    if n < MIN_CELL:
        return out | {"mean": None, "others": None, "diff": None, "lo": None, "hi": None, "status": "too_few"}
    expected, var_others = 0.0, 0.0
    deviations: list[float] = []
    for a in areas:
        other = np.array(others[a])
        weight = len(mine[a]) / n
        expected += weight * float(other.mean())
        var_others += weight ** 2 * float(other.var(ddof=1)) / len(other)
        deviations += [v - float(other.mean()) for v in mine[a]]
    mean = sum(v for a in areas for v in mine[a]) / n
    se = math.sqrt(float(np.var(deviations, ddof=1)) / n + var_others)
    return out | {"mean": round(mean, 3), "others": round(expected, 3)} | _interval(mean - expected, se)


def compare_measure(rows: list[dict[str, Any]], value: Callable[[dict[str, Any]], float | None],
                    top10: list[str], shown_index: dict[str, int], area_index: dict[str, int]) -> dict[str, Any]:
    """One measure in one role mode: the industry average, the top-10 sponsors
    against every other sponsor, and every listed sponsor by area.

    `shown_index` maps a company to its place in the published `companies` list
    (the pooled individual-sponsor entries share one place, so no hidden name
    can be read from here); `area_index` maps a primary category to its place in
    `primaries`. Averages by area are published to one decimal, and as null
    below MIN_CELL trials, and so are those by location (`scopes`, in the order
    of LOCATION_SCOPES). `tally` counts the top-10 statuses, and how many of
    the lower (or higher) ones the adjusted difference finds lower (or higher)
    too, so the site can state them without counting.
    """
    held = [(r, v) for r in rows if (v := value(r)) is not None]
    by_company: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    by_area: dict[str, list[float]] = defaultdict(list)
    by_scope: dict[str, list[float]] = defaultdict(list)
    listed: dict[tuple[int, int], list[float]] = defaultdict(list)
    for r, v in held:
        by_company[r["company"]][r["primary"]].append(v)
        by_area[r["primary"]].append(v)
        by_scope[r["scope"]].append(v)
        listed[shown_index[r["company"]], area_index[r["primary"]]].append(v)

    def average(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 1) if len(values) >= MIN_CELL else None

    modelled = [(r, v) for r, v in held if r["log_enroll"] is not None]
    # Every area gets its own flag but the first, which is the reference as
    # Phase 1 is among the phases. The older contrasts flag seven areas only;
    # here that would read two sponsors with equal averages in Pain and in
    # Dermatology, but different numbers of trials in each, as different.
    flagged_areas = sorted({r["primary"] for r, _ in modelled})[1:]
    # The number of countries alone cannot tell a trial run only in the United
    # States from one run only in Japan, and location moves these shares: on the
    # records of 2026-12-20 the average trial is 15.8% Black when run only in
    # the United States and 4.3% when run outside it. Each location group gets
    # its own flag too (US only is the reference), so a sponsor that works more
    # abroad is held against other sponsors' trials abroad.
    flagged_scopes = LOCATION_SCOPES[1:]
    sponsors = []
    for sponsor in top10:
        others: dict[str, list[float]] = defaultdict(list)
        for company, areas in by_company.items():
            if company != sponsor:
                for area, values in areas.items():
                    others[area] += values
        entry = {"sponsor": sponsor} | matched_difference(by_company.get(sponsor, {}), others)
        # The regression difference from every other sponsor, holding the area,
        # location, phase, completion year, log enrollment and number of
        # countries fixed (sponsor_effect). Trials with no enrollment count
        # cannot enter it.
        # Null where there is too little to compare: on either side of the
        # model, or in the matched difference above.
        is_sponsor = [r["company"] == sponsor for r, _ in modelled]
        n_sponsor = sum(is_sponsor)
        entry["adjusted"] = None
        if (entry["status"] != "too_few" and len(modelled) >= MIN_MODEL_TRIALS
                and min(n_sponsor, len(modelled) - n_sponsor) >= MIN_CELL):
            effect = sponsor_effect([r for r, _ in modelled], [v for _, v in modelled], is_sponsor,
                                    flagged_areas, flagged_scopes)
            if effect is not None:
                entry["adjusted"] = {"n": n_sponsor, "n_model": len(modelled)} | _interval(*effect)
        sponsors.append(entry)
    tally = {state: sum(s["status"] == state for s in sponsors) for state in ("lower", "higher", "unclear", "too_few")}
    for state in ("lower", "higher"):
        tally[f"{state}_adjusted_too"] = sum(s["status"] == state and s["adjusted"] is not None
                                             and s["adjusted"]["status"] == state for s in sponsors)
    ranked = sorted(by_area, key=lambda a: (-len(by_area[a]), a))
    return {
        "n": len(held),
        "mean": round(sum(v for _, v in held) / len(held), 3) if held else None,
        "tally": tally,
        "sponsors": sponsors,
        "areas": [[area_index[a], len(by_area[a]), average(by_area[a])] for a in ranked],
        "areas_shown": [area_index[a] for a in ranked if a not in CATCH_ALL_AREAS][:COMPARISON_AREAS_SHOWN],
        "scopes": [[scope, len(by_scope[scope]), average(by_scope[scope])] for scope in LOCATION_SCOPES],
        "by_area": [[c, a, len(v), average(v)] for (c, a), v in sorted(listed.items())],
    }


def sponsor_comparison(rows: list[dict[str, Any]], top10: list[str], shown_index: dict[str, int],
                       area_index: dict[str, int]) -> dict[str, Any]:
    """The `sponsor_comparison` block: every measure for both role modes. Lead
    only restricts the comparison sponsors to their lead trials too, as the
    other lead-only figures do.

    Version 2: the adjusted difference also holds the trial's location fixed,
    and `scopes` gives the average trial by location. A reader words what the
    difference is adjusted for, so it checks the version first."""
    modes = {"any": rows, "lead": [r for r in rows if r["via_lead"]]}
    return {
        "version": 2,
        "min_cell": MIN_CELL,
        "sponsor_fields": ["sponsor", "n", "n_unmatched", "mean", "others", "diff", "lo", "hi", "status", "adjusted"],
        "area_fields": ["primary", "n", "mean"],
        "scope_fields": ["scope", "n", "mean"],
        "by_area_fields": ["company", "primary", "n", "mean"],
        "measures": {m: {mode: compare_measure(base, value, top10, shown_index, area_index)
                         for mode, base in modes.items()}
                     for m, value in COMPARISON_MEASURES.items()},
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Write <data_dir>/industry_sponsors.json.")
    ap.add_argument("data_dir", nargs="?", default="data",
                    help="where industry_sponsors.json is written (default: %(default)s)")
    ap.add_argument("--demographics", default=None,
                    help="the week's full records (default: <data_dir>/demographics.json)")
    ap.add_argument("--placements", default=condition_placements.DEFAULT_PATH,
                    help="reviewed disease-area placements for Uncategorized trials (default: %(default)s)")
    ap.add_argument("--no-placements", action="store_true",
                    help="leave Uncategorized trials as the keyword classifier filed them, "
                         "for a before/after comparison; the output then records condition_placements null")
    ap.add_argument("--individual-sponsor-reviews", default=individual_sponsors.DEFAULT_REVIEWS_PATH,
                    help="person-checked individual-sponsor decisions (default: %(default)s)")
    a = ap.parse_args(argv)
    data_dir = a.data_dir
    demographics = a.demographics or os.path.join(data_dir, "demographics.json")
    print(f"Loading the full records from {demographics} ...")
    extracted_at, source_commit, records = load_records(demographics)
    print(f"Loaded {len(records):,} studies")

    rows = build_cohort(records)
    print(f"Industry mixed-sex, sex-reporting cohort: {len(rows):,} trials")

    # Reviewed placements for trials the keyword ontology leaves Other /
    # Uncategorized (src/condition_placements.py). They set the primary
    # category, so they reach the condition filter and the seven area
    # covariates below; the secondary stays "Uncategorized". Applied before
    # anything is counted or fitted, so every output uses the same rows.
    placement_report = None
    if not a.no_placements:
        placements, placement_meta = condition_placements.load(a.placements)
        placement_report = {**placement_meta, **condition_placements.apply(rows, placements)}
        print(f"Condition placements applied to {placement_report['applied']:,} Uncategorized trials "
              f"{placement_report['applied_by_source']}; not applied {placement_report['not_applied']}; "
              f"{placement_report['uncategorized_remaining']:,} remain Uncategorized")

    # ALL industry sponsors, sorted by eligible-cohort trial volume (ties
    # alphabetical). The first TOP_N_SPONSORS entries are the named-sponsor
    # set the adjusted models use; everything below them pools into the
    # frontend's derived "Other Industry" bucket (company index >= 10).
    # A sponsor that reads as an individual person is listed by category,
    # not by name (shown_companies; sponsors/individual_sponsors.py).
    reviews, reviews_sha256 = individual_sponsors.load_reviews(a.individual_sponsor_reviews)
    companies, company_n, shown, individual_report = shown_companies(rows, reviews, reviews_sha256)
    top10 = companies[:TOP_N_SPONSORS]
    for r in rows:
        r["bucket"] = r["company"] if r["company"] in top10 else "Other Industry"
    print(f"Industry sponsors after canonical grouping: {individual_report['companies_before_pooling']:,}; "
          f"listed: {len(companies):,}")
    print(f"Individual-sponsor rule (screen {individual_report['screen_version']}): companies by state "
          f"{individual_report['companies_by_state']}; trials by state {individual_report['trials_by_state']}")
    print("Top 10 industry sponsors:", top10)

    # Heatmap condition axis: top secondary categories by cohort volume,
    # excluding sex-specific / catch-all categories.
    sec_counts = defaultdict(int)
    for r in rows:
        if r["secondary"] not in EXCLUDED_SECONDARIES:
            sec_counts[r["secondary"]] += 1
    heatmap_conditions = [c for c, _ in sorted(sec_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:12]]
    sec_counts_all = defaultdict(int)
    for r in rows:
        if r["secondary"] not in {"Uncategorized", "Other", ""}:
            sec_counts_all[r["secondary"]] += 1
    heatmap_conditions_all = [c for c, _ in sorted(sec_counts_all.items(), key=lambda kv: (-kv[1], kv[0]))[:12]]

    # Two role modes for the frontend's Role toggle: the full lead-or-
    # collaborator assignment (default), and the lead-sponsor-only subset.
    sex_rows = [r for r in rows if r["pf"] is not None]
    contrasts, pooled = fit_contrast_set(sex_rows, top10)
    lead_rows = [r for r in rows if r["via_lead"]]
    contrasts_lead, pooled_lead = fit_contrast_set([r for r in lead_rows if r["pf"] is not None], top10)
    print(f"Sex-reporting (mixed-sex) trials: {len(sex_rows):,} of {len(rows):,} cohort")

    # Race/ethnicity "balance" contrasts: the selected category's share of
    # (category + White) - the analogue of female/(female+male) - modeled the
    # same way (two-group OLS vs Other Industry, same covariates), for both
    # role modes. White itself uses its plain share of reported participants.
    def fit_balance(value_fn):
        out = {}
        for mode, base in (("any", rows), ("lead", lead_rows)):
            rx = [dict(r, pf=v) for r in base if (v := value_fn(r)) is not None]
            out[mode] = fit_contrast_set(rx, top10)[0] if len(rx) >= 200 else []
        return out

    def race_balance(i):
        def fn(r):
            s = r["race_shares"]
            if s is None:
                return None
            if i == 0:
                return s[0]                     # White: plain share of reported
            denom = s[i] + s[0]
            return 100.0 * s[i] / denom if denom > 0 else None
        return fn

    def eth_balance(i):
        def fn(r):
            s = r["eth_shares"]
            if s is None:
                return None
            denom = s[0] + s[1]
            return 100.0 * s[i] / denom if denom > 0 else None
        return fn

    contrasts_demo = {
        "race": {c: fit_balance(race_balance(i)) for i, c in enumerate(RACE_CATS)},
        "ethnicity": {c: fit_balance(eth_balance(i)) for i, c in enumerate(ETH_CATS)},
    }
    n_race = sum(1 for r in rows if r["race_shares"] is not None)
    n_eth = sum(1 for r in rows if r["eth_shares"] is not None)
    print(f"Race reported in {n_race:,} cohort trials; ethnicity in {n_eth:,}")
    print(f"Adjusted contrasts fit for {len(contrasts)} sponsors; pooled n={pooled['n']:,}, R2={pooled['r2']}")
    print(f"Lead-only mode: {len(lead_rows):,} trials; pooled n={pooled_lead['n']:,}, R2={pooled_lead['r2']}")

    company_idx = {c: i for i, c in enumerate(companies)}
    primaries = sorted({r["primary"] for r in rows})
    secondaries = sorted({r["secondary"] for r in rows})
    p_idx = {p: i for i, p in enumerate(primaries)}
    s_idx = {s: i for i, s in enumerate(secondaries)}

    comparison = sponsor_comparison(rows, top10, {c: company_idx[shown[c]] for c in shown}, p_idx)
    for m, by_role in comparison["measures"].items():
        print(f"Sponsor comparison, {m}: {by_role['any']['n']:,} trials, industry average {by_role['any']['mean']}; "
              f"top {len(top10)}: {by_role['any']['tally']}")

    # Compact per-trial rows: [company_idx, pf(1dp), results_year, pcd_year,
    # primary_idx, secondary_idx, has_explicit_unknown, via_lead]. company_idx
    # points at the company's entry in the volume-ranked companies list: the
    # real company, or the pooled individual-sponsor entry it is listed in
    # (shown_companies); indices >= TOP_N_SPONSORS pool into "Other Industry"
    # on the frontend.
    trials = [[company_idx[shown[r["company"]]], (round(r["pf"], 1) if r["pf"] is not None else None), r["results_year"] or 0,
               r["pcd_year"], p_idx[r["primary"]], s_idx[r["secondary"]], r["has_unknown"],
               1 if r["via_lead"] else 0, r["race_shares"], r["eth_shares"]]
              for r in rows]

    out = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_extracted_at": extracted_at,
        "source_pipeline_commit": source_commit,
        "cohort_n": len(rows),
        "min_cell": MIN_CELL,
        "companies": companies,
        "company_n": company_n,
        "top_n": TOP_N_SPONSORS,
        # How many companies and trials each individual-sponsor state holds
        # (counts only, never a name), with the screen version and the
        # reviewed list's sha256 that decided them.
        "individual_sponsors": individual_report,
        "primaries": primaries,
        "secondaries": secondaries,
        # What the reviewed placements changed in `primaries` (null when the
        # build ran with --no-placements). The per-trial rows carry no flag;
        # this block is the record of how many moved and how.
        "condition_placements": placement_report,
        "heatmap_conditions": heatmap_conditions,
        "contrasts": contrasts,
        "pooled": pooled,
        "contrasts_lead": contrasts_lead,
        "pooled_lead": pooled_lead,
        "contrasts_demo": contrasts_demo,
        "sponsor_comparison": comparison,
        "race_categories": RACE_CATS,
        "eth_categories": ETH_CATS,
        # Disease-prevalence benchmarks by race/ethnicity are not yet
        # integrated; the heatmap stays on the cohort's own condition
        # baselines until these are populated (e.g. from PCORI prevalences).
        "prevalence_benchmarks": {"status": "pending", "by_sex": None, "by_race": None, "by_ethnicity": None},
        # Population-share benchmarks (2020 U.S. Census: race alone; Hispanic
        # origin) for the "Census share" benchmark option. These answer "does
        # enrollment mirror the population?" - the pending disease-prevalence
        # benchmarks will answer "does it mirror the patients?".
        "census": {
            "source": "2020 U.S. Census (race alone; Hispanic origin)",
            "race": {"white": 61.6, "black_african_american": 12.4, "asian": 6.0,
                      "american_indian_alaska_native": 1.1,
                      "native_hawaiian_pacific_islander": 0.2,
                      "more_than_one_race": 10.2, "other": 8.4},
            "ethnicity": {"hispanic_latino": 18.7, "not_hispanic_latino": 81.3},
        },
        "sex_specific_conditions": sorted(SEX_SPECIFIC_SECONDARIES),
        "heatmap_conditions_all": heatmap_conditions_all,
        "trial_fields": ["company", "pf", "results_year", "pcd_year", "primary", "secondary", "has_explicit_unknown", "via_lead", "race_shares", "eth_shares"],
        "trials": trials,
    }
    out_path = os.path.join(data_dir, "industry_sponsors.json")
    with open(out_path, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"Wrote {out_path}: {os.path.getsize(out_path) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
