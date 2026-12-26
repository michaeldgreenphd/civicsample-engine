"""Hygiene checks for like_you/ and tests/like_you/ (privacy, prose, forbidden terms, em-dashes)."""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCAN_ROOTS = (REPO_ROOT / "like_you", REPO_ROOT / "tests" / "like_you")
CHECK_EXTS = {".md", ".py", ".html"}

FORBIDDEN_WORDS_RE = re.compile(
    r"\b(?:unsafe|biased\s+trial|ineffective|proves|first\s+ever|hackathon|unpublished\s+paper)\b",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PERSONAL_NAME_RE = re.compile(r"\bmichael\s+(?:d\.?\s+)?green\b|\bmichaeldgreenphd\b", re.IGNORECASE)


def test_no_em_dashes_emails_names_or_forbidden_words() -> None:
    bad: list[str] = []
    this_file = Path(__file__).resolve()
    for root in SCAN_ROOTS:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix not in CHECK_EXTS:
                continue
            if path.resolve() == this_file:
                continue
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(REPO_ROOT)
            # In picture.html, embedded JSON holds verbatim CT.gov quotes; check non-JSON HTML/CSS/JS only.
            check_text = (
                re.sub(r"const DATA = \{.*?\};\n", "const DATA = {};\n", text, flags=re.DOTALL)
                if path.name == "picture.html"
                else text
            )
            if "\u2014" in check_text:
                bad.append(f"{rel}: contains literal em-dash")
            for m in EMAIL_RE.finditer(check_text):
                bad.append(f"{rel}: contains email {m.group(0)}")
            for m in PERSONAL_NAME_RE.finditer(check_text):
                bad.append(f"{rel}: contains personal name/handle {m.group(0)}")
            # Allow quoted rule-text mention of "first ever" only in tests if none; keep strict here.
            for m in FORBIDDEN_WORDS_RE.finditer(check_text):
                bad.append(f"{rel}: contains forbidden term {m.group(0)!r}")
    assert not bad, "Hygiene failures:\n" + "\n".join(bad)
