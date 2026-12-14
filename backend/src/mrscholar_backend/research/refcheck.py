"""Reference checker: parse a reference list or BibTeX, verify each entry against Crossref,
then OpenAlex. Status is verified / mismatch / not_found (or unchecked when a service failed)."""

import re
from dataclasses import dataclass
from typing import Any

from ..professors.openalex import OpenAlexClient, OpenAlexError
from .bibtex import parse_bibtex
from .clients import ArxivClient, SourceError
from .external import arxiv_by_ids
from .ids import find_arxiv_id, find_doi, normalize_arxiv_id, normalize_doi
from .sources import crossref_items, normalize_crossref, search_works, works_by_doi

MAX_REFS = 50
MAX_REF_CHARS = 1000
VERIFIED_AT = 0.8
CLOSE_AT = 0.4
_NUMBERED = re.compile(r"^\s*(?:\[\d{1,4}\]|\d{1,4}[.)])\s+")
_YEAR = re.compile(r"\b(1[5-9]\d\d|20\d\d|21\d\d)\b")
_QUOTED = re.compile(r"[\"“]([^\"”]{8,400})[\"”]")
_AFTER_YEAR = re.compile(r"\(\s*(?:1[5-9]|20|21)\d\d[a-z]?\s*\)[.,]?\s*([^.]{8,400})")
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "and", "in", "on", "for", "to", "with", "by"}


@dataclass
class Ref:
    raw: str
    title: str | None = None
    doi: str | None = None
    year: int | None = None
    arxiv_id: str | None = None


@dataclass
class ArxivLookup:
    """Result of one batched arXiv id lookup. ``ok`` is False when arXiv could not be reached."""

    found: dict[str, dict[str, Any]]
    ok: bool = True


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


def title_similarity(a: str, b: str) -> float:
    """Jaccard over word sets: 1.0 identical, 0.0 nothing shared."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _containment(candidate_title: str, raw: str) -> float:
    tc, tr = _tokens(candidate_title), _tokens(raw)
    return len(tc & tr) / len(tc) if tc else 0.0


def _bib_arxiv(fields: dict[str, str]) -> str | None:
    """arXiv id of a BibTeX entry: ``eprint`` (archivePrefix arXiv or a bare id), ``arxiv`` or
    an arXiv mention in ``journal`` / ``url`` / ``note``."""
    prefix = fields.get("archiveprefix", fields.get("eprinttype", "")).strip().lower()
    for key in ("eprint", "arxiv"):
        raw = fields.get(key)
        if raw and (key == "arxiv" or prefix in ("", "arxiv")):
            found = normalize_arxiv_id(raw)
            if found:
                return found
    for key in ("journal", "url", "note", "howpublished"):
        found = find_arxiv_id(fields.get(key, ""))
        if found:
            return found
    return None


def parse_references(text: str) -> list[Ref]:
    entries, _ = parse_bibtex(text) if "@" in text else ([], [])
    if entries:
        refs = []
        for e in entries[:MAX_REFS]:
            year = _YEAR.search(e.fields.get("year", ""))
            f = e.fields
            raw = f"{f.get('author', '')} ({f.get('year', '')}) {f.get('title', '')}"
            refs.append(
                Ref(
                    raw=raw.strip()[:MAX_REF_CHARS],
                    title=e.fields.get("title") or None,
                    doi=normalize_doi(e.fields.get("doi")),
                    year=int(year.group(1)) if year else None,
                    arxiv_id=_bib_arxiv(f),
                )
            )
        return refs
    blocks: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            if current:
                blocks.append(" ".join(current))
                current = []
        elif _NUMBERED.match(stripped) and current:
            blocks.append(" ".join(current))
            current = [stripped]
        else:
            current.append(stripped)
    if current:
        blocks.append(" ".join(current))
    # one reference per line when the list has no numbering and no blank-line grouping
    if len(blocks) == 1 and "\n" in text.strip():
        blocks = [ln.strip() for ln in text.splitlines() if ln.strip()]
    refs = []
    for block in blocks[:MAX_REFS]:
        raw = _NUMBERED.sub("", block)[:MAX_REF_CHARS]
        years = _YEAR.findall(raw)
        quoted = _QUOTED.search(raw) or _AFTER_YEAR.search(raw)
        refs.append(
            Ref(
                raw=raw,
                title=quoted.group(1).strip() if quoted else None,
                doi=find_doi(raw),
                year=int(years[0]) if years else None,
                arxiv_id=find_arxiv_id(raw),
            )
        )
    return refs


def _check_year(ref: Ref, cand_year: int | None, reasons: list[str]) -> bool:
    if ref.year and cand_year and abs(ref.year - cand_year) > 1:
        reasons.append(f"year {ref.year} in the reference but {cand_year} in the record")
        return False
    return True


def _best(ref: Ref, cands: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, float]:
    best, score = None, 0.0
    for c in cands:
        sim = max(
            title_similarity(ref.title or "", c["title"]) if ref.title else 0.0,
            _containment(c["title"], ref.raw) if not ref.title else 0.0,
        )
        if sim > score:
            best, score = c, sim
    return best, score


def _crossref_cands(crossref: OpenAlexClient, ref: Ref) -> list[dict[str, Any]]:
    select = "DOI,title,issued,published"
    if ref.doi:
        params = {"filter": f"doi:{ref.doi}", "rows": "1", "select": select}
    else:
        query = (ref.title or ref.raw)[:300]
        params = {"query.bibliographic": query, "rows": "3", "select": select}
    return [normalize_crossref(i) for i in crossref_items(crossref, params)]


def _openalex_cands(openalex: OpenAlexClient, ref: Ref) -> list[dict[str, Any]]:
    if ref.doi:
        works = works_by_doi(openalex, [ref.doi])
    else:
        works, _ = search_works(openalex, q=(ref.title or ref.raw)[:300], limit=3)
    return [
        {"doi": w["doi"], "title": w["title"], "year": w["year"], "source": "openalex"}
        for w in works
    ]


def _arxiv_cands(lookup: ArxivLookup, ref: Ref) -> list[dict[str, Any]]:
    if not lookup.ok:
        raise OpenAlexError("arXiv could not be reached")
    work = lookup.found.get(ref.arxiv_id or "")
    if work is None:
        return []
    return [
        {
            "doi": work["doi"],
            "arxiv_id": work["arxiv_id"],
            "title": work["title"],
            "year": work["year"],
            "source": "arxiv",
        }
    ]


def verify_reference(
    ref: Ref,
    crossref: OpenAlexClient,
    openalex: OpenAlexClient,
    index: int,
    arxiv: ArxivLookup | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "index": index,
        "raw": ref.raw,
        "title": ref.title,
        "doi": ref.doi,
        "arxiv_id": ref.arxiv_id,
        "year": ref.year,
        "status": "not_found",
        "reasons": [],
        "match": None,
    }
    reasons: list[str] = result["reasons"]
    errors = 0
    best: dict[str, Any] | None = None
    best_sim = 0.0
    checks: list[tuple[str, Any, Any]] = []
    if ref.arxiv_id and arxiv is not None:
        checks.append(("arXiv", _arxiv_cands, arxiv))
    checks += [
        ("Crossref", _crossref_cands, crossref),
        ("OpenAlex", _openalex_cands, openalex),
    ]
    for source, fetch, client in checks:
        try:
            cands = fetch(client, ref)
        except (OpenAlexError, ValueError):
            errors += 1
            reasons.append(f"{source} could not be reached")
            continue
        if source == "arXiv":
            if not cands:
                reasons.append("arXiv id not found")
                continue
            cand = cands[0]
            sim = title_similarity(ref.title, cand["title"]) if ref.title else 1.0
            if not ref.title:
                sim = max(sim, _containment(cand["title"], ref.raw))
        elif ref.doi:
            same = [c for c in cands if c["doi"] == ref.doi]
            if not same:
                reasons.append(f"DOI not found in {source}")
                continue
            cand = same[0]
            sim = title_similarity(ref.title, cand["title"]) if ref.title else 1.0
            if not ref.title:
                sim = max(sim, _containment(cand["title"], ref.raw))
        else:
            cand, sim = _best(ref, cands)
            if cand is None:
                reasons.append(f"no title match in {source}")
                continue
        if sim > best_sim or best is None:
            best, best_sim = cand, sim
        if sim >= VERIFIED_AT:
            break
    if best is None:
        result["status"] = "unchecked" if errors == len(checks) else "not_found"
        if result["status"] == "not_found":
            reasons.append("no matching record in Crossref or OpenAlex")
        return result
    result["match"] = {k: best[k] for k in ("title", "doi", "year", "source")}
    result["reasons"] = [r for r in reasons if "not found" not in r and "no title" not in r]
    year_ok = _check_year(ref, best["year"], result["reasons"])
    if best_sim >= VERIFIED_AT and year_ok:
        result["status"] = "verified"
        result["reasons"].append(f"matched on {best['source']} (title similarity {best_sim:.2f})")
    elif best_sim >= CLOSE_AT or ((ref.doi or ref.arxiv_id) and best_sim < CLOSE_AT):
        result["status"] = "mismatch"
        if (ref.doi or ref.arxiv_id) and best_sim < CLOSE_AT:
            what = "DOI" if best["source"] != "arxiv" or ref.doi else "arXiv id"
            result["reasons"].append(f"the {what} belongs to a paper with a different title")
        elif best_sim < VERIFIED_AT:
            result["reasons"].append(f"closest record has a different title ({best_sim:.2f})")
    else:
        result["status"] = "not_found"
        result["match"] = None
        result["reasons"].append("no record with a similar title")
    return result


def check_references(
    text: str,
    crossref: OpenAlexClient,
    openalex: OpenAlexClient,
    arxiv: ArxivClient | None = None,
) -> list[dict[str, Any]]:
    refs = parse_references(text)
    lookup: ArxivLookup | None = None
    ids = list(dict.fromkeys(r.arxiv_id for r in refs if r.arxiv_id))
    if arxiv is not None and ids:
        try:  # one batched call for all ids: arXiv allows one request per three seconds
            found = {w["arxiv_id"]: w for w in arxiv_by_ids(arxiv, ids) if w["arxiv_id"]}
            lookup = ArxivLookup(found)
        except SourceError:
            lookup = ArxivLookup({}, ok=False)
    return [
        verify_reference(ref, crossref, openalex, i, lookup) for i, ref in enumerate(refs, start=1)
    ]
