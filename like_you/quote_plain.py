"""Build plain display quotes by peeling leading list markers and backslashes only."""
from __future__ import annotations

import re

_CIRCLED_DIGIT = "\u2460-\u2473"
_BULLET_CHARS = "\u2022\u25cf\u25aa\u25e6\u00b7"

# Each branch matches one leading list marker at the start of a quote (possibly chained,
# e.g. "* 1\\) " or "iii. - "). Single-letter prefixes require "." or ")" so words like
# "A Heart Failure..." or "a hospitalization..." stay intact.
_SINGLE_MARKER_RE = re.compile(
    r"^(?:"
    r"\\?\*\s*"
    r"|\((?:\\?\*){1,2}\)\s*"
    r"|\\?[-–]\s+"
    rf"|[{_BULLET_CHARS}]\s*"
    rf"|[{_CIRCLED_DIGIT}]\s*"
    r"|\d{1,2}\\\.\s+"
    r"|\d{1,2}\.\s+"
    r"|\d{1,2}\\\)\s+"
    r"|\d{1,2}\)\s+"
    r"|\(\d{1,2}\)\s+"
    r"|(?:iii|iv|ii|vi|vii|viii|ix|i|v|x)\\?[.)]\s+"
    r"|[A-Za-z]\\?[.)]\s+"
    r")"
)

# Bare item number right before a clinical criterion header (for example "1 eGFR < 30..."),
# excluding numbers attached to units/quantities ("18 years...", "6 months...", "12-lead...").
_BARE_ITEM_NUM_RE = re.compile(
    r"^\d{1,2}\s+(?=(?:eGFR|CrCl|LVEF|SBP|DBP|NYHA|Age|Serum|Potassium|Creatinine|History|Patients?|Subjects?|Participants?)\b)"
)


def split_leading_list_marker(quote: str) -> tuple[str, str]:
    """Split a quote into `(leading_marker_prefix, body)` without modifying other characters."""
    pos = 0
    while True:
        m = _SINGLE_MARKER_RE.match(quote[pos:])
        if m:
            pos += m.end()
            continue
        if pos == 0:
            bm = _BARE_ITEM_NUM_RE.match(quote)
            if bm:
                pos += bm.end()
                continue
        break
    return quote[:pos], quote[pos:]


def make_quote_plain(quote: str) -> str:
    """Return `quote` with only leading list marker(s) and backslash escapes removed."""
    _, body = split_leading_list_marker(quote)
    return body.replace("\\", "")
