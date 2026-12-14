"""Citation output (BibTeX, RIS, APA / IEEE / Harvard / Vancouver as plain text) and import."""

import re
import unicodedata
from typing import Any

from sqlmodel import Session, col, func, select

from ..models import Paper
from .bibtex import Entry, parse_bibtex
from .ids import normalize_doi
from .library import author_entries, upsert_paper

STYLES = ("apa", "ieee", "harvard", "vancouver")
_TEXT_ESCAPE = re.compile(r"([&%_#$])")
_PARTICLES = {"van", "von", "de", "der", "den", "da", "di", "la", "le", "del", "bin", "al"}


def split_name(name: str) -> tuple[str, list[str]]:
    """``'Ada M. Lovelace'`` or ``'Lovelace, Ada M.'`` -> (family, [given names])."""
    name = " ".join(name.split())
    if "," in name:
        family, _, given = name.partition(",")
        return family.strip(), given.replace(".", ". ").split()
    parts = name.split()
    if len(parts) == 1:
        return parts[0], []
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in _PARTICLES:
        i -= 1
    return " ".join(parts[i:]), parts[:i]


def _initials(given: list[str], dots: bool, space: bool = True) -> str:
    out = []
    for g in given:
        for piece in g.replace(".", " ").split("-"):
            if piece.strip():
                out.append(piece.strip()[0].upper() + ("." if dots else ""))
    return (" " if space else "").join(out)


def _line(value: Any) -> str:
    return " ".join(str(value or "").replace("\x00", "").split())


def _names(paper: Paper) -> list[str]:
    return [a["name"] for a in author_entries(paper)]


def format_reference(paper: Paper, style: str) -> str:
    names = [split_name(n) for n in _names(paper)]
    title = _line(paper.title).rstrip(".")
    venue = _line(paper.venue)
    year = str(paper.year) if paper.year else "n.d."
    doi = f"https://doi.org/{paper.doi}" if paper.doi else ""
    if style == "apa":
        auth = [f"{f}, {_initials(g, True)}".rstrip(", ") for f, g in names]
        if len(auth) > 1:
            who = ", ".join(auth[:-1]) + ", & " + auth[-1]
        else:
            who = "".join(auth)
        parts = [f"{who} ({year})." if who else f"({year})."]
        parts.append(f"{title}.")
        if venue:
            parts.append(f"{venue}.")
        if doi:
            parts.append(doi)
        return " ".join(parts)
    if style == "ieee":
        auth = [f"{_initials(g, True)} {f}".strip() for f, g in names]
        if len(auth) > 6:
            who = auth[0] + " et al."
        elif len(auth) > 2:
            who = ", ".join(auth[:-1]) + ", and " + auth[-1]
        else:
            who = " and ".join(auth)
        text = (f"{who}, " if who else "") + f'"{title},"'
        if venue:
            text += f" {venue},"
        text += f" {year}."
        if paper.doi:
            text = text[:-1] + f", doi: {paper.doi}."
        return text
    if style == "harvard":
        auth = [f"{f}, {_initials(g, True)}".rstrip(", ") for f, g in names]
        if len(auth) > 3:
            who = auth[0] + " et al."
        elif len(auth) > 1:
            who = ", ".join(auth[:-1]) + " and " + auth[-1]
        else:
            who = "".join(auth)
        text = (f"{who} " if who else "") + f"({year}) '{title}'"
        text += f", {venue}." if venue else "."
        if doi:
            text += f" Available at: {doi}."
        return text
    if style == "vancouver":
        auth = [f"{f} {_initials(g, False, space=False)}".strip() for f, g in names]
        who = ", ".join(auth[:6]) + (", et al" if len(auth) > 6 else "")
        text = (f"{who}. " if who else "") + f"{title}."
        if venue:
            text += f" {venue}."
        text += f" {year}."
        if paper.doi:
            text += f" doi:{paper.doi}"
        return text
    raise ValueError("unknown style")


# ---------------------------------------------------------------- BibTeX / RIS export


def _ascii(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def _bib_value(value: Any) -> str:
    return _TEXT_ESCAPE.sub(
        r"\\\1", _line(value).replace("{", "").replace("}", "").replace("\\", "")
    )


def _bib_key(paper: Paper, used: set[str]) -> str:
    names = _names(paper)
    family = split_name(names[0])[0] if names else "anon"
    word = next((w for w in re.findall(r"[A-Za-z]{4,}", _ascii(paper.title))), "paper")
    base = re.sub(r"[^A-Za-z0-9]", "", _ascii(family)) or "anon"
    base = f"{base}{paper.year or ''}{word.lower()}"
    key, n = base, 1
    while key in used:
        n += 1
        key = f"{base}{n}"
    used.add(key)
    return key


def to_bibtex(papers: list[Paper]) -> str:
    used: set[str] = set()
    out = []
    for p in papers:
        kind = "article" if p.venue else "misc"
        lines = [f"@{kind}{{{_bib_key(p, used)},"]
        names = _names(p)
        if names:
            lines.append(f"  author = {{{' and '.join(_bib_value(n) for n in names)}}},")
        lines.append(f"  title = {{{_bib_value(p.title)}}},")
        if p.venue:
            lines.append(f"  journal = {{{_bib_value(p.venue)}}},")
        if p.year:
            lines.append(f"  year = {{{p.year}}},")
        if p.doi:
            lines.append(f"  doi = {{{_bib_value(p.doi)}}},")
        if p.abstract:
            lines.append(f"  abstract = {{{_bib_value(p.abstract)}}},")
        if p.topics:
            lines.append(f"  keywords = {{{_bib_value(', '.join(p.topics))}}},")
        lines.append("}")
        out.append("\n".join(lines))
    return "\n\n".join(out) + ("\n" if out else "")


def to_ris(papers: list[Paper]) -> str:
    out = []
    for p in papers:
        rec = ["TY  - JOUR" if p.venue else "TY  - GEN"]
        for n in _names(p):
            family, given = split_name(n)
            rec.append(f"AU  - {_line(family)}, {_line(' '.join(given))}".rstrip(", "))
        rec.append(f"TI  - {_line(p.title)}")
        if p.venue:
            rec.append(f"JO  - {_line(p.venue)}")
        if p.year:
            rec.append(f"PY  - {p.year}")
        if p.doi:
            rec.append(f"DO  - {_line(p.doi)}")
        if p.oa_url:
            rec.append(f"UR  - {_line(p.oa_url)}")
        if p.abstract:
            rec.append(f"AB  - {_line(p.abstract)}")
        rec.extend(f"KW  - {_line(t)}" for t in p.topics)
        rec.append("ER  - ")
        out.append("\r\n".join(rec))
    return "\r\n".join(out) + ("\r\n" if out else "")


# ---------------------------------------------------------------- BibTeX import


def _authors_from_bibtex(raw: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for part in re.split(r"\s+and\s+", raw, flags=re.IGNORECASE)[:100]:
        part = part.strip()
        if not part or part.lower() == "others":
            continue
        family, given = split_name(part)
        name = (" ".join(given) + " " + family).strip() if "," in part else part
        out.append({"name": name[:200], "openalex_id": None})
    return out


def entry_to_work(e: Entry) -> dict[str, Any] | None:
    f = e.fields
    title = f.get("title", "").strip()
    if not title:
        return None
    year = None
    m = re.search(r"\b(1[5-9]\d\d|2[01]\d\d)\b", f.get("year", ""))
    if m:
        year = int(m.group(1))
    keywords = [k.strip()[:200] for k in re.split(r"[;,]", f.get("keywords", "")) if k.strip()]
    return {
        "title": title[:500],
        "doi": normalize_doi(f.get("doi")),
        "year": year,
        "venue": (f.get("journal") or f.get("booktitle") or f.get("publisher") or "")[:300] or None,
        "authors": _authors_from_bibtex(f.get("author", "")),
        "abstract": f.get("abstract", "")[:20_000] or None,
        "topics": keywords[:20],
        "work_type": e.kind[:64],
        "openalex_id": None,
    }


def import_bibtex(session: Session, text: str) -> tuple[list[Paper], int, list[str]]:
    """Parse and save entries. Returns (papers, skipped, warnings). Caller commits."""
    entries, warnings = parse_bibtex(text)
    papers: list[Paper] = []
    skipped = 0
    for e in entries:
        work = entry_to_work(e)
        if work is None:
            skipped += 1
            continue
        same = None
        if work["doi"] is None:
            year_ok = col(Paper.year) == work["year"] if work["year"] else col(Paper.year).is_(None)
            same = session.exec(
                select(Paper).where(func.lower(Paper.title) == work["title"].lower(), year_ok)
            ).first()
        papers.append(upsert_paper(session, work, existing=same))
    return papers, skipped, warnings
