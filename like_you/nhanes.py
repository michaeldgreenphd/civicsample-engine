"""Part 6: Public CDC NHANES kidney-rule reach and US heart failure benchmarks.

Downloads public XPT files from wwwn.cdc.gov into /tmp/nhanes_cache/ (storing
URLs, byte sizes, and SHA-256 digests in like_you/data/nhanes_manifest.json),
computes race-free 2021 CKD-EPI eGFR (Inker et al., 2021), applies NCHS
time-proportional weights across 5 non-overlapping cycles (11.2 survey years:
2011-2012, 2013-2014, 2015-2016, 2017-March 2020, 2021-2023), estimates domain
proportions with full-design Taylor linearization and Korn-Graubard 95% CIs,
and suppresses unreliable estimates per Parker et al. (2017) NCHS Vital Health
Stat Series 2, No. 175.

Also runs a published-benchmark validation on NHANES 2011-2018 against
Walther et al. (2022), JAMA Netw Open 5(2):e220460 (doi:10.1001/jamanetworkopen.2022.0460).
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from like_you.stats_math import evaluate_nchs_reliability

CACHE_DIR = Path("/tmp/nhanes_cache")
DATA_DIR = REPO_ROOT / "like_you" / "data"
MANIFEST_PATH = DATA_DIR / "nhanes_manifest.json"
RESULTS_PATH = DATA_DIR / "nhanes_results.json"

BASE_URL = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public"

# (cycle_key, year_folder, years_span, demo_file, mcq_file, biopro_file, exam_weight_col, int_weight_col)
MAIN_CYCLES: tuple[tuple[str, str, float, str, str, str, str, str], ...] = (
    ("2011-2012", "2011", 2.0, "DEMO_G.xpt", "MCQ_G.xpt", "BIOPRO_G.xpt", "WTMEC2YR", "WTINT2YR"),
    ("2013-2014", "2013", 2.0, "DEMO_H.xpt", "MCQ_H.xpt", "BIOPRO_H.xpt", "WTMEC2YR", "WTINT2YR"),
    ("2015-2016", "2015", 2.0, "DEMO_I.xpt", "MCQ_I.xpt", "BIOPRO_I.xpt", "WTMEC2YR", "WTINT2YR"),
    ("2017-2020P", "2017", 3.2, "P_DEMO.xpt", "P_MCQ.xpt", "P_BIOPRO.xpt", "WTMECPRP", "WTINTPRP"),
    # CDC BIOPRO_L documentation specifies phlebotomy weight WTPH2YR for blood analytes in 2021-2023.
    ("2021-2023", "2021", 2.0, "DEMO_L.xpt", "MCQ_L.xpt", "BIOPRO_L.xpt", "WTPH2YR", "WTINT2YR"),
)

VALIDATION_2017_2018_FILES: tuple[tuple[str, str], ...] = (
    ("2017", "DEMO_J.xpt"),
    ("2017", "BIOPRO_J.xpt"),
)

THRESHOLDS: tuple[int, ...] = (20, 25, 30, 45, 60)

CAVEATS: tuple[str, ...] = (
    "Heart failure is self-reported from questionnaire item MCQ160B (doctor ever told you had congestive heart failure).",
    "NHANES covers only the civilian non-institutionalized US population and excludes people living in nursing homes.",
    "eGFR uses one serum creatinine measurement per person, not chronic 3-month confirmation.",
    "Public NHANES files top-code age at 80 years, so the 75+ stratum includes ages 75 through 80+.",
    "Race-free 2021 CKD-EPI creatinine equation is used for all primary estimates; no race term is applied.",
    "2021-2023 blood analytes use the CDC phlebotomy weight WTPH2YR; 2011-March 2020 MEC-only sensitivity is reported alongside.",
)


def ckdepicr_2021_race_free(scr_mg_dl: float, age_years: float, is_female: bool) -> float:
    """Compute race-free 2021 CKD-EPI creatinine eGFR (mL/min/1.73 m2).

    Formula from Inker et al. (2021), N Engl J Med 385:1737-1749.
    """
    if scr_mg_dl <= 0.0 or age_years < 0.0:
        raise ValueError(f"Invalid inputs: scr={scr_mg_dl}, age={age_years}")
    kappa = 0.7 if is_female else 0.9
    alpha = -0.241 if is_female else -0.302
    sex_mult = 1.012 if is_female else 1.0
    ratio = scr_mg_dl / kappa
    return 142.0 * (min(ratio, 1.0) ** alpha) * (max(ratio, 1.0) ** -1.200) * (0.9938 ** age_years) * sex_mult


def _ckdepicr_2009_for_validation_only(
    scr_mg_dl: float,
    age_years: float,
    is_female: bool,
    is_black: bool,
) -> float:
    """Legacy 2009 CKD-EPI equation used strictly to check Walther et al. (2022) benchmark."""
    kappa = 0.7 if is_female else 0.9
    alpha = -0.329 if is_female else -0.411
    sex_mult = 1.018 if is_female else 1.0
    race_mult = 1.159 if is_black else 1.0
    ratio = scr_mg_dl / kappa
    return 141.0 * (min(ratio, 1.0) ** alpha) * (max(ratio, 1.0) ** -1.209) * (0.993 ** age_years) * sex_mult * race_mult


def _download_xpt(year_folder: str, filename: str) -> dict[str, Any]:
    """Download one public CDC NHANES XPT file into CACHE_DIR if absent and return metadata."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    url = f"{BASE_URL}/{year_folder}/DataFiles/{filename}"
    dest = CACHE_DIR / filename
    if not dest.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "civicsample-engine-like-you/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            dest.write_bytes(resp.read())
    raw = dest.read_bytes()
    return {
        "file": filename,
        "url": url,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _map_race_eth(ridreth3: Any) -> str:
    code = int(ridreth3) if pd.notna(ridreth3) else -1
    if code in (1, 2):
        return "hispanic_latino"
    if code == 3:
        return "non_hispanic_white"
    if code == 4:
        return "non_hispanic_black"
    if code == 6:
        return "non_hispanic_asian"
    return "other_or_multiracial"


def _map_age_group(age: Any) -> str:
    a = float(age)
    if a < 65.0:
        return "20_to_64"
    if a < 75.0:
        return "65_to_74"
    return "75_plus"


def _load_cycle_df(
    cycle_key: str,
    years_span: float,
    total_years: float,
    demo_file: str,
    mcq_file: str | None,
    biopro_file: str,
    exam_weight_col: str,
    int_weight_col: str | None,
) -> pd.DataFrame:
    """Load and merge one NHANES cycle into a clean adult/design frame."""
    demo = pd.read_sas(CACHE_DIR / demo_file, format="xport")
    bio = pd.read_sas(CACHE_DIR / biopro_file, format="xport")

    keep_demo = ["SEQN", "RIDAGEYR", "RIAGENDR", "RIDRETH3", "SDMVSTRA", "SDMVPSU"]
    if exam_weight_col in demo.columns:
        keep_demo.append(exam_weight_col)
    if int_weight_col and int_weight_col in demo.columns and int_weight_col not in keep_demo:
        keep_demo.append(int_weight_col)
    df = demo[keep_demo].copy()

    keep_bio = ["SEQN", "LBXSCR"]
    if exam_weight_col in bio.columns and exam_weight_col not in df.columns:
        keep_bio.append(exam_weight_col)
    df = df.merge(bio[keep_bio], on="SEQN", how="left")

    if mcq_file is not None:
        mcq = pd.read_sas(CACHE_DIR / mcq_file, format="xport")
        df = df.merge(mcq[["SEQN", "MCQ160B"]], on="SEQN", how="left")
    else:
        df["MCQ160B"] = np.nan

    df["cycle"] = cycle_key
    df["stratum_id"] = cycle_key + "_" + df["SDMVSTRA"].astype("Int64").astype(str)
    df["psu_id"] = df["stratum_id"] + "_" + df["SDMVPSU"].astype("Int64").astype(str)
    scale = years_span / total_years
    df["w_exam"] = df[exam_weight_col].fillna(0.0).astype(float) * scale
    if int_weight_col and int_weight_col in df.columns:
        df["w_int"] = df[int_weight_col].fillna(0.0).astype(float) * scale
    else:
        df["w_int"] = 0.0

    # Compute race-free 2021 CKD-EPI eGFR where age >= 20, sex known, and LBXSCR > 0.
    valid_egfr = (
        df["RIDAGEYR"].notna()
        & (df["RIDAGEYR"] >= 20.0)
        & df["RIAGENDR"].isin([1.0, 2.0])
        & df["LBXSCR"].notna()
        & (df["LBXSCR"] > 0.0)
    )
    egfr_vals = np.full(len(df), np.nan, dtype=float)
    for pos in np.flatnonzero(valid_egfr.to_numpy()):
        row_scr = float(df["LBXSCR"].iloc[pos])
        row_age = float(df["RIDAGEYR"].iloc[pos])
        row_fem = float(df["RIAGENDR"].iloc[pos]) == 2.0
        egfr_vals[pos] = ckdepicr_2021_race_free(row_scr, row_age, row_fem)
    df["egfr_2021"] = egfr_vals
    df["is_female"] = df["RIAGENDR"] == 2.0
    df["sex_label"] = np.where(df["RIAGENDR"] == 2.0, "female", np.where(df["RIAGENDR"] == 1.0, "male", "unknown"))
    df["race_eth_label"] = df["RIDRETH3"].map(_map_race_eth)
    df["age_group"] = np.where(df["RIDAGEYR"].notna() & (df["RIDAGEYR"] >= 20.0), df["RIDAGEYR"].map(lambda x: _map_age_group(x) if pd.notna(x) and x >= 20 else "under_20"), "under_20")
    return df


def taylor_domain_proportion(
    df: pd.DataFrame,
    weight_col: str,
    domain_mask: np.ndarray,
    event_mask: np.ndarray,
) -> dict[str, Any]:
    """Estimate weighted domain proportion with full-design Taylor linearization SE and NCHS checks.

    Method:
    - Uses all rows with positive weight in the survey design frame so empty
      domain PSUs contribute 0 to PSU totals while preserving the stratum layout.
    - Linearized score z_i = w_i * d_i * (y_i - p_hat) / sum(w_i * d_i).
    - Variance summed across strata: (m_h / (m_h - 1)) * sum((z_hj - z_h_bar)^2);
      if a stratum has only 1 PSU overall, falls back to centering at grand mean.
    - Domain degrees of freedom = (# PSUs containing >= 1 domain obs) - (# strata
      containing >= 1 domain obs), which is the conservative NCHS/Korn-Graubard
      choice for subpopulation proportions.
    """
    w = df[weight_col].to_numpy(dtype=float)
    d = domain_mask.astype(bool) & (w > 0.0)
    y = event_mask.astype(bool)

    n_dom = int(d.sum())
    n_evt = int((d & y).sum())
    if n_dom == 0:
        return evaluate_nchs_reliability(0.0, 0.0, 0, 0, n_events=0)

    wd = np.where(d, w, 0.0)
    denom = float(wd.sum())
    if denom <= 0.0:
        return evaluate_nchs_reliability(0.0, 0.0, 0, 0, n_events=0)

    numer = float(np.where(d & y, w, 0.0).sum())
    p_hat = numer / denom
    z = wd * (y.astype(float) - p_hat) / denom

    # Aggregate linearized score by (stratum_id, psu_id) over all design rows with w > 0.
    pos_w = w > 0.0
    design_sub = pd.DataFrame({
        "stratum_id": df["stratum_id"].to_numpy()[pos_w],
        "psu_id": df["psu_id"].to_numpy()[pos_w],
        "z": z[pos_w],
        "has_dom": d[pos_w].astype(int),
    })
    psu_df = design_sub.groupby(["stratum_id", "psu_id"], as_index=False).agg(
        z_sum=("z", "sum"),
        dom_cnt=("has_dom", "sum"),
    )

    grand_mean_z = float(psu_df["z_sum"].mean())
    var_total = 0.0
    df_full = 0
    for _, grp in psu_df.groupby("stratum_id"):
        zs = grp["z_sum"].to_numpy(dtype=float)
        m_h = len(zs)
        if m_h >= 2:
            mean_z = float(zs.mean())
            var_total += (m_h / (m_h - 1.0)) * float(((zs - mean_z) ** 2).sum())
            df_full += m_h - 1
        else:
            # Lonely PSU fallback: center against grand PSU mean.
            var_total += float((zs[0] - grand_mean_z) ** 2)

    dom_psus = psu_df[psu_df["dom_cnt"] > 0]
    n_dom_psus = len(dom_psus)
    n_dom_strata = dom_psus["stratum_id"].nunique()
    df_domain = max(0, n_dom_psus - n_dom_strata)

    se = math.sqrt(max(0.0, var_total))
    out = evaluate_nchs_reliability(p_hat, se, n_dom, df_domain, n_events=n_evt)
    out["df_full_design"] = df_full
    out["n_domain_psus"] = n_dom_psus
    out["n_domain_strata"] = n_dom_strata
    out["weighted_domain_millions"] = round(denom / 1e6, 3)
    return out


def _check_subgroup_overlap(group_dict: dict[str, dict[str, Any]]) -> str:
    """Assess whether unsuppressed subgroup 95% Korn-Graubard intervals overlap."""
    visible = [
        (k, v["ci_low"], v["ci_high"])
        for k, v in group_dict.items()
        if not v.get("suppressed") and v.get("ci_low") is not None and v.get("ci_high") is not None
    ]
    if len(visible) < 2:
        return "Fewer than two reliable subgroup estimates remain after NCHS suppression; cannot compare subgroups."
    any_non_overlap = False
    for i in range(len(visible)):
        for j in range(i + 1, len(visible)):
            _, lo1, hi1 = visible[i]
            _, lo2, hi2 = visible[j]
            if hi1 < lo2 or hi2 < lo1:
                any_non_overlap = True
                break
    if any_non_overlap:
        return "At least one pair of unsuppressed subgroup 95% intervals does not overlap."
    return "All unsuppressed subgroup 95% intervals overlap; cannot claim a reliable difference between subgroups."


def _run_walther_2022_validation() -> dict[str, Any]:
    """Check NHANES 2011-2018 adult eGFR < 60 against Walther et al. (2022) JAMA Netw Open."""
    val_cycles = [
        ("2011-2012", 2.0, "DEMO_G.xpt", "BIOPRO_G.xpt"),
        ("2013-2014", 2.0, "DEMO_H.xpt", "BIOPRO_H.xpt"),
        ("2015-2016", 2.0, "DEMO_I.xpt", "BIOPRO_I.xpt"),
        ("2017-2018", 2.0, "DEMO_J.xpt", "BIOPRO_J.xpt"),
    ]
    frames = [
        _load_cycle_df(ck, span, 8.0, demo_f, None, bio_f, "WTMEC2YR", "WTINT2YR")
        for ck, span, demo_f, bio_f in val_cycles
    ]
    df = pd.concat(frames, ignore_index=True)
    total_participants = int(len(df))

    valid_mask = (
        (df["RIDAGEYR"] >= 20.0)
        & df["RIAGENDR"].isin([1.0, 2.0])
        & df["LBXSCR"].notna()
        & (df["LBXSCR"] > 0.0)
    )
    egfr_2009 = np.full(len(df), np.nan, dtype=float)
    for pos in np.flatnonzero(valid_mask.to_numpy()):
        egfr_2009[pos] = _ckdepicr_2009_for_validation_only(
            float(df["LBXSCR"].iloc[pos]),
            float(df["RIDAGEYR"].iloc[pos]),
            float(df["RIAGENDR"].iloc[pos]) == 2.0,
            float(df["RIDRETH3"].iloc[pos]) == 4.0,
        )
    df["egfr_2009"] = egfr_2009

    is_black = (df["RIDRETH3"] == 4.0).to_numpy()
    is_non_black = (df["RIDRETH3"] != 4.0).to_numpy()
    dom_black = valid_mask.to_numpy() & is_black
    dom_non_black = valid_mask.to_numpy() & is_non_black

    black_2009 = taylor_domain_proportion(df, "w_exam", dom_black, (df["egfr_2009"] < 60.0).to_numpy())
    black_2021 = taylor_domain_proportion(df, "w_exam", dom_black, (df["egfr_2021"] < 60.0).to_numpy())
    nonblack_2009 = taylor_domain_proportion(df, "w_exam", dom_non_black, (df["egfr_2009"] < 60.0).to_numpy())
    nonblack_2021 = taylor_domain_proportion(df, "w_exam", dom_non_black, (df["egfr_2021"] < 60.0).to_numpy())
    overall_2021 = taylor_domain_proportion(df, "w_exam", valid_mask.to_numpy(), (df["egfr_2021"] < 60.0).to_numpy())

    return {
        "reference": "Walther et al. (2022), JAMA Netw Open 5(2):e220460, doi:10.1001/jamanetworkopen.2022.0460",
        "method_note": (
            "Walther et al. (2022) used multiple imputation for the 10.3% missing serum creatinine values. "
            "This validation check uses complete-case MEC-weighted estimates; direction and magnitude should match closely."
        ),
        "sample_size_2011_2018": total_participants,
        "published_sample_size": 39156,
        "sample_size_exact_match": total_participants == 39156,
        "black_egfr_lt_60_2009": round(black_2009["raw_estimate"] * 100.0, 2),
        "published_black_2009": 7.1,
        "black_egfr_lt_60_2021": round(black_2021["raw_estimate"] * 100.0, 2),
        "published_black_2021": 9.9,
        "black_delta_pp": round((black_2021["raw_estimate"] - black_2009["raw_estimate"]) * 100.0, 2),
        "non_black_egfr_lt_60_2009": round(nonblack_2009["raw_estimate"] * 100.0, 2),
        "published_non_black_2009": 7.5,
        "non_black_egfr_lt_60_2021": round(nonblack_2021["raw_estimate"] * 100.0, 2),
        "published_non_black_2021": 5.9,
        "non_black_delta_pp": round((nonblack_2021["raw_estimate"] - nonblack_2009["raw_estimate"]) * 100.0, 2),
        "overall_2021_weighted_millions": overall_2021["weighted_domain_millions"],
        "overall_2021_pct": round(overall_2021["raw_estimate"] * 100.0, 2),
    }


def main() -> None:
    """Download public NHANES XPTs, validate against Walther 2022, and compute Part 6 outputs."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    file_entries: list[dict[str, Any]] = []
    seen_files: set[str] = set()
    for _, yr, _, demo_f, mcq_f, bio_f, _, _ in MAIN_CYCLES:
        for fn in (demo_f, mcq_f, bio_f):
            if fn not in seen_files:
                file_entries.append(_download_xpt(yr, fn))
                seen_files.add(fn)
    for yr, fn in VALIDATION_2017_2018_FILES:
        if fn not in seen_files:
            file_entries.append(_download_xpt(yr, fn))
            seen_files.add(fn)

    manifest = {
        "schema_version": "like_you_nhanes_manifest/1.0",
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "base_url": BASE_URL,
        "files": file_entries,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Downloaded/verified {len(file_entries)} CDC NHANES XPT files.")

    # 1. Validation check against Walther et al. (2022).
    val = _run_walther_2022_validation()
    print("Walther 2022 validation:", json.dumps(val, indent=2))

    # 2. Main 5-cycle 11.2-year non-overlapping pool (2011-2023).
    frames = [
        _load_cycle_df(ck, span, 11.2, demo_f, mcq_f, bio_f, ew, iw)
        for ck, _, span, demo_f, mcq_f, bio_f, ew, iw in MAIN_CYCLES
    ]
    df = pd.concat(frames, ignore_index=True)

    # Target domain for eGFR rule reach: adults >= 20, self-reported HF (MCQ160B == 1), valid eGFR.
    hf_egfr_dom = (
        (df["RIDAGEYR"] >= 20.0)
        & (df["MCQ160B"] == 1.0)
        & df["egfr_2021"].notna()
    ).to_numpy()

    # Check if any discrete eGFR values land exactly on a threshold (rare for float equation).
    exact_ties = {
        str(t): int((hf_egfr_dom & (df["egfr_2021"].to_numpy() == float(t))).sum())
        for t in THRESHOLDS
    }

    overall_egfr: dict[str, Any] = {}
    by_age: dict[str, dict[str, Any]] = {}
    by_sex: dict[str, dict[str, Any]] = {}
    by_race: dict[str, dict[str, Any]] = {}
    overlap_notes: dict[str, str] = {}

    egfr_arr = df["egfr_2021"].to_numpy(dtype=float)
    for thr in THRESHOLDS:
        tk = f"lt_{thr}"
        evt = egfr_arr < float(thr)
        overall_egfr[tk] = taylor_domain_proportion(df, "w_exam", hf_egfr_dom, evt)
        overall_egfr[f"le_{thr}_sensitivity"] = taylor_domain_proportion(df, "w_exam", hf_egfr_dom, egfr_arr <= float(thr))

        by_age[tk] = {}
        for ag in ("20_to_64", "65_to_74", "75_plus"):
            mask = hf_egfr_dom & (df["age_group"].to_numpy() == ag)
            by_age[tk][ag] = taylor_domain_proportion(df, "w_exam", mask, evt)

        by_sex[tk] = {}
        for sx in ("female", "male"):
            mask = hf_egfr_dom & (df["sex_label"].to_numpy() == sx)
            by_sex[tk][sx] = taylor_domain_proportion(df, "w_exam", mask, evt)

        by_race[tk] = {}
        for rc in ("non_hispanic_white", "non_hispanic_black", "hispanic_latino", "non_hispanic_asian", "other_or_multiracial"):
            mask = hf_egfr_dom & (df["race_eth_label"].to_numpy() == rc)
            by_race[tk][rc] = taylor_domain_proportion(df, "w_exam", mask, evt)

        overlap_notes[tk] = (
            f"age: {_check_subgroup_overlap(by_age[tk])} "
            f"sex: {_check_subgroup_overlap(by_sex[tk])} "
            f"race_ethnicity: {_check_subgroup_overlap(by_race[tk])}"
        )

    # 3. Sensitivity: 2011-March 2020 (9.2 years) MEC-only pool (no Cobas 8000 / WTPH2YR change).
    sens_frames = [
        _load_cycle_df(ck, span, 9.2, demo_f, mcq_f, bio_f, ew, iw)
        for ck, _, span, demo_f, mcq_f, bio_f, ew, iw in MAIN_CYCLES[:4]
    ]
    sens_df = pd.concat(sens_frames, ignore_index=True)
    sens_dom = (
        (sens_df["RIDAGEYR"] >= 20.0)
        & (sens_df["MCQ160B"] == 1.0)
        & sens_df["egfr_2021"].notna()
    ).to_numpy()
    sens_out = {
        f"lt_{t}": taylor_domain_proportion(sens_df, "w_exam", sens_dom, sens_df["egfr_2021"].to_numpy(dtype=float) < float(t))
        for t in THRESHOLDS
    }

    # 4. US Adult Heart Failure Demographic Shares (interview weights, MCQ160B == 1, age >= 20).
    hf_int_dom = ((df["RIDAGEYR"] >= 20.0) & (df["MCQ160B"] == 1.0)).to_numpy()
    hf_shares: dict[str, dict[str, Any]] = {
        "sex": {
            sx: taylor_domain_proportion(df, "w_int", hf_int_dom, (df["sex_label"].to_numpy() == sx))
            for sx in ("female", "male")
        },
        "race_ethnicity": {
            rc: taylor_domain_proportion(df, "w_int", hf_int_dom, (df["race_eth_label"].to_numpy() == rc))
            for rc in ("non_hispanic_white", "non_hispanic_black", "hispanic_latino", "non_hispanic_asian", "other_or_multiracial")
        },
        "age_brackets": {
            "20_to_64": taylor_domain_proportion(df, "w_int", hf_int_dom, (df["age_group"].to_numpy() == "20_to_64")),
            "65_to_74": taylor_domain_proportion(df, "w_int", hf_int_dom, (df["age_group"].to_numpy() == "65_to_74")),
            "75_plus": taylor_domain_proportion(df, "w_int", hf_int_dom, (df["age_group"].to_numpy() == "75_plus")),
            "65_plus": taylor_domain_proportion(df, "w_int", hf_int_dom, (df["RIDAGEYR"].to_numpy(dtype=float) >= 65.0)),
        },
    }

    # Check exact sample counts inside the HF domain.
    n_hf_int = int((hf_int_dom & (df["w_int"].to_numpy(dtype=float) > 0)).sum())
    n_hf_egfr = int((hf_egfr_dom & (df["w_exam"].to_numpy(dtype=float) > 0)).sum())
    print(f"Pooled 2011-2023 HF domain: interview n={n_hf_int}, valid eGFR n={n_hf_egfr}")
    for thr in THRESHOLDS:
        r = overall_egfr[f"lt_{thr}"]
        print(f"  eGFR < {thr}: est={r['estimate']} CI=[{r['ci_low']}, {r['ci_high']}] suppressed={r['suppressed']} n_evt={r['n_events_unweighted']}/{r['n_unweighted']}")

    payload = {
        "schema_version": "like_you_nhanes_results/1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": (
            "CDC NCHS NHANES 2011-2012, 2013-2014, 2015-2016, 2017-March 2020, and 2021-2023 "
            "(11.2 survey years pooled, non-overlapping). eGFR via race-free 2021 CKD-EPI equation "
            "(Inker et al., 2021, doi:10.1056/NEJMoa2102953). Suppression via Parker et al. (2017), "
            "NCHS Vital Health Stat Series 2, No. 175."
        ),
        "caveats": list(CAVEATS),
        "thresholds": list(THRESHOLDS),
        "exact_threshold_ties": exact_ties,
        "hf_domain_counts": {
            "interview_weighted_n": n_hf_int,
            "egfr_weighted_n": n_hf_egfr,
        },
        "egfr_exclusion_overall": overall_egfr,
        "egfr_exclusion_by_age": by_age,
        "egfr_exclusion_by_sex": by_sex,
        "egfr_exclusion_by_race_ethnicity": by_race,
        "hf_demographic_shares": hf_shares,
        "sensitivity_2011_2020_mec_only": sens_out,
        "overlap_note": overlap_notes,
        "published_validation": val,
    }
    RESULTS_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {RESULTS_PATH}")


if __name__ == "__main__":
    main()
