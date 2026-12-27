"""Node vs Python parity and offline self-containment checks for like_you/picture.html."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from like_you.classifier import load_nhanes_results, place_trial

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = REPO_ROOT / "like_you" / "export" / "v1"
PICTURE_HTML = REPO_ROOT / "like_you" / "picture.html"


def test_picture_is_offline_self_contained_with_reduced_motion() -> None:
    html = PICTURE_HTML.read_text(encoding="utf-8")
    assert "prefers-reduced-motion: reduce" in html
    assert "Not medical advice" in html
    assert "does not mean a treatment won't work for you" in html
    assert "read by AI, not checked by a person" in html
    # Zero external script/stylesheet/font/img src URLs.
    assert not re.search(r"<script[^>]+src=", html, re.IGNORECASE)
    assert not re.search(r"<link[^>]+href=[\"']https?://", html, re.IGNORECASE)
    assert not re.search(r"<img[^>]+src=[\"']https?://", html, re.IGNORECASE)
    assert "fonts.googleapis.com" not in html


def test_picture_js_classifier_matches_python_across_all_830_trials() -> None:
    html = PICTURE_HTML.read_text(encoding="utf-8")
    m = re.search(r"<script>\s*(const DATA = .*?)\s*</script>", html, re.DOTALL)
    assert m is not None, "Embedded script not found in picture.html"
    js_src = m.group(1)

    trials = [t for t in json.loads((EXPORT_DIR / "trials.json").read_text(encoding="utf-8")) if t["in_posted_results_cohort"]]
    rules = json.loads((EXPORT_DIR / "rules.json").read_text(encoding="utf-8"))
    took_part = json.loads((EXPORT_DIR / "took_part.json").read_text(encoding="utf-8"))
    nhanes = load_nhanes_results()

    rules_by_id: dict[str, list[dict]] = {}
    for r in rules:
        rules_by_id.setdefault(r["nct_id"], []).append(r)
    tp_by_id = {r["nct_id"]: r for r in took_part}

    queries = [
        ("kidney", 15),
        ("kidney", 20),
        ("kidney", 23),
        ("kidney", 25),
        ("kidney", 29),
        ("kidney", 30),
        ("kidney", 45),
        ("kidney", 60),
        ("kidney", 75),
        ("lvef", 10),
        ("lvef", 20),
        ("lvef", 25),
        ("lvef", 32),
        ("lvef", 38),
        ("lvef", 45),
        ("lvef", 55),
        ("potassium", 3.2),
        ("potassium", 4.6),
        ("potassium", 5.3),
        ("age", 18),
        ("age", 65),
        ("age", 78),
        ("sex", "female"),
        ("sex", "male"),
        ("race", "black_african_american"),
        ("ethnicity", "hispanic_latino"),
    ]

    # Run embedded JS classifyTrial in Node using minimal DOM stubs.
    node_script = (
        "const noop = () => {};\n"
        "const makeEl = () => ({ style: {}, dataset: {}, classList: { add: noop, remove: noop, toggle: noop }, "
        "setAttribute: noop, getAttribute: () => 'false', addEventListener: noop, appendChild: noop, textContent: '', clientWidth: 800, hidden: false });\n"
        "global.window = { addEventListener: noop };\n"
        "global.document = { getElementById: makeEl, createElement: makeEl, querySelector: makeEl, querySelectorAll: () => [] };\n"
        + js_src
        + "\nconst queries = "
        + json.dumps(queries)
        + ";\nconst out = {};\n"
        "for (const t of DATA.trials) {\n"
        "  out[t.nct] = queries.map(([c, v]) => window.__LIKE_YOU_CLASSIFY(t, c, v).state);\n"
        "}\nprocess.stdout.write(JSON.stringify(out));\n"
    )
    proc = subprocess.run(["node", "-"], input=node_script, capture_output=True, text=True, check=True)
    js_out = json.loads(proc.stdout)

    assert len(js_out) == len(trials) == 830
    mismatches = []
    for t in trials:
        nct = t["nct_id"]
        bundle = {
            "trial": t,
            "rules": rules_by_id.get(nct, []),
            "took_part": tp_by_id[nct],
            "has_qualitative_renal_exclusion": bool(t.get("has_qualitative_renal_exclusion")),
        }
        py_states = [place_trial(bundle, c, v, nhanes=nhanes)["state"] for c, v in queries]
        if py_states != js_out[nct]:
            mismatches.append((nct, py_states, js_out[nct]))
    assert not mismatches, f"JS/Python parity mismatches (first 5): {mismatches[:5]}"


def test_picture_detail_shows_unit_as_written_without_backslashes() -> None:
    html = PICTURE_HTML.read_text(encoding="utf-8")
    m = re.search(r"<script>\s*(const DATA = .*?)\s*</script>", html, re.DOTALL)
    assert m is not None
    js_src = m.group(1)
    assert "replace(/\\\\/g, \"\")" in js_src
    # Test NCT03334188 (mL/min without 1.73) and NCT02769351 (mL without 1.73) render without 1.73 or backslashes.
    node_script = (
        "const noop = () => {};\n"
        "const makeEl = () => ({ style: {}, dataset: {}, classList: { add: noop, remove: noop, toggle: noop }, "
        "setAttribute: noop, getAttribute: () => 'false', addEventListener: noop, appendChild: noop, textContent: '', clientWidth: 800, hidden: false });\n"
        "global.window = { addEventListener: noop };\n"
        "global.document = { getElementById: makeEl, createElement: makeEl, querySelector: makeEl, querySelectorAll: () => [] };\n"
        + js_src
        + "\nconst check = [['NCT03334188', 10], ['NCT02769351', 10], ['NCT02173548', 23]].map(([id, v]) => {\n"
        "  const t = DATA.trials.find(x => x.nct === id);\n"
        "  const r = window.__LIKE_YOU_CLASSIFY(t, 'kidney', v);\n"
        "  return { id, state: r.state, uq: r.rule && r.rule.uq, quote: r.quote };\n"
        "});\nprocess.stdout.write(JSON.stringify(check));\n"
    )
    proc = subprocess.run(["node", "-"], input=node_script, capture_output=True, text=True, check=True)
    res = {item["id"]: item for item in json.loads(proc.stdout)}
    assert res["NCT03334188"]["state"] == "RULE", res["NCT03334188"]
    assert res["NCT02769351"]["state"] == "CAN'T TELL", res["NCT02769351"]
    assert res["NCT02173548"]["state"] == "CAN'T TELL", res["NCT02173548"]
    for item in res.values():
        assert item["uq"] and "1.73" not in item["uq"], item
    # Also ensure picture gap line references Part 4 PMC paper check and footer cites shipped v1.3.0 audit.
    assert "25 readable free PubMed Central papers" in html
    assert "shipped v1.3.0" in html
    assert "time windows not reliable, don't use" in html
    assert "check the quote first" in html
    assert "not reliable, don't use" in html
    for expected in (
        "4/24 with a limit (5/60 studies)",
        "7/40 with a limit (8/60 studies)",
        "9/20 with a limit (9/60 studies)",
        "2/6 with a limit (2/60 studies)",
        "4/10 with a limit (4/60 studies)",
    ):
        assert expected in html, expected
