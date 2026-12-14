"""Link opportunities to universities: by the source's university, a web domain, or a name.

Input is untrusted (collected URLs and titles), so matching is strict and never guesses:

- A domain matches only on whole labels: ``cs.ox.ac.uk`` belongs to ``ox.ac.uk``, but
  ``evilox.ac.uk`` and ``ox.ac.uk.evil.com`` do not. Registry-like or shared hosts
  (``ac.uk``, ``github.io``, ...) never count as a university domain.
- A name matches only as a whole phrase of at least two words and ten characters (accents and
  case ignored). When two different universities match, nothing is linked.
- A domain or name that two universities share is ambiguous and links nothing.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlmodel import Session, col, select

from .models import Opportunity, OpportunitySource, Source, University

MAX_TEXT = 1_000
MIN_PHRASE_WORDS = 2
MIN_PHRASE_CHARS = 10
BACKFILL_CHUNK = 500

# Hosts that are never one university's own domain.
SHARED_HOSTS = frozenset(
    {
        "github.io", "gitlab.io", "wordpress.com", "blogspot.com", "wixsite.com", "netlify.app",
        "herokuapp.com", "vercel.app", "pages.dev", "google.com", "facebook.com", "linkedin.com",
        "youtube.com", "twitter.com", "x.com", "medium.com", "weebly.com", "squarespace.com",
        "europa.eu", "gov.uk", "wikipedia.org",
    }
)  # fmt: skip
# Second-level registry labels: a two-label host such as ac.uk or edu.au is a suffix, not a site.
_REGISTRY_LABELS = frozenset(
    {"ac", "co", "com", "edu", "gov", "org", "net", "or", "ne", "go", "sch", "mil", "ltd"}
)
_HOST = re.compile(
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+"
)
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def host_of(url: str | None) -> str | None:
    """Lower-case host of an http(s) URL or bare ``example.edu`` text; None if not a clean host."""
    if not url or len(url) > 2048 or "\x00" in url:
        return None
    raw = url.strip()
    if "://" not in raw:
        raw = "//" + raw
    try:
        parts = urlsplit(raw)
        if parts.scheme and parts.scheme.lower() not in ("http", "https"):
            return None
        host = parts.hostname  # drops userinfo (a@evil.com -> evil.com) and the port
    except ValueError:
        return None
    if not host:
        return None
    host = host.lower().rstrip(".").removeprefix("www.")
    if not _HOST.fullmatch(host) or host.replace(".", "").isdigit():
        return None
    return host


def _usable_university_host(host: str | None) -> bool:
    if host is None or host in SHARED_HOSTS:
        return False
    labels = host.split(".")
    if len(labels) < 2 or (len(labels) == 2 and labels[0] in _REGISTRY_LABELS):
        return False
    return not any(host.endswith("." + h) for h in SHARED_HOSTS)


def normalize_name(text: str | None) -> str:
    if not text:
        return ""
    folded = unicodedata.normalize("NFKD", text[:MAX_TEXT])
    folded = "".join(c for c in folded if not unicodedata.combining(c)).lower()
    out = _NON_ALNUM.sub(" ", folded).strip()
    return out.removeprefix("the ")


def _usable_phrase(phrase: str) -> bool:
    return len(phrase.split()) >= MIN_PHRASE_WORDS and len(phrase) >= MIN_PHRASE_CHARS


@dataclass
class UniversityIndex:
    """Lookup tables built once from the universities table. ``None`` marks an ambiguous key."""

    hosts: dict[str, int | None] = field(default_factory=dict)
    phrases: dict[str, int | None] = field(default_factory=dict)
    _by_first_word: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def load(cls, session: Session) -> "UniversityIndex":
        rows = session.exec(
            select(University.id, University.name, University.aliases, University.website)
        ).all()
        index = cls()
        for uid, name, aliases, website in rows:
            if uid is None:
                continue
            host = host_of(website)
            if _usable_university_host(host):
                index._add(index.hosts, host, uid)
            for label in [name, *(aliases or [])]:
                phrase = normalize_name(label if isinstance(label, str) else None)
                if _usable_phrase(phrase):
                    index._add(index.phrases, phrase, uid)
        for phrase in index.phrases:
            index._by_first_word.setdefault(phrase.split(" ", 1)[0], []).append(phrase)
        return index

    @staticmethod
    def _add(table: dict[str, int | None], key: str | None, uid: int) -> None:
        if key is None:
            return
        if key in table and table[key] != uid:
            table[key] = None
        else:
            table.setdefault(key, uid)

    def match_url(self, url: str | None) -> int | None:
        host = host_of(url)
        if host is None:
            return None
        labels = host.split(".")
        for i in range(len(labels) - 1):  # longest suffix first, at least two labels
            suffix = ".".join(labels[i:])
            if suffix in self.hosts:
                return self.hosts[suffix]
        return None

    def match_name(self, text: str | None) -> int | None:
        norm = normalize_name(text)
        if not norm:
            return None
        words = norm.split()
        padded = f" {norm} "
        found: set[int | None] = set()
        for word in set(words):
            for phrase in self._by_first_word.get(word, ()):
                if f" {phrase} " in padded:
                    found.add(self.phrases[phrase])
        if len(found) != 1:
            return None  # nothing, or two universities mentioned: do not guess
        return next(iter(found))

    def find(
        self, *, urls: Iterable[str | None] = (), names: Iterable[str | None] = ()
    ) -> int | None:
        for url in urls:
            uid = self.match_url(url)
            if uid is not None:
                return uid
        for name in names:
            uid = self.match_name(name)
            if uid is not None:
                return uid
        return None


def backfill_university_links(session: Session) -> int:
    """Set ``university_id`` on opportunities that have none. Idempotent: rows that already
    have a university are never touched, and rows nothing matches stay empty.

    Order per row: the university of its source (when its sources agree), then domain, then
    name. The caller commits. Returns the number of rows linked.
    """
    has_rows = session.exec(
        select(Opportunity.id).where(col(Opportunity.university_id).is_(None)).limit(1)
    ).first()
    if has_rows is None or session.exec(select(University.id).limit(1)).first() is None:
        return 0
    index = UniversityIndex.load(session)
    linked = 0
    last_id = 0
    while True:
        chunk = session.exec(
            select(Opportunity)
            .where(col(Opportunity.university_id).is_(None), col(Opportunity.id) > last_id)
            .order_by(col(Opportunity.id))
            .limit(BACKFILL_CHUNK)
        ).all()
        if not chunk:
            break
        last_id = max(o.id for o in chunk if o.id is not None)
        ids = [o.id for o in chunk if o.id is not None]
        by_opp: dict[int, list[tuple[Source, str | None]]] = {i: [] for i in ids}
        for link, src in session.exec(
            select(OpportunitySource, Source)
            .join(Source, col(Source.id) == col(OpportunitySource.source_id))
            .where(col(OpportunitySource.opportunity_id).in_(ids))
        ):
            by_opp[link.opportunity_id].append((src, link.found_url))
        for opp in chunk:
            if opp.id is None:
                continue
            links = by_opp[opp.id]
            source_unis = {src.university_id for src, _ in links if src.university_id is not None}
            uid = next(iter(source_unis)) if len(source_unis) == 1 else None
            if uid is None:
                uid = index.find(
                    urls=[opp.official_url, *(found for _, found in links)],
                    names=[opp.title, *(src.name for src, _ in links)],
                )
            if uid is not None:
                opp.university_id = uid
                session.add(opp)
                linked += 1
        session.flush()
    return linked
