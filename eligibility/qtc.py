"""Read adjacent, explicitly qualified QTc measurements from the engine's original clauses.

This optional source view makes no change to a domain assessment. It retains the
comparison as written, without interpreting who is eligible or why the groups differ.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from eligibility.sections import SectionedText


@dataclass(frozen=True)
class QTcReading:
    """One written comparison. A missing repeated measure stays absent in the second quote."""

    measure: str | None
    comparison: str
    value_ms: float
    group_text: str
    start_char: int
    end_char: int
    verbatim_text: str


# Use only horizontal spacing. A clause can contain multiple lines of attached material.
_SPACE = r"[^\S\r\n]"
_NAME = re.compile(r"\bQTc[BF]?\b", re.IGNORECASE)
_WORD = re.compile(r"\b(?:women|men|females?|males?)\b", re.IGNORECASE)
# Preserve participant nouns used in the engine's structured-discordance reader.
_PERSON = r"(?:participants?|subjects?|patients?|adults?|volunteers?|individuals?)\b"
_TERM = rf"{_WORD.pattern}(?:{_SPACE}+{_PERSON})?"
_GROUP = rf"(?:(?:for|in){_SPACE}+{_TERM}|\({_SPACE}*{_TERM}{_SPACE}*\))"
_COMPARISON = re.compile(
    rf"(?:(?P<name>{_NAME.pattern}){_SPACE}*)?"
    rf"(?:(?P<before>{_GROUP}){_SPACE}*)?"
    rf"(?P<op>\\?[<>]=?|[≤≥])",
    re.IGNORECASE,
)
# Require the millisecond unit on both numbers. Keep the three-digit form of the engine's qtc_ms rule.
_READING = re.compile(
    rf"{_COMPARISON.pattern}{_SPACE}*(?P<value>[0-9]{{3}}(?:\.[0-9]+)?)"
    rf"{_SPACE}*(?:milliseconds?|msecs?|ms)\b"
    rf"(?:{_SPACE}*(?P<after>{_GROUP}))?",
    re.IGNORECASE,
)
_JOIN = re.compile(rf"{_SPACE}*(?:[,;]{_SPACE}*(?:(?:and|or)\b)?|/|(?:and|or)\b){_SPACE}*", re.IGNORECASE)


def _reading(match: re.Match[str]) -> QTcReading | None:
    """Require one explicit group in this quote, before or after its number."""
    before, after = match.group("before", "after")
    if bool(before) == bool(after):
        return None
    word = _WORD.search(before or after)
    if word is None:
        return None
    return QTcReading(
        measure=match["name"], comparison=match["op"], value_ms=float(match["value"]),
        group_text=word[0], start_char=match.start(), end_char=match.end(), verbatim_text=match[0],
    )


def extract_qtc_pairs(sectioned: SectionedText) -> tuple[tuple[QTcReading, QTcReading], ...]:
    """Quote exactly two comparisons with different written sex terms in the same clause.

    A repeated name must use the same correction. Do not pair fragments across a
    sentence, a line break or a third comparison. Offsets index the original text.
    """
    pairs: list[tuple[QTcReading, QTcReading]] = []
    raw = sectioned.raw_text
    for clause in sectioned.clauses:
        end = clause.end_char
        consumed = clause.start_char
        for name in _NAME.finditer(raw, clause.start_char, end):
            if name.start() < consumed:
                continue
            parts: list[re.Match[str]] = []
            pos = name.start()
            while match := _READING.match(raw, pos, end):
                parts.append(match)
                consumed = match.end()
                join = _JOIN.match(raw, consumed, end)
                if join is None:
                    break
                pos = join.end()
            if len(parts) != 2:
                continue
            # A joined comparison still extends the list when its number or
            # unit fails the stricter reading grammar. Do not quote a prefix.
            if join is not None and _COMPARISON.match(raw, join.end(), end):
                continue
            first, second = map(_reading, parts)
            if not first or not second:
                continue
            if second.measure and second.measure.lower() != name[0].lower():
                continue
            # Compare synonymous words only to reject a repeat. Return the original words in source order.
            synonyms = {"men", "male", "males"}
            if (first.group_text.lower() in synonyms) != (second.group_text.lower() in synonyms):
                pairs.append((first, second))
    return tuple(pairs)
