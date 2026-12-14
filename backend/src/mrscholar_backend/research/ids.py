"""Identifier validation. Anything that reaches an outbound URL or filter passes here first."""

import re

_DOI = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]{1,150}")
_DOI_FIND = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]{1,150}")
_PREFIXES = ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:")
_OPENALEX = re.compile(r"W\d{1,15}")
_AUTHOR = re.compile(r"A\d{1,15}")


def normalize_doi(value: str | None) -> str | None:
    """Return the bare lowercase DOI, or None when ``value`` is not a plain DOI.

    The character set excludes ``,`` ``|`` ``&`` ``%`` ``#``, whitespace and quotes, so a DOI can
    never change a query string or an OpenAlex / Crossref filter.
    """
    if not isinstance(value, str) or len(value) > 250 or "\x00" in value:
        return None
    v = value.strip()
    low = v.lower()
    for prefix in _PREFIXES:
        if low.startswith(prefix):
            v = v[len(prefix) :].strip()
            break
    v = v.rstrip(".")
    return v.lower() if _DOI.fullmatch(v) else None


def find_doi(text: str) -> str | None:
    """First DOI found inside free text (a reference line)."""
    m = _DOI_FIND.search(text)
    return normalize_doi(m.group(0)) if m else None


def normalize_work_id(value: str | None) -> str | None:
    """``W123`` or ``https://openalex.org/W123`` -> ``W123``."""
    if not isinstance(value, str) or len(value) > 100:
        return None
    tail = value.strip().rstrip("/").rsplit("/", 1)[-1]
    return tail if _OPENALEX.fullmatch(tail) else None


def normalize_author_id(value: str | None) -> str | None:
    if not isinstance(value, str) or len(value) > 100:
        return None
    tail = value.strip().rstrip("/").rsplit("/", 1)[-1]
    return tail if _AUTHOR.fullmatch(tail) else None


def full_work_id(short: str) -> str:
    return "https://openalex.org/" + short
