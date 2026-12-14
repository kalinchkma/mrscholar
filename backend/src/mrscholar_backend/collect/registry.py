"""Default sources shipped with the app, and helpers to keep them in the ``sources`` table.

Every entry here is an official source (government scheme, national agency or university).
robots.txt and terms were checked on 2026-12-14; the fetcher re-checks robots.txt on every run.
Users add their own sources through the normal ``/sources`` API; those are never touched here.
"""

from dataclasses import dataclass

from sqlmodel import Session, select

from ..models import Source, utcnow
from .candidate import ParseContext

UNIVERSITY_PAGE_KEYS = frozenset({"edinburgh_funding", "cambridge_funding"})


@dataclass(frozen=True)
class SourceDef:
    key: str  # also the parser_key stored on the row
    name: str
    url: str
    kind: str  # rss | html
    country: str  # ISO-3166 alpha-2 (EU for European Union)
    fixture: str  # file in tests/fixtures/collect used by --offline and the parser tests
    parser: str = "page"  # which function in parsers.PARSERS reads the content
    type: str = "scholarship"
    degree_hint: tuple[str, ...] = ()
    title_from: str = "h1"
    title: str | None = None

    @property
    def category(self) -> str:
        return "university_page" if self.key in UNIVERSITY_PAGE_KEYS else "official_body"

    def context(self) -> ParseContext:
        return ParseContext(
            url=self.url,
            country=self.country,
            type=self.type,
            degree_hint=self.degree_hint,
            title_from=self.title_from,
            title=self.title,
        )


DEFAULT_SOURCES: tuple[SourceDef, ...] = (
    SourceDef("fulbright", "Fulbright Program (US)", "https://fulbrightprogram.org/apply/",
              "html", "US", "fulbright.html", degree_hint=("masters", "phd"),
              title="Fulbright Program: study, teach or research abroad"),
    SourceDef("nsf_funding", "NSF upcoming funding due dates (US)",
              "https://www.nsf.gov/rss/rss_www_funding-upcoming/rss.xml",
              "rss", "US", "nsf.xml", parser="feed"),
    SourceDef("commonwealth", "Commonwealth Scholarship Commission (UK)",
              "https://cscuk.fcdo.gov.uk/scholarships/",
              "html", "GB", "cscuk.html", parser="wp_posts"),
    SourceDef("ukri_opportunities", "UKRI funding opportunities (UK)",
              "https://www.ukri.org/opportunity/feed/", "rss", "GB", "ukri.xml", parser="feed"),
    SourceDef("edinburgh_funding", "University of Edinburgh postgraduate fees and funding",
              "https://study.ed.ac.uk/postgraduate/fees-funding",
              "html", "GB", "edinburgh.html", degree_hint=("masters", "phd"),
              title="University of Edinburgh: postgraduate fees and funding"),
    SourceDef("cambridge_funding", "University of Cambridge postgraduate funding",
              "https://www.postgraduate.study.cam.ac.uk/funding",
              "html", "GB", "cambridge.html", degree_hint=("masters", "phd"),
              title="University of Cambridge: postgraduate funding"),
    SourceDef("erasmus_mundus", "Erasmus Mundus Joint Masters (EU)",
              "https://erasmus-plus.ec.europa.eu/opportunities/individuals/students/erasmus-mundus-joint-masters",
              "html", "EU", "erasmus_mundus.html", type="masters", degree_hint=("masters",)),
    SourceDef("nl_scholarship", "NL Scholarship (Netherlands)",
              "https://www.studyinnl.org/finances/nl-scholarship",
              "html", "NL", "nl_scholarship.html", degree_hint=("undergrad", "masters")),
    SourceDef("swiss_excellence", "Swiss Government Excellence Scholarships",
              "https://www.sbfi.admin.ch/en/swiss-government-excellence-scholarships",
              "html", "CH", "swiss.html", degree_hint=("phd", "postdoc")),
    SourceDef("eiffel", "France Excellence Eiffel scholarship programme",
              "https://www.campusfrance.org/en/france-excellence-eiffel-scholarship-program",
              "html", "FR", "eiffel.html", degree_hint=("masters", "phd")),
    SourceDef("study_in_sweden", "Study in Sweden scholarships",
              "https://studyinsweden.se/scholarships/",
              "html", "SE", "sweden.html", degree_hint=("masters",),
              title="Scholarships for international students in Sweden"),
    SourceDef("hungaricum", "Stipendium Hungaricum (Hungary)",
              "https://stipendiumhungaricum.hu/", "html", "HU", "hungaricum.html",
              degree_hint=("undergrad", "masters", "phd"), title_from="title"),
    SourceDef("turkiye_burslari", "Turkiye Scholarships (Turkiye Burslari)",
              "https://turkiyeburslari.gov.tr/", "html", "TR", "turkiye.html",
              degree_hint=("undergrad", "masters", "phd"), title="Turkiye Scholarships"),
    SourceDef("mext", "Study in Japan: scholarships (MEXT and others)",
              "https://www.studyinjapan.go.jp/en/planning/scholarships/",
              "html", "JP", "mext.html", degree_hint=("undergrad", "masters", "phd"),
              title="Scholarships for studying in Japan (MEXT and others)"),
    SourceDef("jsps_postdoc", "JSPS Postdoctoral Fellowships for Research in Japan",
              "https://www.jsps.go.jp/english/e-fellow/",
              "html", "JP", "jsps.html", type="postdoc", degree_hint=("postdoc",)),
    SourceDef("gks", "Global Korea Scholarship (GKS)",
              "https://www.studyinkorea.go.kr/en/plan/scholarship.do?tab=gks-tab1",
              "html", "KR", "gks.html", degree_hint=("undergrad", "masters", "phd"),
              title="Global Korea Scholarship (GKS)"),
    SourceDef("vanier", "Vanier Canada Graduate Scholarships",
              "https://vanier.gc.ca/en/home-accueil.html",
              "html", "CA", "vanier.html", type="phd", degree_hint=("phd",), title_from="title"),
    SourceDef("manaaki", "Manaaki New Zealand Scholarships",
              "https://www.nzscholarships.govt.nz/",
              "html", "NZ", "manaaki.html", title="Manaaki New Zealand Scholarships"),
)  # fmt: skip

BY_KEY: dict[str, SourceDef] = {d.key: d for d in DEFAULT_SOURCES}


def ensure_default_sources(session: Session) -> int:
    """Insert default sources whose URL is missing. Existing rows (and user edits) are kept."""
    existing = set(session.exec(select(Source.url)).all())
    added = 0
    for d in DEFAULT_SOURCES:
        if d.url in existing:
            continue
        session.add(
            Source(
                name=d.name,
                url=d.url,
                kind=d.kind,
                country=d.country,
                parser_key=d.key,
                is_default=True,
                category=d.category,
                origin="builtin",
                created_at=utcnow(),
            )
        )
        added += 1
    session.commit()
    return added


def definition_for(source: Source) -> SourceDef | None:
    return BY_KEY.get(source.parser_key or "") if source.is_default else None
