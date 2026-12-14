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


# ---------------------------------------------------------------- arXiv and other source ids

_ARXIV_NEW = r"\d{4}\.\d{4,5}"
_ARXIV_OLD = r"[a-z]+(?:-[a-z]+)*(?:\.[A-Za-z]{2})?/\d{7}"
_ARXIV = re.compile(rf"(?:{_ARXIV_NEW}|{_ARXIV_OLD})(?:v\d{{1,3}})?")
_ARXIV_FIND = re.compile(
    rf"(?:arxiv\s*[:/]\s*|arxiv\.org/(?:abs|pdf)/)({_ARXIV_NEW}|{_ARXIV_OLD})(?:v\d{{1,3}})?",
    re.IGNORECASE,
)
_ARXIV_PREFIXES = (
    "https://arxiv.org/abs/",
    "http://arxiv.org/abs/",
    "https://arxiv.org/pdf/",
    "http://arxiv.org/pdf/",
    "arxiv:",
)
_ARXIV_DOI = re.compile(r"10\.48550/arxiv\.(.+)", re.IGNORECASE)
_S2_ID = re.compile(r"[0-9a-f]{40}")
_CORE_ID = re.compile(r"\d{1,15}")


def normalize_arxiv_id(value: str | None) -> str | None:
    """``arXiv:2401.00001v2`` / abs or pdf URL -> ``2401.00001`` (version dropped), else None.

    Only the strict arXiv id grammar passes, so the id is safe inside a query or a URL path.
    """
    if not isinstance(value, str) or len(value) > 120 or "\x00" in value:
        return None
    v = value.strip()
    low = v.lower()
    for prefix in _ARXIV_PREFIXES:
        if low.startswith(prefix):
            v = v[len(prefix) :]
            break
    if v.lower().endswith(".pdf"):
        v = v[:-4]
    if not _ARXIV.fullmatch(v):
        return None
    return re.sub(r"v\d{1,3}$", "", v)


def find_arxiv_id(text: str) -> str | None:
    """First ``arXiv:<id>`` or arxiv.org/abs/<id> mention inside free text."""
    m = _ARXIV_FIND.search(text)
    return normalize_arxiv_id(m.group(1)) if m else None


def arxiv_from_doi(doi: str | None) -> str | None:
    """arXiv's own DOIs look like ``10.48550/arxiv.2401.00001``."""
    clean = normalize_doi(doi)
    m = _ARXIV_DOI.fullmatch(clean) if clean else None
    return normalize_arxiv_id(m.group(1)) if m else None


def normalize_s2_id(value: str | None) -> str | None:
    return value if isinstance(value, str) and _S2_ID.fullmatch(value) else None


def normalize_core_id(value: object) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    return value if isinstance(value, str) and _CORE_ID.fullmatch(value) else None


def normalize_title(title: str) -> str:
    """Lowercase letters and digits only: the key used to merge the same paper across sources."""
    return "".join(re.findall(r"[^\W_]+", title.lower()))
