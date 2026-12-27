"""Part 7: Build single-file offline interactive HTML picture (like_you/picture.html).

Reads only like_you/export/v1/ (and like_you/data/turned_away_audit_100.json if present).
Zero external scripts, stylesheets, fonts, icons, or network requests.
Uses five stacked horizontal lanes with direct labels (no legend), one accent color
(#0b6e69 filled circle) for Took part, dark outline square for Rule, and distinct gray
shapes for Few, Not reported, and Can't tell.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from like_you.stats_math import clopper_pearson_ci

EXPORT_DIR = REPO_ROOT / "like_you" / "export" / "v1"
DATA_DIR = REPO_ROOT / "like_you" / "data"
OUT_HTML = REPO_ROOT / "like_you" / "picture.html"

HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Heart failure trials: who was studied?</title>
<style>
  :root {
    --bg: #ffffff;
    --ink: #111111;
    --muted: #52525b;
    --soft: #9ca3af;
    --line: #e5e7eb;
    --accent: #0b6e69;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 15px;
    line-height: 1.45;
    overflow-x: hidden;
  }
  main {
    max-width: 960px;
    margin: 0 auto;
    padding: 18px 16px 36px;
  }
  h1 {
    font-size: 20px;
    font-weight: 600;
    margin: 0 0 4px;
    letter-spacing: -0.01em;
  }
  .sub {
    margin: 0 0 14px;
    color: var(--muted);
    font-size: 13px;
  }
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin: 0 0 12px;
  }
  .tabs button,
  .choices button,
  .scope-toggle button,
  .race-toggle {
    appearance: none;
    background: #ffffff;
    color: var(--ink);
    border: 1px solid #d4d4d8;
    border-radius: 3px;
    padding: 6px 10px;
    font-size: 13px;
    line-height: 1.2;
    cursor: pointer;
    font-family: inherit;
  }
  .tabs button[aria-pressed="true"],
  .choices button[aria-pressed="true"],
  .scope-toggle button[aria-pressed="true"] {
    border-color: var(--ink);
    background: var(--ink);
    color: #ffffff;
  }
  .tabs button:focus-visible,
  .choices button:focus-visible,
  .scope-toggle button:focus-visible,
  .race-toggle:focus-visible,
  .dot:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }
  .control-bar {
    border-top: 1px solid var(--line);
    border-bottom: 1px solid var(--line);
    padding: 12px 0;
    margin-bottom: 14px;
  }
  .control-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 6px;
  }
  .control-label {
    font-size: 14px;
    font-weight: 600;
  }
  .control-readout {
    font-size: 14px;
    font-variant-numeric: tabular-nums;
    color: var(--ink);
  }
  input[type="range"] {
    width: 100%;
    margin: 4px 0 2px;
    accent-color: var(--ink);
    cursor: pointer;
  }
  .ticks {
    position: relative;
    height: 16px;
    font-size: 11px;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
    margin-top: 2px;
  }
  .ticks span {
    position: absolute;
    top: 0;
    transform: translateX(-50%);
    white-space: nowrap;
  }
  .ticks span.tick-first {
    transform: none;
  }
  .ticks span.tick-last {
    transform: translateX(-100%);
  }
  [hidden] {
    display: none !important;
  }
  .choices {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 4px;
  }
  .race-box {
    margin-top: 8px;
  }
  .race-toggle {
    font-size: 12px;
    color: var(--muted);
    border-style: solid;
  }
  .scope-toggle {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-top: 10px;
    font-size: 12px;
    color: var(--muted);
  }
  .scope-toggle button {
    font-size: 12px;
    padding: 3px 8px;
  }
  .query-note {
    margin: 8px 0 0;
    font-size: 12px;
    color: var(--muted);
  }
  .chart-wrap {
    position: relative;
    width: 100%;
    min-height: 280px;
    margin: 8px 0 12px;
  }
  .lane-label {
    position: absolute;
    left: 0;
    width: 100%;
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    font-size: 13px;
    line-height: 1.2;
    border-top: 1px solid var(--line);
    padding-top: 6px;
    pointer-events: none;
  }
  .lane-label strong {
    font-weight: 600;
    color: var(--ink);
  }
  .lane-label .count {
    font-variant-numeric: tabular-nums;
    color: var(--muted);
    font-size: 12px;
  }
  .lane-hint {
    color: var(--muted);
    font-size: 11px;
    margin-left: 6px;
    font-weight: 400;
  }
  .dot-layer {
    position: relative;
    width: 100%;
    height: 100%;
  }
  .dot {
    position: absolute;
    top: 0;
    left: 0;
    padding: 0;
    margin: 0;
    border: 0;
    background: transparent;
    cursor: pointer;
    transform-origin: center center;
    transition: transform 180ms ease-out;
  }
  .dot.hidden {
    display: none;
  }
  /* Distinct shapes carry state without color. */
  .dot[data-state="TOOK PART"] {
    background: var(--accent);
    border-radius: 50%;
  }
  .dot[data-state="RULE"] {
    background: #ffffff;
    border: 2px solid var(--ink);
    border-radius: 0;
  }
  .dot[data-state="FEW"] {
    background: #ffffff;
    border: 1.75px solid var(--muted);
    border-radius: 0;
    clip-path: polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%);
    background: var(--muted);
  }
  .dot[data-state="FEW"]::after {
    content: "";
    position: absolute;
    inset: 1.5px;
    background: #ffffff;
    clip-path: polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%);
  }
  .dot[data-state="NOT REPORTED"] {
    background: var(--soft);
    border-radius: 50%;
  }
  .dot[data-state="CAN'T TELL"] {
    background: var(--muted);
    border-radius: 1px;
  }
  .dot.selected {
    outline: 2px solid var(--ink);
    outline-offset: 2px;
    z-index: 4;
  }
  .gap-line {
    border-top: 1px solid var(--ink);
    padding-top: 10px;
    margin: 10px 0 14px;
    font-size: 13px;
    color: var(--ink);
  }
  .detail-box {
    border-top: 1px solid var(--line);
    border-bottom: 1px solid var(--line);
    padding: 12px 0;
    margin: 10px 0 16px;
    font-size: 13px;
  }
  .detail-box h2 {
    font-size: 14px;
    font-weight: 600;
    margin: 0 0 4px;
  }
  .detail-meta {
    color: var(--muted);
    font-size: 12px;
    margin: 0 0 6px;
    font-variant-numeric: tabular-nums;
  }
  .detail-quote {
    margin: 6px 0;
    padding-left: 10px;
    border-left: 2px solid var(--ink);
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    color: var(--ink);
    white-space: pre-wrap;
    word-break: break-word;
  }
  .detail-box a {
    color: var(--accent);
    text-decoration: underline;
  }
  .detail-empty {
    color: var(--muted);
    font-size: 12px;
    margin: 0;
  }
  footer {
    margin-top: 18px;
    padding-top: 10px;
    border-top: 1px solid var(--line);
    font-size: 12px;
    color: var(--muted);
    line-height: 1.5;
  }
  footer p {
    margin: 0 0 6px;
  }
  @media (prefers-reduced-motion: reduce) {
    .dot {
      transition: none !important;
    }
  }
  @media (max-width: 480px) {
    main { padding: 14px 12px 28px; }
    h1 { font-size: 18px; }
    .lane-label { font-size: 12px; flex-wrap: wrap; gap: 2px 6px; }
    .lane-hint { display: inline; font-size: 11px; margin-left: 4px; }
  }
</style>
</head>
<body>
<main>
  <h1>Heart failure studies: who took part, and what kept people out</h1>
  <p class="sub" id="cohort-sub">Each mark is one heart failure study with posted results on ClinicalTrials.gov.</p>

  <div class="tabs" role="group" aria-label="Choose one characteristic">
    <button type="button" data-char="kidney" aria-pressed="true">Kidney number (eGFR)</button>
    <button type="button" data-char="age" aria-pressed="false">Age</button>
    <button type="button" data-char="sex" aria-pressed="false">Sex</button>
    <button type="button" data-char="lvef" aria-pressed="false">Heart function (LVEF)</button>
  </div>
  <div class="race-box">
    <button type="button" class="race-toggle" id="race-toggle" aria-expanded="false">Choose race or ethnicity (optional)</button>
    <div class="choices" id="race-choices" hidden role="group" aria-label="Race or ethnicity"></div>
  </div>

  <div class="control-bar">
    <div id="slider-panel">
      <div class="control-row">
        <span class="control-label" id="slider-label">Kidney number (eGFR)</span>
        <span class="control-readout" id="slider-readout">35 mL/min/1.73 m2</span>
      </div>
      <input type="range" id="value-slider" min="10" max="90" step="1" value="35" aria-labelledby="slider-label">
      <div class="ticks" id="slider-ticks"></div>
    </div>
    <div id="button-panel" hidden>
      <div class="control-row">
        <span class="control-label" id="button-label">Choose value</span>
        <span class="control-readout" id="button-readout"></span>
      </div>
      <div class="choices" id="value-buttons"></div>
    </div>
    <p class="query-note" id="query-note"></p>
    <div class="scope-toggle" role="group" aria-label="Study scope">
      <span>Show:</span>
      <button type="button" id="scope-all" aria-pressed="true">All 830</button>
      <button type="button" id="scope-main" aria-pressed="false">Main condition only (700)</button>
    </div>
  </div>

  <section class="chart-wrap" id="chart-wrap" aria-label="Study placement chart">
    <div class="lane-label" id="label-TOOK PART"><span><strong>Took part</strong><span class="lane-hint">filled circle</span></span><span class="count" id="count-TOOK PART">0</span></div>
    <div class="lane-label" id="label-RULE"><span><strong>A rule kept them out</strong><span class="lane-hint">outline square</span></span><span class="count" id="count-RULE">0</span></div>
    <div class="lane-label" id="label-FEW"><span><strong>Few took part</strong><span class="lane-hint">US-only vs US share, hollow diamond</span></span><span class="count" id="count-FEW">0</span></div>
    <div class="lane-label" id="label-NOT REPORTED"><span><strong>Not reported</strong><span class="lane-hint">small gray dot</span></span><span class="count" id="count-NOT REPORTED">0</span></div>
    <div class="lane-label" id="label-CAN'T TELL"><span><strong>Can't tell</strong><span class="lane-hint">gray dash</span></span><span class="count" id="count-CAN'T TELL">0</span></div>
    <div class="dot-layer" id="dot-layer"></div>
  </section>

  <p class="gap-line" id="gap-line"></p>

  <section class="detail-box" id="detail-box" aria-live="polite">
    <p class="detail-empty">Tap or select any mark above to see that study's name, number, exact rule quote or count, and ClinicalTrials.gov link.</p>
  </section>

  <footer>
    <p id="footer-source"></p>
    <p id="footer-audit"></p>
    <p>Not medical advice. Being left out of a study does not mean a treatment won't work for you.</p>
    <p>One characteristic is checked at a time and never combined into a single score. Race is never used as a stand-in for biology. Public registry silence on who was turned away does not mean site logs or published papers lacked that record.</p>
  </footer>
</main>

<script>
const DATA = __PAYLOAD_JSON__;
(function () {
  "use strict";

  const LANES = ["TOOK PART", "RULE", "FEW", "NOT REPORTED", "CAN'T TELL"];
  const RACE_ETH_OPTIONS = [
    { char: "race", value: "black_african_american", label: "Black or African American" },
    { char: "race", value: "white", label: "White" },
    { char: "race", value: "asian", label: "Asian" },
    { char: "race", value: "american_indian_alaska_native", label: "American Indian / Alaska Native" },
    { char: "race", value: "native_hawaiian_pacific_islander", label: "Native Hawaiian / Pacific Islander" },
    { char: "race", value: "more_than_one_race", label: "More than one race" },
    { char: "ethnicity", value: "hispanic_latino", label: "Hispanic or Latino" },
    { char: "ethnicity", value: "not_hispanic_latino", label: "Not Hispanic or Latino" }
  ];
  const SEX_OPTIONS = [
    { value: "female", label: "Woman" },
    { value: "male", label: "Man" }
  ];
  const LVEF_OPTIONS = [
    { value: 25, label: "25%" },
    { value: 32, label: "32%" },
    { value: 38, label: "38%" },
    { value: 45, label: "45%" },
    { value: 55, label: "55%" }
  ];

  const RACE_MAP_NHANES = {
    white: "non_hispanic_white",
    black_african_american: "non_hispanic_black",
    asian: "non_hispanic_asian"
  };

  let state = {
    char: "kidney",
    value: 35,
    scope: "all",
    selectedNct: null
  };

  function matchComparison(val, comp, limit, limitHigh) {
    if (limit === null || limit === undefined || !comp) return false;
    if (comp === "<") return val < limit;
    if (comp === "<=") return val <= limit;
    if (comp === ">") return val > limit;
    if (comp === ">=") return val >= limit;
    if (comp === "=") return val === limit;
    if (comp === "between" && limitHigh !== null && limitHigh !== undefined) {
      return val >= limit && val <= limitHigh;
    }
    return false;
  }

  function ageUnitFactor(unit) {
    if (!unit) return 1.0;
    const ul = String(unit).trim().toLowerCase();
    if (ul.startsWith("month") || ul.startsWith("mo")) return 1.0 / 12.0;
    if (ul.startsWith("week") || ul.startsWith("wk")) return 1.0 / 52.0;
    if (ul.startsWith("day")) return 1.0 / 365.0;
    return 1.0;
  }

  function normRuleLimits(rule, isAge) {
    const f = isAge ? ageUnitFactor(rule.u) : 1.0;
    const lo = (rule.lo !== null && rule.lo !== undefined) ? Number(rule.lo) * f : null;
    const hi = (rule.hi !== null && rule.hi !== undefined) ? Number(rule.hi) * f : null;
    return [lo, hi];
  }

  function ruleExcludes(rule, val, isAge) {
    if (rule.c) return false;
    const pair = normRuleLimits(rule, !!isAge);
    const matched = matchComparison(val, rule.op, pair[0], pair[1]);
    if (rule.s === "must_not_have") return matched;
    if (rule.s === "must_have") return !matched;
    return false;
  }

  function findExcludingRule(exactRules, val, isAge) {
    const uncond = exactRules.filter(function (r) { return !r.c; });
    for (let i = 0; i < uncond.length; i++) {
      if (uncond[i].s === "must_not_have" && ruleExcludes(uncond[i], val, isAge)) {
        return uncond[i];
      }
    }
    const mustHave = uncond.filter(function (r) {
      return r.s === "must_have" && r.op && r.lo !== null && r.lo !== undefined;
    });
    if (mustHave.length === 0) return null;

    const mandatory = mustHave.filter(function (r) { return !r.ap; });
    for (let i = 0; i < mandatory.length; i++) {
      if (ruleExcludes(mandatory[i], val, isAge)) {
        return mandatory[i];
      }
    }

    const alternatives = mustHave.filter(function (r) { return !!r.ap; });
    if (alternatives.length === 0) return null;

    const byClause = {};
    const clauseOrder = [];
    for (let i = 0; i < alternatives.length; i++) {
      const ck = String(alternatives[i].ci);
      if (!byClause[ck]) {
        byClause[ck] = [];
        clauseOrder.push(ck);
      }
      byClause[ck].push(alternatives[i]);
    }
    function isValidPair(cLo, lLo, cHi, lHi) {
      return (lLo < lHi) || (lLo === lHi && cLo === ">=" && cHi === "<=");
    }
    const rawPathways = [];
    for (let k = 0; k < clauseOrder.length; k++) {
      const clRules = byClause[clauseOrder[k]];
      if (clRules.length === 2) {
        const c0 = clRules[0].op, c1 = clRules[1].op;
        const l0 = normRuleLimits(clRules[0], isAge)[0];
        const l1 = normRuleLimits(clRules[1], isAge)[0];
        if (l0 !== null && l1 !== null) {
          if ((c0 === ">" || c0 === ">=") && (c1 === "<" || c1 === "<=") && isValidPair(c0, l0, c1, l1)) {
            rawPathways.push([clRules[0], clRules[1]]);
            continue;
          }
          if ((c1 === ">" || c1 === ">=") && (c0 === "<" || c0 === "<=") && isValidPair(c1, l1, c0, l0)) {
            rawPathways.push([clRules[1], clRules[0]]);
            continue;
          }
        }
      }
      for (let j = 0; j < clRules.length; j++) rawPathways.push([clRules[j]]);
    }
    const seenSig = {};
    let pathways = [];
    for (let i = 0; i < rawPathways.length; i++) {
      const pw = rawPathways[i];
      const sig = pw.map(function (r) {
        const p = normRuleLimits(r, isAge);
        return r.op + "|" + String(p[0]) + "|" + String(p[1]);
      }).join(";");
      if (!seenSig[sig]) {
        seenSig[sig] = true;
        pathways.push(pw);
      }
    }
    if (pathways.length === 2 && pathways[0].length === 1 && pathways[1].length === 1) {
      const r0 = pathways[0][0], r1 = pathways[1][0];
      const c0 = r0.op, c1 = r1.op;
      const l0 = normRuleLimits(r0, isAge)[0];
      const l1 = normRuleLimits(r1, isAge)[0];
      if (l0 !== null && l1 !== null) {
        if ((c0 === ">" || c0 === ">=") && (c1 === "<" || c1 === "<=") && isValidPair(c0, l0, c1, l1)) {
          pathways = [[r0, r1]];
        } else if ((c1 === ">" || c1 === ">=") && (c0 === "<" || c0 === "<=") && isValidPair(c1, l1, c0, l0)) {
          pathways = [[r1, r0]];
        }
      }
    }
    let firstFail = null;
    for (let i = 0; i < pathways.length; i++) {
      const pw = pathways[i];
      let pwFail = null;
      for (let j = 0; j < pw.length; j++) {
        if (ruleExcludes(pw[j], val, isAge)) {
          pwFail = pw[j];
          break;
        }
      }
      if (pwFail === null) return null;
      if (firstFail === null) firstFail = pwFail;
    }
    return firstFail;
  }

  function findTriggeredConditionalRule(exactRules, val, isAge) {
    const condRules = exactRules.filter(function (r) {
      return r.c && r.op && r.lo !== null && r.lo !== undefined;
    });
    if (condRules.length === 0) return null;
    for (let i = 0; i < condRules.length; i++) {
      const r = condRules[i];
      if (r.s === "must_not_have") {
        const pair = normRuleLimits(r, isAge);
        if (pair[0] !== null && matchComparison(val, r.op, pair[0], pair[1])) {
          return r;
        }
      }
    }
    const hasUncondMustHave = exactRules.some(function (r) {
      return !r.c && r.s === "must_have";
    });
    if (!hasUncondMustHave) {
      const condMh = condRules.filter(function (r) { return r.s === "must_have"; });
      if (condMh.length > 0) {
        let anyPass = false;
        for (let i = 0; i < condMh.length; i++) {
          const pair = normRuleLimits(condMh[i], isAge);
          if (pair[0] !== null && matchComparison(val, condMh[i].op, pair[0], pair[1])) {
            anyPass = true;
            break;
          }
        }
        if (!anyPass) return condMh[0];
      }
    }
    return null;
  }

  function lookupBench(family, key) {
    const fam = (DATA.benchmarks || {})[family] || {};
    const entry = fam[key];
    if (!entry || entry.suppressed || entry.estimate === null || entry.estimate === undefined) {
      return null;
    }
    return entry;
  }

  function compareUsCount(cnt, total, usOnly, bench, cpLo, cpHi, benchNote) {
    if (total === null || total === undefined || total <= 0) {
      return { state: "CAN'T TELL", detail: "table total is zero or missing", comp: null };
    }
    const share = cnt / total;
    if (!usOnly) {
      if (cnt === 0) {
        return {
          state: "CAN'T TELL",
          detail: "0 enrolled; no fair comparison here (study has sites outside the US or none listed)",
          comp: { trial_share: share, trial_ci_low: cpLo, trial_ci_high: cpHi }
        };
      }
      return {
        state: "TOOK PART",
        detail: "no fair comparison here (study has sites outside the US or none listed)",
        comp: { trial_share: share, trial_ci_low: cpLo, trial_ci_high: cpHi }
      };
    }
    if (!bench) {
      if (cnt === 0) {
        return {
          state: "CAN'T TELL",
          detail: "0 enrolled; no sound US benchmark available for this group",
          comp: { trial_share: share, trial_ci_low: cpLo, trial_ci_high: cpHi }
        };
      }
      return {
        state: "TOOK PART",
        detail: "no sound US benchmark available for this group",
        comp: { trial_share: share, trial_ci_low: cpLo, trial_ci_high: cpHi }
      };
    }
    const comp = {
      trial_share: share,
      trial_ci_low: cpLo,
      trial_ci_high: cpHi,
      benchmark_share: bench.estimate,
      benchmark_ci_low: bench.ci_low,
      benchmark_ci_high: bench.ci_high,
      benchmark_note: benchNote || null
    };
    if (cnt === 0 || (share < 0.80 * bench.estimate && cpHi < bench.ci_low)) {
      return {
        state: "FEW",
        detail: cnt === 0
          ? "0 enrolled in a US-only study"
          : "US-only study share is below 80% of the US heart failure benchmark and upper 95% interval is below benchmark lower bound",
        comp
      };
    }
    return {
      state: "TOOK PART",
      detail: "US-only study compared with US heart failure benchmark",
      comp
    };
  }

  function classifyTrial(t, ch, value) {
    const labMap = {
      kidney: "egfr",
      creatinine_clearance: "creatinine_clearance",
      lvef: "lvef",
      potassium: "potassium",
      sbp: "sbp",
      dbp: "dbp"
    };
    const COMPAT_UNITS = {
      egfr: ["ml/min/1.73m2", "ml/min/1.732m2", "ml/min"],
      creatinine_clearance: ["ml/min", "cc/min"],
      potassium: ["mmol/l", "meq/l"],
      lvef: ["%"],
      sbp: ["mmhg"],
      dbp: ["mmhg"],
      age: ["years", "year", "months", "month", "mo", "weeks", "week", "wk", "days", "day"]
    };
    function isCompatibleUnit(measure, unit) {
      if (unit === null || unit === undefined || String(unit).trim() === "") return true;
      const allowed = COMPAT_UNITS[measure];
      if (!allowed) return true;
      return allowed.indexOf(String(unit).trim().toLowerCase()) !== -1;
    }

    if (labMap[ch]) {
      const m = labMap[ch];
      const numVal = Number(value);
      const exact = t.ru.filter(function (r) { return r.m === m; });
      const compat = exact.filter(function (r) { return isCompatibleUnit(m, r.u); });
      const incompat = exact.filter(function (r) { return !isCompatibleUnit(m, r.u); });
      const excl = findExcludingRule(compat, numVal, false);
      if (excl) {
        return { state: "RULE", detail: "excluded by posted rule", quote: excl.q, rule: excl };
      }
      const condHit = findTriggeredConditionalRule(compat, numVal, false);
      if (condHit) {
        return {
          state: "CAN'T TELL",
          detail: "conditional rule depends on other factors",
          quote: condHit.q,
          rule: condHit,
          note: "Conditional rule (" + (condHit.cn || "extra condition") + "): cannot tell from this characteristic alone."
        };
      }
      if (incompat.length > 0) {
        const bad = incompat[0];
        const badUnit = (bad.uq !== null && bad.uq !== undefined) ? bad.uq : bad.u;
        return {
          state: "CAN'T TELL",
          detail: "rule unit is incompatible or ambiguous",
          quote: bad.q,
          rule: bad,
          note: "Posted rule uses unit '" + badUnit + "', which cannot be compared directly with this input."
        };
      }
      const uncondExact = compat.filter(function (r) { return !r.c; });
      if (ch === "kidney" && uncondExact.length === 0) {
        const crcl = t.ru.filter(function (r) { return r.m === "creatinine_clearance" && !r.c; })
          .concat(t.ru.filter(function (r) { return r.m === "creatinine_clearance" && r.c; }));
        if (crcl.length > 0) {
          return {
            state: "CAN'T TELL",
            detail: "rule uses creatinine clearance, not eGFR",
            quote: crcl[0].q,
            rule: crcl[0],
            note: "Creatinine clearance (mL/min) is not converted to eGFR (mL/min/1.73 m2)."
          };
        }
        if (t.qr) {
          return {
            state: "CAN'T TELL",
            detail: "qualitative kidney rule with no numeric limit",
            note: "Study text mentions excluding kidney disease or renal impairment without a numeric eGFR threshold."
          };
        }
      }
      const hasCond = compat.some(function (r) { return r.c; });
      return {
        state: "NOT REPORTED",
        detail: "allowed, number not reported",
        note: "No unconditional posted rule blocks this value, and registry results do not report how many enrolled participants had a value near it." +
          (hasCond ? " Conditional or historical rule also present; not triggered by this value." : "")
      };
    }

    if (ch === "age") {
      const ageVal = Number(value);
      const ageRules = t.ru.filter(function (r) { return r.m === "age"; });
      const compatAge = ageRules.filter(function (r) { return isCompatibleUnit("age", r.u); });
      const incompatAge = ageRules.filter(function (r) { return !isCompatibleUnit("age", r.u); });
      const exclAge = findExcludingRule(compatAge, ageVal, true);
      if (exclAge) {
        return { state: "RULE", detail: "excluded by posted age rule", quote: exclAge.q, rule: exclAge };
      }
      if (t.mn !== null && ageVal < t.mn) {
        return { state: "RULE", detail: "excluded by posted minimum age", quote: "minimumAge: " + t.mn_raw };
      }
      if (t.mx !== null && ageVal > t.mx) {
        return { state: "RULE", detail: "excluded by posted maximum age", quote: "maximumAge: " + t.mx_raw };
      }
      const condAge = findTriggeredConditionalRule(compatAge, ageVal, true);
      if (condAge) {
        return {
          state: "CAN'T TELL",
          detail: "conditional age rule depends on other factors",
          quote: condAge.q,
          rule: condAge,
          note: "Conditional age rule (" + (condAge.cn || "extra condition") + "): cannot tell from age alone."
        };
      }
      if (incompatAge.length > 0) {
        const badAge = incompatAge[0];
        const badAgeUnit = (badAge.uq !== null && badAge.uq !== undefined) ? badAge.uq : badAge.u;
        return {
          state: "CAN'T TELL",
          detail: "rule unit is incompatible or ambiguous",
          quote: badAge.q,
          rule: badAge,
          note: "Posted rule uses unit '" + badAgeUnit + "', which cannot be compared directly with age in years."
        };
      }
      if (!t.ag || !t.ag.cat) {
        return {
          state: "NOT REPORTED",
          detail: t.ag && t.ag.st === "reported_continuous_only"
            ? "average age only; age groups not posted"
            : "age groups not posted (" + (t.ag ? t.ag.st : "not_reported") + ")",
          note: t.ag && t.ag.st === "reported_continuous_only"
            ? "Only continuous age summary posted; cannot determine counts for a specific age without posted age groups."
            : null
        };
      }
      const matches = [];
      for (let i = 0; i < t.ag.br.length; i++) {
        const b = t.ag.br[i];
        if (b.lo !== null && ageVal >= b.lo && (b.hi === null || ageVal < b.hi)) {
          matches.push(b);
        }
      }
      if (matches.length !== 1) {
        return {
          state: "CAN'T TELL",
          detail: "posted age groups do not isolate this age clearly",
          note: "Matched " + matches.length + " bracket(s) for age " + ageVal + "."
        };
      }
      const br = matches[0];
      if (br.lo !== null && br.lo < 50 && (br.hi === null || (br.w !== null && br.w > 25))) {
        return {
          state: "CAN'T TELL",
          detail: "age group is too wide to tell",
          count: br.c,
          total: t.ag.tot,
          bracket: br.lbl,
          width: br.w,
          note: "Posted bracket '" + br.lbl + "' spans too many years to isolate age " + ageVal + "."
        };
      }
      if (br.c === null || t.ag.tot === null) {
        return { state: "NOT REPORTED", detail: "bracket count not posted", bracket: br.lbl, width: br.w };
      }
      let bench = null;
      if (br.lo === 65 && br.hi === null) bench = lookupBench("age_brackets", "65_plus");
      else if (br.lo === 75 && br.hi === null) bench = lookupBench("age_brackets", "75_plus");
      else if (br.lo === 65 && br.hi === 75) bench = lookupBench("age_brackets", "65_to_74");
      else if (br.lo === 20 && br.hi === 65) bench = lookupBench("age_brackets", "20_to_64");
      const cmp = compareUsCount(
        br.c, t.ag.tot, t.us, bench, br.cp_lo, br.cp_hi,
        br.w !== null ? "Matched posted bracket '" + br.lbl + "' (width " + br.w + " years)." : "Matched open-ended bracket '" + br.lbl + "'."
      );
      return {
        state: cmp.state,
        detail: cmp.detail,
        count: br.c,
        total: t.ag.tot,
        bracket: br.lbl,
        width: br.w,
        comp: cmp.comp,
        note: "Count is for the entire posted bracket '" + br.lbl + "' (width: " + (br.w === null ? "open upper band" : br.w + " years") + "), not age " + ageVal + " alone."
      };
    }

    if (ch === "sex") {
      const sk = value;
      const ss = (t.ss || "").toUpperCase();
      if ((sk === "female" && ss === "MALE") || (sk === "male" && ss === "FEMALE")) {
        return { state: "RULE", detail: "study is restricted to " + ss.toLowerCase() + " participants", quote: "sex: " + ss };
      }
      if (!t.sx || !t.sx.rep) {
        return { state: "NOT REPORTED", detail: "sex not reported (" + (t.sx ? t.sx.st : "not_reported") + ")" };
      }
      const entry = t.sx[sk];
      if (!entry || entry.st === "category_not_listed" || entry.c === null) {
        return { state: "NOT REPORTED", detail: sk + " row not listed in sex table", total: t.sx.tot };
      }
      const bench = lookupBench("sex", sk);
      const cmp = compareUsCount(entry.c, t.sx.tot || 0, t.us, bench, entry.cp_lo, entry.cp_hi, null);
      return { state: cmp.state, detail: cmp.detail, count: entry.c, total: t.sx.tot, comp: cmp.comp };
    }

    if (ch === "race") {
      if (!t.rc || !t.rc.rep) {
        return { state: "NOT REPORTED", detail: "race breakdown not reported" };
      }
      const entry = (t.rc.g || {})[value];
      if (!entry || entry.st === "category_not_listed" || entry.c === null) {
        return { state: "NOT REPORTED", detail: "this race category was not listed as a row in the posted table", total: t.rc.tot };
      }
      const nhKey = RACE_MAP_NHANES[value] || null;
      const bench = nhKey ? lookupBench("race_ethnicity", nhKey) : null;
      const note = bench ? "Caution: ClinicalTrials.gov race counts include Hispanic and non-Hispanic people together, while NHANES RIDRETH3 separates non-Hispanic race groups." : null;
      const cmp = compareUsCount(entry.c, t.rc.tot || 0, t.us, bench, entry.cp_lo, entry.cp_hi, note);
      return { state: cmp.state, detail: cmp.detail, count: entry.c, total: t.rc.tot, comp: cmp.comp, note };
    }

    if (ch === "ethnicity") {
      if (!t.et || !t.et.rep) {
        return { state: "NOT REPORTED", detail: "ethnicity breakdown not reported" };
      }
      const entry = (t.et.g || {})[value];
      if (!entry || entry.st === "category_not_listed" || entry.c === null) {
        return { state: "NOT REPORTED", detail: "this ethnicity category was not listed as a row in the posted table", total: t.et.tot };
      }
      const bench = value === "hispanic_latino" ? lookupBench("race_ethnicity", "hispanic_latino") : null;
      const cmp = compareUsCount(entry.c, t.et.tot || 0, t.us, bench, entry.cp_lo, entry.cp_hi, null);
      return { state: cmp.state, detail: cmp.detail, count: entry.c, total: t.et.tot, comp: cmp.comp };
    }

    return { state: "CAN'T TELL", detail: "unsupported characteristic" };
  }

  window.__LIKE_YOU_CLASSIFY = classifyTrial;

  const dotLayer = document.getElementById("dot-layer");
  const chartWrap = document.getElementById("chart-wrap");
  const dotEls = {};
  const lastResults = {};

  DATA.trials.forEach(function (t) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "dot";
    btn.dataset.nct = t.nct;
    btn.setAttribute("aria-label", t.nct + " " + (t.ac || t.nm));
    btn.addEventListener("click", function () {
      state.selectedNct = t.nct;
      updateSelectionHighlight();
      renderDetail(t, lastResults[t.nct]);
    });
    dotLayer.appendChild(btn);
    dotEls[t.nct] = btn;
  });

  function updateSelectionHighlight() {
    DATA.trials.forEach(function (t) {
      dotEls[t.nct].classList.toggle("selected", t.nct === state.selectedNct);
    });
  }

  function pct(x) {
    if (x === null || x === undefined) return "n/a";
    return (x * 100).toFixed(1) + "%";
  }

  function renderDetail(t, res) {
    const box = document.getElementById("detail-box");
    box.textContent = "";
    if (!t || !res) {
      const p = document.createElement("p");
      p.className = "detail-empty";
      p.textContent = "Tap or select any mark above to see that study's name, number, exact rule quote or count, and ClinicalTrials.gov link.";
      box.appendChild(p);
      return;
    }
    const h2 = document.createElement("h2");
    h2.textContent = (t.ac ? t.ac + ": " : "") + t.nm;
    box.appendChild(h2);

    const meta = document.createElement("p");
    meta.className = "detail-meta";
    const parts = [t.nct, res.state + (res.detail ? ": " + res.detail : ""), t.us ? "US sites only" : "Not US-only"];
    if (t.en !== null && t.en !== undefined) parts.push(t.en.toLocaleString() + " enrolled");
    meta.textContent = parts.join(" | ");
    box.appendChild(meta);

    if (res.count !== undefined && res.count !== null) {
      const cp = document.createElement("p");
      cp.style.margin = "4px 0";
      let line = "Posted count in baseline table: " + res.count.toLocaleString() + " of " + (res.total !== null && res.total !== undefined ? res.total.toLocaleString() : "unknown");
      if (res.bracket) line += " in bracket '" + res.bracket + "'";
      if (res.comp && res.comp.benchmark_share !== undefined) {
        line += " (" + pct(res.comp.trial_share) + ", 95% CI " + pct(res.comp.trial_ci_low) + " to " + pct(res.comp.trial_ci_high) +
          "; US HF benchmark " + pct(res.comp.benchmark_share) + ", 95% CI " + pct(res.comp.benchmark_ci_low) + " to " + pct(res.comp.benchmark_ci_high) + ")";
      } else if (res.comp && res.comp.trial_share !== undefined) {
        line += " (" + pct(res.comp.trial_share) + ")";
      }
      cp.textContent = line;
      box.appendChild(cp);
    }

    if (res.rule) {
      const rp = document.createElement("p");
      rp.style.margin = "4px 0";
      const uRaw = (res.rule.uq !== null && res.rule.uq !== undefined)
        ? String(res.rule.uq).replace(/\\\\/g, "")
        : "no unit written in quote";
      const limTxt = res.rule.op === "between" && res.rule.hi !== null && res.rule.hi !== undefined
        ? res.rule.lo + " to " + res.rule.hi
        : res.rule.op + " " + res.rule.lo;
      rp.textContent = "Rule limit read: " + res.rule.m + " " + limTxt + " (" + uRaw + ")";
      box.appendChild(rp);
    }

    if (res.quote) {
      const q = document.createElement("div");
      q.className = "detail-quote";
      q.textContent = res.quote.replace(/\\\\/g, "");
      box.appendChild(q);
    }

    if (res.note) {
      const np = document.createElement("p");
      np.style.margin = "4px 0";
      np.style.color = "#52525b";
      np.style.fontSize = "12px";
      np.textContent = res.note;
      box.appendChild(np);
    }

    const link = document.createElement("a");
    link.href = "https://clinicaltrials.gov/study/" + t.nct;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "Open " + t.nct + " on ClinicalTrials.gov";
    box.appendChild(link);
  }

  function layout() {
    const width = Math.max(280, chartWrap.clientWidth || 360);
    const isNarrow = width < 480;
    const dotSize = isNarrow ? 7 : 8;
    const gap = isNarrow ? 3 : 4;
    const step = dotSize + gap;
    const cols = Math.max(10, Math.floor(width / step));

    const groups = {
      "TOOK PART": [],
      "RULE": [],
      "FEW": [],
      "NOT REPORTED": [],
      "CAN'T TELL": []
    };

    const visibleTrials = DATA.trials.filter(function (t) {
      return state.scope === "all" || t.mh === "yes";
    });

    DATA.trials.forEach(function (t) {
      const el = dotEls[t.nct];
      if (state.scope !== "all" && t.mh !== "yes") {
        el.classList.add("hidden");
        return;
      }
      el.classList.remove("hidden");
      const res = classifyTrial(t, state.char, state.value);
      lastResults[t.nct] = res;
      el.dataset.state = res.state;
      groups[res.state].push(t);
    });

    const nrHint = document.querySelector("#label-NOT\\ REPORTED .lane-hint");
    if (nrHint) {
      if (state.char === "kidney" || state.char === "lvef") {
        nrHint.textContent = "allowed by rules, count not reported";
      } else {
        nrHint.textContent = "study did not report this group";
      }
    }

    let y = 0;
    LANES.forEach(function (lane) {
      const items = groups[lane];
      const lblEl = document.getElementById("label-" + lane);
      const cntEl = document.getElementById("count-" + lane);
      lblEl.style.top = y + "px";
      cntEl.textContent = items.length + (items.length === 1 ? " study" : " studies");
      const laneTop = y + (isNarrow ? 34 : 26);
      const rows = Math.max(1, Math.ceil(items.length / cols));
      const shapeH = lane === "CAN'T TELL" ? 3 : dotSize;
      items.forEach(function (t, idx) {
        const col = idx % cols;
        const row = Math.floor(idx / cols);
        const x = col * step;
        const py = laneTop + row * step + (lane === "CAN'T TELL" ? Math.floor((dotSize - shapeH) / 2) : 0);
        const el = dotEls[t.nct];
        el.style.width = dotSize + "px";
        el.style.height = shapeH + "px";
        el.style.transform = "translate3d(" + x + "px," + py + "px,0)";
      });
      y = laneTop + rows * step + (items.length === 0 ? 4 : 10);
    });

    chartWrap.style.height = y + "px";

    if (state.selectedNct) {
      const found = visibleTrials.find(function (t) { return t.nct === state.selectedNct; });
      if (found) renderDetail(found, lastResults[found.nct]);
      else {
        state.selectedNct = null;
        renderDetail(null, null);
      }
    }

    const qn = document.getElementById("query-note");
    if (state.char === "kidney") {
      qn.textContent = "Studies post kidney limits rather than how many enrolled people had each value, so allowed studies sit under Not reported (allowed, count not posted). Drag left from 60 down to 15 to watch studies move into A rule kept them out. Creatinine clearance rules appear under Can't tell.";
    } else if (state.char === "age") {
      const ab = Number(state.value) >= 75 ? lookupBench("age", "75_plus") : (Number(state.value) >= 65 ? lookupBench("age", "65_to_74") : lookupBench("age", "20_to_64"));
      const abTxt = ab ? (" US HF benchmark for this age band: " + pct(ab.estimate) + " (95% CI " + pct(ab.ci_low) + " to " + pct(ab.ci_high) + ").") : "";
      qn.textContent = "Average age does not show how many people were that age. Only posted age brackets are counted; wide catch-all brackets appear under Can't tell." + abTxt + " Rule reliability: check the quote first (7/40 with a limit; 8/60 studies).";
    } else if (state.char === "sex") {
      const sb = lookupBench("sex", state.value);
      const sbTxt = sb ? (" US HF benchmark: " + pct(sb.estimate) + " (95% CI " + pct(sb.ci_low) + " to " + pct(sb.ci_high) + ").") : "";
      qn.textContent = "Few took part applies only to US-only studies compared with the NHANES US adult heart failure benchmark (with 95% confidence intervals)." + sbTxt;
    } else if (state.char === "lvef") {
      qn.textContent = "Studies post heart function limits rather than how many enrolled people had each value, so allowed studies appear under Not reported (allowed, count not posted). Rule reliability: check the quote first (4/24 with a limit; 5/60 studies).";
    } else {
      const rMap = { white: "non_hispanic_white", black_african_american: "non_hispanic_black", asian: "non_hispanic_asian" };
      const rb = state.char === "ethnicity"
        ? (state.value === "hispanic_latino" ? lookupBench("race_ethnicity", "hispanic_latino") : null)
        : (rMap[state.value] ? lookupBench("race_ethnicity", rMap[state.value]) : null);
      const rbTxt = rb ? (" US HF benchmark: " + pct(rb.estimate) + " (95% CI " + pct(rb.ci_low) + " to " + pct(rb.ci_high) + ").") : " No unsuppressed NHANES benchmark is used for this group.";
      qn.textContent = "Race/ethnicity is optional and never combined with other fields. Few took part applies only to US-only studies with an unsuppressed NHANES US heart failure benchmark." + rbTxt;
    }

    const sub = document.getElementById("cohort-sub");
    sub.textContent = state.scope === "all"
      ? "Each mark is one of " + DATA.trials.length + " heart failure studies with posted results on ClinicalTrials.gov."
      : "Showing " + visibleTrials.length + " studies where heart failure is a main condition (excluding " + (DATA.trials.length - visibleTrials.length) + " multi-condition studies).";
  }

  function setControls() {
    const sliderPanel = document.getElementById("slider-panel");
    const buttonPanel = document.getElementById("button-panel");
    const slider = document.getElementById("value-slider");
    const sLabel = document.getElementById("slider-label");
    const sReadout = document.getElementById("slider-readout");
    const sTicks = document.getElementById("slider-ticks");
    const bLabel = document.getElementById("button-label");
    const bReadout = document.getElementById("button-readout");
    const bWrap = document.getElementById("value-buttons");

    document.querySelectorAll(".tabs button").forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.dataset.char === state.char ? "true" : "false");
    });
    document.querySelectorAll("#race-choices button").forEach(function (btn) {
      const active = btn.dataset.char === state.char && btn.dataset.value === state.value;
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    if (state.char === "kidney") {
      sliderPanel.hidden = false;
      buttonPanel.hidden = true;
      slider.min = "10";
      slider.max = "90";
      slider.step = "1";
      slider.value = String(state.value);
      sLabel.textContent = "Kidney number (eGFR)";
      sReadout.textContent = state.value + " mL/min/1.73 m2";
      sTicks.textContent = "";
      [10, 20, 30, 45, 60, 75, 90].forEach(function (n, idx, arr) {
        const sp = document.createElement("span");
        sp.textContent = String(n);
        sp.style.left = (((n - 10) / (90 - 10)) * 100) + "%";
        if (idx === 0) sp.className = "tick-first";
        else if (idx === arr.length - 1) sp.className = "tick-last";
        sTicks.appendChild(sp);
      });
    } else if (state.char === "age") {
      sliderPanel.hidden = false;
      buttonPanel.hidden = true;
      slider.min = "18";
      slider.max = "95";
      slider.step = "1";
      slider.value = String(state.value);
      sLabel.textContent = "Age";
      sReadout.textContent = state.value + " years";
      sTicks.textContent = "";
      [18, 30, 45, 60, 75, 95].forEach(function (n, idx, arr) {
        const sp = document.createElement("span");
        sp.textContent = String(n);
        sp.style.left = (((n - 18) / (95 - 18)) * 100) + "%";
        if (idx === 0) sp.className = "tick-first";
        else if (idx === arr.length - 1) sp.className = "tick-last";
        sTicks.appendChild(sp);
      });
    } else if (state.char === "sex") {
      sliderPanel.hidden = true;
      buttonPanel.hidden = false;
      bLabel.textContent = "Sex";
      bReadout.textContent = state.value === "female" ? "Woman" : "Man";
      bWrap.textContent = "";
      SEX_OPTIONS.forEach(function (opt) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = opt.label;
        b.setAttribute("aria-pressed", opt.value === state.value ? "true" : "false");
        b.addEventListener("click", function () {
          state.value = opt.value;
          setControls();
          layout();
        });
        bWrap.appendChild(b);
      });
    } else if (state.char === "lvef") {
      sliderPanel.hidden = true;
      buttonPanel.hidden = false;
      bLabel.textContent = "Heart function (LVEF)";
      bReadout.textContent = state.value + "%";
      bWrap.textContent = "";
      LVEF_OPTIONS.forEach(function (opt) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = opt.label;
        b.setAttribute("aria-pressed", opt.value === state.value ? "true" : "false");
        b.addEventListener("click", function () {
          state.value = opt.value;
          setControls();
          layout();
        });
        bWrap.appendChild(b);
      });
    } else {
      sliderPanel.hidden = true;
      buttonPanel.hidden = true;
    }
  }

  document.querySelectorAll(".tabs button").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const ch = btn.dataset.char;
      state.char = ch;
      if (ch === "kidney") state.value = 35;
      else if (ch === "age") state.value = 78;
      else if (ch === "sex") state.value = "female";
      else if (ch === "lvef") state.value = 32;
      setControls();
      layout();
    });
  });

  const raceToggle = document.getElementById("race-toggle");
  const raceChoices = document.getElementById("race-choices");
  RACE_ETH_OPTIONS.forEach(function (opt) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = opt.label;
    b.dataset.char = opt.char;
    b.dataset.value = opt.value;
    b.setAttribute("aria-pressed", "false");
    b.addEventListener("click", function () {
      state.char = opt.char;
      state.value = opt.value;
      setControls();
      layout();
    });
    raceChoices.appendChild(b);
  });
  raceToggle.addEventListener("click", function () {
    const expanded = raceToggle.getAttribute("aria-expanded") === "true";
    raceToggle.setAttribute("aria-expanded", expanded ? "false" : "true");
    raceChoices.hidden = expanded;
  });

  const slider = document.getElementById("value-slider");
  slider.addEventListener("input", function () {
    state.value = Number(slider.value);
    if (state.char === "kidney") {
      document.getElementById("slider-readout").textContent = state.value + " mL/min/1.73 m2";
    } else if (state.char === "age") {
      document.getElementById("slider-readout").textContent = state.value + " years";
    }
    layout();
  });

  document.getElementById("scope-all").addEventListener("click", function () {
    state.scope = "all";
    this.setAttribute("aria-pressed", "true");
    document.getElementById("scope-main").setAttribute("aria-pressed", "false");
    layout();
  });
  document.getElementById("scope-main").addEventListener("click", function () {
    state.scope = "main";
    this.setAttribute("aria-pressed", "true");
    document.getElementById("scope-all").setAttribute("aria-pressed", "false");
    layout();
  });

  document.getElementById("scope-main").textContent = "Main condition only (" + DATA.meta.main_hf_count + ")";
  document.getElementById("scope-all").textContent = "All " + DATA.trials.length;
  document.getElementById("gap-line").textContent = DATA.meta.gap_line;
  document.getElementById("footer-source").textContent = DATA.meta.footer_source;
  document.getElementById("footer-audit").textContent = DATA.meta.footer_audit;

  window.addEventListener("resize", layout);
  setControls();
  layout();
})();
</script>
</body>
</html>
"""


def _cp_pair(count: Any, total: Any) -> tuple[float | None, float | None]:
    if count is None or total is None or int(total) <= 0:
        return None, None
    lo, hi = clopper_pearson_ci(int(round(float(count))), int(round(float(total))))
    return round(lo, 6), round(hi, 6)


def _parse_struct_age_js(raw: str | None) -> float | None:
    if not isinstance(raw, str):
        return None
    parts = raw.strip().split()
    if len(parts) != 2:
        return None
    try:
        val = float(parts[0])
    except ValueError:
        return None
    unit = parts[1].lower()
    factor = {
        "year": 1.0,
        "years": 1.0,
        "month": 1.0 / 12.0,
        "months": 1.0 / 12.0,
        "week": 1.0 / 52.0,
        "weeks": 1.0 / 52.0,
        "day": 1.0 / 365.0,
        "days": 1.0 / 365.0,
    }.get(unit)
    return val * factor if factor is not None else None


def build_picture() -> Path:
    """Compile export/v1/ into a single self-contained offline HTML picture."""
    trials = json.loads((EXPORT_DIR / "trials.json").read_text(encoding="utf-8"))
    rules = json.loads((EXPORT_DIR / "rules.json").read_text(encoding="utf-8"))
    took_part = json.loads((EXPORT_DIR / "took_part.json").read_text(encoding="utf-8"))
    turned_away = json.loads((EXPORT_DIR / "turned_away.json").read_text(encoding="utf-8"))
    rule_reach = json.loads((EXPORT_DIR / "rule_reach.json").read_text(encoding="utf-8"))
    run_meta = json.loads((EXPORT_DIR / "run.json").read_text(encoding="utf-8"))

    rules_by_id: dict[str, list[dict[str, Any]]] = {}
    for r in rules:
        m = r.get("measure")
        if m not in ("egfr", "creatinine_clearance", "lvef", "age", "potassium", "sbp", "dbp"):
            continue
        rules_by_id.setdefault(r["nct_id"], []).append({
            "m": m,
            "s": r.get("side"),
            "op": r.get("comparison"),
            "lo": r.get("limit"),
            "hi": r.get("limit_high"),
            "u": r.get("unit"),
            "uq": r.get("unit_in_quote"),
            "ci": r.get("start_char"),
            "c": bool(r.get("is_conditional_or_alternative")),
            "ap": bool(r.get("is_alternative_pathway")),
            "cn": r.get("condition_note"),
            "q": r.get("quote"),
        })

    tp_by_id = {row["nct_id"]: row for row in took_part}
    posted_trials = [t for t in trials if t.get("in_posted_results_cohort")]
    posted_trials.sort(key=lambda x: x["nct_id"])

    compact_trials: list[dict[str, Any]] = []
    for t in posted_trials:
        nct = t["nct_id"]
        tp = tp_by_id[nct]
        sx = tp.get("sex") or {}
        sx_tot = sx.get("known_total")
        sx_out: dict[str, Any] = {"rep": bool(sx.get("reported")), "st": sx.get("sex_report_status"), "tot": sx_tot}
        for k in ("female", "male"):
            item = sx.get(k) or {}
            c_val = item.get("count")
            cp_lo, cp_hi = _cp_pair(c_val, sx_tot)
            sx_out[k] = {"c": c_val, "st": item.get("state"), "cp_lo": cp_lo, "cp_hi": cp_hi}

        rc = tp.get("race") or {}
        rc_tot = rc.get("table_total")
        rc_groups: dict[str, Any] = {}
        for k, item in (rc.get("groups") or {}).items():
            c_val = item.get("count")
            cp_lo, cp_hi = _cp_pair(c_val, rc_tot)
            rc_groups[k] = {"c": c_val, "st": item.get("state"), "cp_lo": cp_lo, "cp_hi": cp_hi}

        et = tp.get("ethnicity") or {}
        et_tot = et.get("table_total")
        et_groups: dict[str, Any] = {}
        for k, item in (et.get("groups") or {}).items():
            c_val = item.get("count")
            cp_lo, cp_hi = _cp_pair(c_val, et_tot)
            et_groups[k] = {"c": c_val, "st": item.get("state"), "cp_lo": cp_lo, "cp_hi": cp_hi}

        ag = tp.get("age") or {}
        ag_tot = ag.get("table_total")
        brackets_out: list[dict[str, Any]] = []
        for b in ag.get("brackets") or []:
            c_val = b.get("count")
            cp_lo, cp_hi = _cp_pair(c_val, ag_tot)
            brackets_out.append({
                "lbl": b.get("label"),
                "lo": b.get("lo_years"),
                "hi": b.get("hi_years"),
                "w": b.get("width_years"),
                "c": c_val,
                "cp_lo": cp_lo,
                "cp_hi": cp_hi,
            })

        compact_trials.append({
            "nct": nct,
            "ac": t.get("acronym"),
            "nm": t.get("name"),
            "mh": t.get("heart_failure_is_main_condition"),
            "us": bool(t.get("us_only")),
            "en": t.get("people_enrolled"),
            "ss": t.get("structured_sex"),
            "mn": _parse_struct_age_js(t.get("structured_min_age")),
            "mn_raw": t.get("structured_min_age"),
            "mx": _parse_struct_age_js(t.get("structured_max_age")),
            "mx_raw": t.get("structured_max_age"),
            "qr": bool(t.get("has_qualitative_renal_exclusion")),
            "ru": rules_by_id.get(nct, []),
            "sx": sx_out,
            "rc": {"rep": bool(rc.get("reported")), "tot": rc_tot, "g": rc_groups},
            "et": {"rep": bool(et.get("reported")), "tot": et_tot, "g": et_groups},
            "ag": {"st": ag.get("age_report_status"), "cat": bool(ag.get("has_categorical_groups")), "tot": ag_tot, "br": brackets_out},
        })

    posted_ta = [r for r in turned_away if r.get("has_results")]
    n_desc = sum(1 for r in posted_ta if r.get("describes_turned_away_people") is True)
    gap_line = (
        f"Missing data across all views: {n_desc} of {len(posted_ta)} studies directly describe "
        "the age, sex, or race of people turned away before enrollment in ClinicalTrials.gov flow notes "
        "(1 study, NCT01375673, lets you deduce 15 screened women were not enrolled when combined with its baseline table). "
        "In a random check of 100 main heart failure studies, 0 of 25 readable free PubMed Central papers directly described "
        "who was turned away (1 had an unquantified remark without counts; 30 papers had no free PMC full text and 45 had no main results paper found)."
    )

    fetch_date = run_meta.get("raw_fetch_date", "2026-12-26")
    raw_ext = run_meta.get("source_site_extracted_at")
    if isinstance(raw_ext, list) and raw_ext:
        extracted = str(raw_ext[0])[:10]
    else:
        extracted = str(raw_ext or "")[:10] or "2026-12-20"
    footer_source = (
        f"Public registry data: ClinicalTrials.gov API v2 fetched {fetch_date} for the {len(posted_trials)} heart failure "
        f"studies with posted results at pinned cohort extraction {extracted}. "
        "US-only comparison benchmarks: CDC NHANES 2011 to 2023 self-reported heart failure (excludes nursing homes)."
    )
    ship60 = (run_meta.get("rule_error_rates") or {}).get("shipped_validation_60") or {}
    if ship60:
        def _e60(m: str) -> str:
            blk = ship60.get(m, {})
            all60 = blk.get("all_60_trials", {}).get("trial_error", {})
            tlim = blk.get("among_true_limit_studies", {}).get("trial_error", {})
            return f"{tlim.get('k', '?')}/{tlim.get('n', '?')} with a limit ({all60.get('k', '?')}/{all60.get('n', '?')} studies)"

        err_bits = (
            "60-study blind audit of shipped v1.3.0 (among studies with a limit; all 60 studies): "
            f"eGFR {_e60('egfr')}, CrCl {_e60('creatinine_clearance')}, potassium {_e60('potassium')}; "
            f"check the quote first: LVEF {_e60('lvef')}, age {_e60('age')}; "
            f"not reliable, don't use: SBP {_e60('sbp')}, DBP {_e60('dbp')}, "
            f"language {_e60('language')}, time windows not reliable, don't use (21/60 studies in prior check). "
        )
    else:
        err_bits = ""
    footer_audit = (
        "Entry rules were read by software and checked against a blind AI-read sample (not checked by a person trial by trial). "
        + err_bits
        + "Participant flow notes and PMC papers were read by AI, not checked by a person."
    )

    payload = {
        "meta": {
            "main_hf_count": sum(1 for t in posted_trials if t.get("heart_failure_is_main_condition") == "yes"),
            "gap_line": gap_line,
            "footer_source": footer_source,
            "footer_audit": footer_audit,
        },
        "benchmarks": rule_reach.get("hf_demographic_shares") or {},
        "trials": compact_trials,
    }
    json_str = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__PAYLOAD_JSON__", json_str)
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({len(html.encode('utf-8')):,} bytes, {len(compact_trials)} trials)")
    return OUT_HTML


if __name__ == "__main__":
    build_picture()
