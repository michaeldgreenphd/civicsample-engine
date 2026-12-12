"""Which sponsor names are shown on civicsample.com, and which read as a person.

Some sponsors registered on ClinicalTrials.gov are individual people, including
some registered under the INDUSTRY class. The site shows such a sponsor by
category, not by name (the owner's rule for civicsample.com, 2026-12-11). This
module decides, for one shown sponsor name, which of four states it is in:

    reviewed_person        a person checked it and found an individual: shown
                           as the category "Individual sponsor"
    reviewed_organization  a person checked it and found an organization:
                           shown as registered
    unreviewed_candidate   the screen below flags it and nobody has checked it
                           yet: not shown ("Name not shown (may be a person)")
    not_screened           the screen does not flag it: shown as registered

The states are never collapsed. A reviewed decision always wins over the
screen, so a person can also record a name the screen missed.

What the screen assumes, and why
--------------------------------
The screen only nominates names for a person to check; it never decides that
a name belongs to a person. It errs toward hiding: a flagged name stays hidden
until someone checks it, so a new person sponsor in a later week is hidden
by default rather than shown by default. A name is flagged when no registered
form of it carries an organization word, a company suffix, a digit or one of
the characters & / @ ( ), and either

  * a registered form has a degree after a comma ("..., MD") or a title before
    a capitalized word ("Dr. ..."), or
  * the shown name is shaped like a personal name: two to four words, each a
    capitalized word, an initial or a name particle (de, van, ...).

A degree pattern also matches a US state abbreviation after a city
(", MD" for Maryland); that hides a name that could have been shown, which is
the accepted direction. Names written in other shapes (one word, all
initials, a person named with an organization word) are not flagged and are
shown as registered: that is the screen's known miss.

The organization test reads every registered form of a sponsor, not only the
shown name, because the industry build strips legal suffixes ("Acme Inc"
becomes "Acme") before it groups trials by company.

No personal name is stored
--------------------------
The reviewed list (individual_sponsor_reviews.csv) stores a person decision
as the SHA-256 of the normalized name only, with the name column empty, and
the loader refuses a person row that carries a name. Organization rows store
the name in clear. The names are public in the registry, so a hash can be
reversed by hashing the registry's names; it keeps a list of people out of
this public repository's text, not out of reach.
"""
from __future__ import annotations

import csv
import hashlib
import os
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

DEFAULT_REVIEWS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "individual_sponsor_reviews.csv")

# Bumped whenever the screen's rules change, so a published file records
# which screen decided its unreviewed candidates.
SCREEN_VERSION = "1.0.0"

REVIEWED_PERSON = "reviewed_person"
REVIEWED_ORGANIZATION = "reviewed_organization"
UNREVIEWED_CANDIDATE = "unreviewed_candidate"
NOT_SCREENED = "not_screened"
STATES = (REVIEWED_PERSON, REVIEWED_ORGANIZATION, UNREVIEWED_CANDIDATE, NOT_SCREENED)

# One trial's sponsor, and a list entry that pools several sponsors.
LABEL_PERSON = "Individual sponsor"
LABEL_PERSON_POOLED = "Individual sponsors"
LABEL_UNREVIEWED = "Name not shown (may be a person)"
LABEL_UNREVIEWED_POOLED = "Names not shown (may be people)"
CATEGORY_LABELS = frozenset({LABEL_PERSON, LABEL_PERSON_POOLED, LABEL_UNREVIEWED, LABEL_UNREVIEWED_POOLED})

DECISIONS = {"person": REVIEWED_PERSON, "organization": REVIEWED_ORGANIZATION}

# A degree after a comma, as in "Jane Example, MD".
DEGREE_RX = re.compile(
    r",\s*(?:M\.?D\.?|Ph\.?D\.?|D\.?O\.?|MBBS|Pharm\.?D\.?|D\.?D\.?S\.?|D\.?M\.?D\.?|R\.?N\.?|M\.?P\.?H\.?"
    r"|D\.?P\.?M\.?|Sc\.?D\.?|D\.?N\.?P\.?|D\.?V\.?M\.?|PA-C|FACS|MSc|DrPH|PsyD|DPT|MHS|MSCE|FRCS\w*)(?![^\W\d_])"
)
# A title before a capitalized word, as in "Dr. Example".
TITLE_RX = re.compile(r"\b(?:Dr|Doctor|Prof|Professor)\b\.?\s+[^\W\d_]")
# Words that mark an organization. Matched case-insensitively anywhere in a
# registered form; a stem such as "universit" or "laborator" covers its
# endings and translations that share it.
ORGANIZATION_RX = re.compile(
    r"universit|hospital|clinic|cent(?:er|re)|institut|college|\bschool\b|health|medical|medicine"
    r"|foundation|system|research|laborator|\blabs?\b|\bgroup\b|network|consortium|society|association"
    r"|associates|alliance|academy|department|\bdept\b|agency|administration|\boffice\b|program|project"
    r"|\btrust\b|\bservices?\b|\bcare\b|\bpartners\b|oncology|\bcancer\b|veterans|\bva\b|\barmy\b|\bnavy\b"
    r"|air force|military|national|federal|\bstate\b|\bcounty\b|\bcity\b|children|pediatric|\beye\b|dental"
    r"|rehabilitation|pharma|therapeutics|\bbio|\binc\b|incorporated|\bllc\b|\bltd\b|\bcorp|company|gmbh"
    r"|\bplc\b|sciences?\b|technolog|solutions|devices|diagnostics|nutrition|permanente|infirmary|ministry"
    r"|council|\bboard\b|commission|collaborative|initiative|\bunit\b|division|faculty|campus|industr"
    r"|analytics|worldwide|international|global|\bamericas?\b|\beurope\b|\basia\b|\bnordic\b|\biberica\b"
    r"|\bitalia\b|\bfrance\b|\bdeutschland\b|\bbrasil\b|\bjapan\b|\bkorea\b|\bchina\b|\bcanada\b",
    re.IGNORECASE,
)
# Legal-form suffixes that the word list above does not already hold.
COMPANY_SUFFIX_RX = re.compile(
    r"\b(?:ag|sa|s\.a|s\.p\.a|spa|srl|s\.r\.l|s\.l|bv|b\.v|nv|n\.v|ab|a/s|aps|oy|oyj|kk|k\.k|co|ltda|pty"
    r"|limited|holdings?|sas|sarl|se|ulc|lp|llp|pllc|ehf|bvba|gesmbh)\b\.?",
    re.IGNORECASE,
)
NON_NAME_CHARS_RX = re.compile(r"[0-9&/@()]")
PARTICLES = frozenset({"de", "da", "das", "do", "dos", "del", "della", "der", "den", "di", "du", "van", "von",
                       "la", "le", "bin", "ibn", "al", "el", "y", "e"})


def normalize(name: str) -> str:
    """The form a review is keyed by: NFC, case-folded, whitespace collapsed."""
    return " ".join(unicodedata.normalize("NFC", name or "").casefold().split())


def name_key(name: str) -> str:
    """SHA-256 hex digest of the normalized name."""
    return hashlib.sha256(normalize(name).encode("utf-8")).hexdigest()


def _is_capitalized_part(part: str) -> bool:
    """One hyphen- or apostrophe-separated part of a word: "Anne", "Mc" + "Leod"."""
    if not part or not all(ch.isalpha() for ch in part) or not part[0].isupper():
        return False
    rest = part[1:]
    if rest == "" or rest.islower():
        return True
    # McLeod, MacArthur: a capital after a Mc or Mac prefix.
    for prefix in ("Mc", "Mac"):
        tail = part[len(prefix):]
        if part.startswith(prefix) and len(tail) >= 2 and tail[0].isupper() and tail[1:].islower():
            return True
    return False


def _is_name_token(token: str) -> bool:
    if token.casefold() in PARTICLES:
        return True
    bare = token[:-1] if token.endswith(".") else token
    if len(bare) == 1:
        return bare.isalpha() and bare.isupper()  # an initial
    if token.endswith("."):
        return False
    return all(_is_capitalized_part(p) for p in re.split(r"[-'’]", token))


def is_name_shaped(name: str) -> bool:
    """Two to four words, each a capitalized word, an initial or a particle,
    with at least two capitalized words of two letters or more. An all-capitals
    name is tested in title case ("JANE EXAMPLE" as "Jane Example")."""
    text = " ".join((name or "").replace(",", " ").split())
    if text and text.upper() == text and any(ch.isalpha() for ch in text):
        text = text.title()
    tokens = text.split()
    if not 2 <= len(tokens) <= 4:
        return False
    if not all(_is_name_token(t) for t in tokens):
        return False
    words = [t for t in tokens if len(t.rstrip(".")) >= 2 and t.casefold() not in PARTICLES]
    return len(words) >= 2


def is_organization_form(name: str) -> bool:
    """True when the text carries an organization word, a company suffix, a
    digit or one of & / @ ( )."""
    text = name or ""
    return bool(ORGANIZATION_RX.search(text) or COMPANY_SUFFIX_RX.search(text) or NON_NAME_CHARS_RX.search(text))


def screen(shown_name: str, registered_names: Iterable[str] = ()) -> str | None:
    """Why the screen flags this sponsor ("degree", "title", "name_shape"), or
    None. `registered_names` are the registry's own forms behind the shown name;
    the shown name is always read too."""
    forms = [shown_name, *[n for n in registered_names if n]]
    if any(is_organization_form(f) for f in forms):
        return None
    if any(DEGREE_RX.search(f) for f in forms):
        return "degree"
    if any(TITLE_RX.search(f) for f in forms):
        return "title"
    if is_name_shaped(shown_name):
        return "name_shape"
    return None


@dataclass(frozen=True)
class Review:
    key: str
    state: str
    name: str
    note: str


def load_reviews(path: str = DEFAULT_REVIEWS_PATH) -> tuple[dict[str, Review], str]:
    """Read the reviewed list; return ({name_sha256: Review}, file sha256).

    Raises on a missing column, an unknown decision, an empty note, a
    duplicated key, a person row that carries a name, or an organization row
    whose name does not hash to its key. Conflicts raise; they are never
    resolved by order.
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    file_sha = hashlib.sha256(raw).hexdigest()
    reader = csv.DictReader(raw.decode("utf-8").splitlines())
    rows = list(reader)
    required = {"name_sha256", "decision", "name", "note"}
    missing = required - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)}")
    reviews: dict[str, Review] = {}
    for i, row in enumerate(rows, start=2):
        key = (row["name_sha256"] or "").strip().lower()
        decision = (row["decision"] or "").strip()
        name = row["name"] or ""
        note = (row["note"] or "").strip()
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError(f"{path}:{i}: name_sha256 is not a SHA-256 hex digest")
        if decision not in DECISIONS:
            raise ValueError(f"{path}:{i}: decision must be one of {sorted(DECISIONS)}, not {decision!r}")
        if not note:
            raise ValueError(f"{path}:{i}: every review needs a note saying why")
        if decision == "person" and name.strip():
            raise ValueError(f"{path}:{i}: a person row must leave the name column empty")
        if decision == "organization" and name_key(name) != key:
            raise ValueError(f"{path}:{i}: the organization name does not hash to name_sha256")
        if key in reviews:
            raise ValueError(f"{path}:{i}: name_sha256 is reviewed twice")
        reviews[key] = Review(key=key, state=DECISIONS[decision], name=name.strip(), note=note)
    return reviews, file_sha


def classify(shown_name: str, registered_names: Iterable[str], reviews: dict[str, Review]) -> str:
    """One of STATES for this shown name."""
    review = reviews.get(name_key(shown_name))
    if review is not None:
        return review.state
    if screen(shown_name, registered_names) is not None:
        return UNREVIEWED_CANDIDATE
    return NOT_SCREENED


def label(shown_name: str, state: str, pooled: bool = False) -> str:
    """What the site shows for a sponsor in `state`. `pooled` picks the plural
    category used for a list entry that pools several sponsors."""
    if state == REVIEWED_PERSON:
        return LABEL_PERSON_POOLED if pooled else LABEL_PERSON
    if state == UNREVIEWED_CANDIDATE:
        return LABEL_UNREVIEWED_POOLED if pooled else LABEL_UNREVIEWED
    if state in (REVIEWED_ORGANIZATION, NOT_SCREENED):
        return shown_name
    raise ValueError(f"unknown state {state!r}")
