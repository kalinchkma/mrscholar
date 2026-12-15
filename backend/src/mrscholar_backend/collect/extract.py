"""Heuristic detail extraction from page text: no AI, no network.

Every function reads untrusted text, so each one works on bounded input (``MAX_SCAN_CHARS``
characters, ``MAX_SENTENCES`` sentences of at most ``MAX_SENT_LEN`` characters) and uses only
bounded patterns. A value is stored only when the text says it; each one comes with the
sentence it was read from (``Candidate.evidence``).
"""

import re
from collections.abc import Callable

from ..vocab_data import COUNTRIES, ENGLISH_TESTS, FIELDS
from . import normalize as nz
from .candidate import Candidate

MAX_SCAN_CHARS = 60_000
MAX_SENTENCES = 1_500
MAX_SENT_LEN = 600
MAX_FIELDS = 4
MAX_NOTES = 5
MAX_NATIONALITIES = 30
MAX_HOW_SENTENCES = 3
MAX_HOW_CHARS = 1_200

FIELD_NAMES = {f["name"] for f in FIELDS}

# Vocabulary field name -> words that signal it. Names must exist in the app's vocabulary.
_FIELD_KEYWORDS: dict[str, str] = {
    "Computer Science": r"computer science|computing|artificial intelligence|machine learning|"
    r"software|data science|cyber ?security|informatics|robotics",
    "Engineering": r"engineering|mechanical|civil|electrical|aerospace",
    "Mathematics": r"mathematic\w*|statistics|applied math",
    "Physics and Astronomy": r"physics|astronom\w*|astrophysics",
    "Chemistry": r"chemistry|chemical sciences",
    "Chemical Engineering": r"chemical engineering",
    "Biochemistry, Genetics and Molecular Biology": r"biochemistry|genetics|molecular biology|"
    r"genomics|bioinformatics|biotechnology",
    "Agricultural and Biological Sciences": r"agricultur\w*|biolog\w*|ecology|forestry|zoology|"
    r"food science",
    "Medicine": r"medicine|medical|clinical|surgery|public health|oncology|epidemiology",
    "Nursing": r"nursing|midwifery",
    "Neuroscience": r"neuroscience|neurology|cognitive science",
    "Psychology": r"psycholog\w*",
    "Social Sciences": r"social sciences?|sociology|political science|anthropology|"
    r"international relations|public policy|human rights|development studies|geography|law",
    "Arts and Humanities": r"humanities|history|philosoph\w*|literature|linguistics|music|"
    r"theology|classics|cultural studies",
    "Business, Management and Accounting": r"business|management|accounting|marketing|"
    r"entrepreneurship|mba",
    "Economics, Econometrics and Finance": r"economics|econometrics|finance",
    "Environmental Science": r"environmental|climate|sustainab\w*",
    "Earth and Planetary Sciences": r"geolog\w*|earth sciences?|geophysics|oceanograph\w*|"
    r"atmospheric|planetary",
    "Energy": r"renewable energy|energy (?:systems|transition|storage)|nuclear|solar",
    "Materials Science": r"materials? science|nanotechnolog\w*|polymers?",
    "Immunology and Microbiology": r"immunolog\w*|microbiolog\w*|virology",
    "Pharmacology, Toxicology and Pharmaceutics": r"pharmac\w*|toxicolog\w*",
    "Decision Sciences": r"operations research|decision sciences?|decision analysis",
    "Veterinary": r"veterinary",
    "Dentistry": r"dentistry|dental",
    "Health Professions": r"physiotherapy|occupational therapy|health professions|radiograph\w*",
}
_FIELD_RES = {
    name: re.compile(rf"\b(?:{pattern})\b", re.I)
    for name, pattern in _FIELD_KEYWORDS.items()
    if name in FIELD_NAMES
}

_COUNTRY_NAMES: dict[str, str] = {c["name"].lower(): c["name"] for c in COUNTRIES}
_COUNTRY_NAMES.update(
    {
        "usa": "United States",
        "uk": "United Kingdom",
        "korea": "South Korea",
        "turkey": "Türkiye",
        "czech republic": "Czechia",
        "the netherlands": "Netherlands",
    }
)


def _sentences(text: str) -> list[str]:
    text = nz.strip_control(text)[:MAX_SCAN_CHARS]
    out = [s for s in nz.sentences(text)[:MAX_SENTENCES] if len(s) <= MAX_SENT_LEN]
    return out


def _first(sents: list[str], pred: Callable[[str], bool]) -> str | None:
    return next((s for s in sents if pred(s)), None)


# ----------------------------------------------------------------------------- fields


def find_fields(title: str, sents: list[str]) -> tuple[list[str], str | None]:
    """Vocabulary field names the text is about: a mention in the title, or two in the text."""
    scores: dict[str, int] = {}
    for name, pat in _FIELD_RES.items():
        hits = 3 * len(pat.findall(title[: nz.MAX_TITLE])) + sum(
            len(pat.findall(s)) for s in sents[:400]
        )
        if hits >= 2:
            scores[name] = hits
    ranked = sorted(scores, key=lambda n: (-scores[n], n))[:MAX_FIELDS]
    if not ranked:
        return [], None
    top = _FIELD_RES[ranked[0]]
    return ranked, _first(sents, lambda s: bool(top.search(s)))


# ----------------------------------------------------------------------------- eligibility

_NATIONALS = re.compile(
    r"(?i:\b(?:citizens|nationals|residents|passport holders|applicants|candidates|students)"
    r"\s+(?:of|from))\s+(?P<list>[A-Z][^.;:()\n]{2,160}?)"
    r"(?=[.;:()\n]|\s+(?i:who|that|and (?:are|must|have|hold)|with|to apply|can|may|should|must"
    r"|only)\b|$)"
)
_ANY_NATIONALITY = re.compile(
    r"\b(?:all|any) nationalit(?:y|ies)\b|\bregardless of (?:their )?(?:nationality|citizenship)"
    r"|\bapplicants? (?:of|from) (?:any|all) (?:nationality|countr(?:y|ies))\b",
    re.I,
)
_DEVELOPING = re.compile(
    r"\b(?:developing|low[- ]and[- ]middle[- ]income|low[- ]income) countries\b|\bLMICs?\b", re.I
)
_LIST_SPLIT = re.compile(r"\s*(?:,|\band\b|\bor\b|&|/)\s*", re.I)

_GPA_A = re.compile(
    r"(?i:\b(?:c?gpa|grade point average)\b)[^.\d\n]{0,40}?"
    r"(?P<val>\d{1,2}(?:\.\d{1,2})?)(?:\s?(?:/|out of)\s?(?P<scale>\d{1,3}(?:\.\d{1,2})?))?"
)
_GPA_B = re.compile(
    r"(?i:\b(?:minimum|min\.?|at least)\b)[^.\d\n]{0,25}(?P<val>\d{1,2}(?:\.\d{1,2})?)"
    r"(?:\s?(?:/|out of)\s?(?P<scale>\d{1,3}(?:\.\d{1,2})?))?\s*(?i:c?gpa|grade point average)"
)
_CLASS = re.compile(
    r"(?i)\b(first[- ]class|upper[- ]second(?:[- ]class)?|lower[- ]second(?:[- ]class)?"
    r"|2[:.][12])\b(?:\s+honou?rs)?"
)
_CLASS_CUE = re.compile(r"(?i)\b(?:degree|honou?rs|classification|equivalent|required|minimum)\b")

_DEGREE = re.compile(
    r"(?i)\b(?P<lvl>bachelor'?s?|undergraduate|master'?s?|ph\.?d\.?|doctorate)\s+"
    r"(?:or equivalent\s+)?degree\b"
)
_DEGREE_CUE = re.compile(
    r"(?i)\b(?:requires?|required|must|hold(?:ing|s)?|possess\w*|completed|eligible|minimum|"
    r"should have|have)\b"
)
_LEVEL_NAMES = {"bachelor": "bachelor", "undergraduate": "bachelor", "master": "master"}

_AGE_CUE = re.compile(r"(?i)\b(?:age|aged|old|older|younger|born)\b")
_AGE = [
    re.compile(
        r"(?i)\b(?:under|below|younger than|no older than|not older than|less than)\s+"
        r"(?P<n>\d{2})\s*(?:years?(?:\s+(?:of age|old))?|yrs?)\b"
    ),
    re.compile(r"(?i)\bage limit\b[^.\d\n]{0,20}(?P<n>\d{2})\b"),
    re.compile(r"(?i)\bmaximum age\b[^.\d\n]{0,20}(?P<n>\d{2})\b"),
    re.compile(r"(?i)\baged?\s+(?P<n>\d{2})\s+(?:or\s+)?(?:under|younger|below)\b"),
]
_WORK = re.compile(
    r"(?i)\b(?P<n>\d{1,2}|one|two|three|four|five|six)\+?\s*(?:or more\s+)?years?(?:'|’)?\s+"
    r"(?:of\s+)?(?:(?:full[- ]time|relevant|professional|work(?:ing)?|research)\s+){0,3}"
    r"experience\b"
)
_NO_WORK = re.compile(
    r"(?i)\bno (?:prior |previous )?(?:work |professional )?experience (?:is )?"
    r"(?:required|needed|necessary)\b"
)
_ELIG_CUE = re.compile(
    r"(?i)\b(?:eligible|eligibility|applicants? (?:must|should|need)|candidates? (?:must|should)"
    r"|must (?:be|have|hold)|open to)\b"
)


def _countries_in(raw: str) -> list[str]:
    found: list[str] = []
    for part in _LIST_SPLIT.split(raw)[:60]:
        name = _COUNTRY_NAMES.get(part.strip().lower().removeprefix("the "))
        if name and name not in found:
            found.append(name)
    return found[:MAX_NATIONALITIES]


def find_eligibility(sents: list[str]) -> tuple[dict, dict[str, str]]:
    """Eligibility dict (only keys that were found) and one evidence sentence per key."""
    out: dict = {}
    ev: dict[str, str] = {}

    def put(key: str, value, sentence: str) -> None:
        if key not in out and value:
            out[key] = value
            ev[f"eligibility_{key}"] = sentence

    for s in sents:
        if "nationalities" not in out:
            for m in _NATIONALS.finditer(s):
                names = _countries_in(m.group("list"))
                if names:
                    put("nationalities", names, s)
                    break
        if "nationalities" not in out:
            if _ANY_NATIONALITY.search(s):
                put("nationalities", "any", s)
            elif _DEVELOPING.search(s):
                put("nationalities", "developing countries", s)
        if "min_gpa" not in out:
            for pat in (_GPA_B, _GPA_A):
                m = pat.search(s)
                if m:
                    val, scale = m.group("val"), m.group("scale")
                    try:
                        ok = float(val) <= (float(scale) if scale else 100)
                    except ValueError:
                        ok = False
                    if ok:
                        put("min_gpa", f"{val}/{scale}" if scale else val, s)
                        break
            else:
                m = _CLASS.search(s)
                if m and _CLASS_CUE.search(s):
                    put("min_gpa", m.group(0).lower(), s)
        if "degree_required" not in out and _DEGREE_CUE.search(s):
            m = _DEGREE.search(s)
            if m:
                lvl = m.group("lvl").lower().rstrip("s'").rstrip("'")
                key = _LEVEL_NAMES.get(lvl, "phd" if lvl.startswith(("ph", "doctor")) else lvl)
                put("degree_required", key, s)
        if "age_limit" not in out and _AGE_CUE.search(s):
            for pat in _AGE:
                m = pat.search(s)
                if m and 16 <= int(m.group("n")) <= 80:
                    put("age_limit", nz.clean(m.group(0), 100), s)
                    break
        if "work_experience" not in out:
            m = _WORK.search(s)
            if m:
                put("work_experience", nz.clean(m.group(0), 100), s)
            elif _NO_WORK.search(s):
                put("work_experience", "not required", s)
    notes: list[str] = []
    for s in sents:
        if len(notes) >= MAX_NOTES:
            break
        if len(s) <= 300 and _ELIG_CUE.search(s):
            note = nz.clean(s, 220)
            if note and note not in notes:
                notes.append(note)
    if notes:
        out["notes"] = notes
        ev["eligibility_notes"] = notes[0]
    return out, ev


# ----------------------------------------------------------------------------- English tests

_TEST = re.compile(
    r"(?i)\b(?P<name>IELTS|TOEFL|PTE|Duolingo)(?:\s+(?:iBT|Academic|English\s+Test))?\b"
    r"[^.\d\n]{0,50}?(?P<n>\d{1,3}(?:\.\d)?)\b"
)
_TEST_RANGE = {"IELTS": (3.0, 9.0), "TOEFL": (30, 120), "PTE": (30, 90), "Duolingo": (60, 160)}
_TEST_CANON = {name.lower(): name for name in ENGLISH_TESTS if name in _TEST_RANGE}


def find_english_tests(sents: list[str]) -> tuple[dict, str | None]:
    out: dict = {}
    evidence: str | None = None
    for s in sents:
        for m in _TEST.finditer(s):
            name = _TEST_CANON.get(m.group("name").lower())
            if name is None or name in out:
                continue
            value = float(m.group("n"))
            low, high = _TEST_RANGE[name]
            if not low <= value <= high:
                continue
            out[name] = value if name == "IELTS" else int(value)
            evidence = evidence or s
    return out, evidence


# ----------------------------------------------------------------------------- documents

_DOC_CUE = re.compile(
    r"(?i)\b(?:submit|upload|include|provide|attach|enclose|send|supply|required?|documents?|"
    r"application|must|should|need|supporting)\b"
)
_DOCS: list[tuple[str, re.Pattern[str]]] = [
    ("CV", re.compile(r"\bCV\b|(?i:curriculum vitae|r[ée]sum[ée])")),
    (
        "Statement of purpose",
        re.compile(
            r"(?i)statement of purpose|\bSOP\b|personal statement|motivation(?:al)? letter|"
            r"letter of motivation|cover letter|statement of interest"
        ),
    ),
    (
        "Reference letters",
        re.compile(
            r"(?i)reference letters?|letters? of (?:reference|recommendation)|"
            r"recommendation letters?|\breferees?\b|\b(?:two|three|2|3) references\b"
        ),
    ),
    ("Transcripts", re.compile(r"(?i)\btranscripts?\b|academic records|mark ?sheets?")),
    (
        "Research proposal",
        re.compile(r"(?i)research (?:proposal|plan|statement)|project proposal|study plan"),
    ),
    ("Writing sample", re.compile(r"(?i)writing samples?|sample of (?:your )?(?:written )?work")),
    ("Passport", re.compile(r"(?i)\bpassport\b|identity (?:document|card)")),
    (
        "Language certificate",
        re.compile(
            r"(?i)language (?:proficiency )?certificates?|english (?:language )?proficiency "
            r"(?:certificate|results?|scores?)"
        ),
    ),
    ("Degree certificate", re.compile(r"(?i)degree certificates?|\bdiplomas?\b")),
]


def find_documents(sents: list[str]) -> tuple[list[str], str | None]:
    found: list[str] = []
    best: tuple[int, str | None] = (0, None)
    for s in sents:
        if not _DOC_CUE.search(s):
            continue
        here = [label for label, pat in _DOCS if pat.search(s)]
        for label in here:
            if label not in found:
                found.append(label)
        if len(here) > best[0]:
            best = (len(here), s)
    return found, best[1]


# ----------------------------------------------------------------------------- how to apply

_HOW = re.compile(
    r"(?i)\bhow to apply\b|\bapply (?:online|through|via|by|at|using|directly)\b|"
    r"\bapplication (?:process|procedure|portal|form)\b|"
    r"\bsubmit (?:your|an?|the) (?:online )?application\b|"
    r"\bapplications? (?:are|is|must be|should be|can be) (?:submitted|made|accepted|received)\b|"
    r"\bto apply\b"
)


def find_how_to_apply(sents: list[str]) -> tuple[str | None, str | None]:
    picked: list[str] = []
    for s in sents:
        if len(s) <= 400 and _HOW.search(s) and s not in picked:
            picked.append(s)
            if len(picked) >= MAX_HOW_SENTENCES:
                break
    if not picked:
        return None, None
    return nz.clean(" ".join(picked), MAX_HOW_CHARS), picked[0]


# ----------------------------------------------------------------------------- duration, intake

_WORD_NUM = r"\d{1,2}|one|two|three|four|five|six|twelve"
_DURATION = [
    re.compile(
        r"(?i)\b(?:duration|lasts?|last for|period of|tenure of|term of|runs? for|funded for|"
        rf"awarded for)\b[^.\d\n]{{0,25}}(?P<n>{_WORD_NUM})[- ]"
        r"(?P<u>years?|months?|semesters?|weeks?)\b"
    ),
    re.compile(
        rf"(?i)\b(?P<n>{_WORD_NUM})[- ](?P<u>year|month|semester)s?[- ](?:long\s+)?"
        r"(?:programme|program|scholarship|fellowship|course|degree|award|grant|internship|"
        r"placement|stay)\b"
    ),
]
_SEASON = r"(?:fall|autumn|spring|summer|winter)"
_MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
)
_INTAKE_CUE = re.compile(
    r"(?i)\b(?:start(?:s|ing)?|commenc\w*|begin(?:s|ning)?|intake|enrol\w*|take place)\b"
)
_INTAKE = re.compile(
    rf"(?i)\b(?:{_SEASON}\s+(?:intake\s+)?(?:of\s+)?\d{{4}}|(?:(?:in|from)\s+)?{_MONTH}\.?\s+\d{{4}}|"
    rf"{_SEASON}\s+intake|(?:in|from)\s+{_MONTH}\b)"
)


def find_duration(sents: list[str]) -> tuple[str | None, str | None]:
    for s in sents:
        for pat in _DURATION:
            m = pat.search(s)
            if m:
                unit = m.group("u").lower()
                unit = unit if unit.endswith("s") else unit + "s"
                return f"{m.group('n')} {unit}", s
    return None, None


def find_intake(sents: list[str]) -> tuple[str | None, str | None]:
    for s in sents:
        if _INTAKE_CUE.search(s):
            m = _INTAKE.search(s)
            if m:
                return nz.clean(m.group(0), 100), s
    return None, None


# ----------------------------------------------------------------------------- entry point


def enrich_candidate(cand: Candidate, text: str) -> None:
    """Fill the detail fields that are still empty from ``text`` and record the evidence.

    Never overwrites a value a parser or feed already set. Never raises on odd input.
    """
    sents = _sentences(text)
    if not sents:
        return
    ev = cand.evidence

    if cand.funding_type == "unknown":
        ftype = nz.funding_type(" ".join(sents))
        if ftype != "unknown":
            cand.funding_type = ftype
            sent = _first(sents, lambda s: nz.funding_type(s) == ftype)
            if sent:
                ev["funding_type"] = sent

    if cand.amount_value is None:
        if not cand.amount_text:
            cand.amount_text = nz.amount_text(" ".join(sents))
        amount = nz.parse_amount(cand.amount_text)
        if amount is not None:
            cand.amount_value, cand.amount_currency = amount.value, amount.currency
            token = (cand.amount_text or "")[:30]
            sent = _first(sents, lambda s: token in s) if token else None
            if sent:
                ev["amount"] = sent

    if cand.app_fee_amount is None:
        fee = nz.fee_info(" ".join(sents))
        if fee.amount is not None:
            cand.app_fee_amount, cand.app_fee_currency = fee.amount, fee.currency
            sent = _first(sents, lambda s: "fee" in s.lower() or "free to apply" in s.lower())
            if sent:
                ev["app_fee"] = sent
        if fee.waiver and not cand.fee_waiver:
            cand.fee_waiver, cand.fee_waiver_text = True, fee.waiver_text

    if not cand.fields:
        fields, sent = find_fields(cand.title, sents)
        if fields:
            cand.fields = fields
            if sent:
                ev["fields"] = sent

    if not cand.eligibility:
        elig, elig_ev = find_eligibility(sents)
        cand.eligibility = elig
        ev.update(elig_ev)

    if not cand.english_tests:
        tests, sent = find_english_tests(sents)
        if tests:
            cand.english_tests = tests
            if sent:
                ev["english_tests"] = sent

    if not cand.documents:
        docs, sent = find_documents(sents)
        if docs:
            cand.documents = docs
            if sent:
                ev["documents"] = sent

    if not cand.how_to_apply:
        how, sent = find_how_to_apply(sents)
        if how:
            cand.how_to_apply = how
            ev["how_to_apply"] = sent or how

    if not cand.duration:
        duration, sent = find_duration(sents)
        if duration:
            cand.duration = duration
            ev["duration"] = sent or duration

    if not cand.intake:
        intake, sent = find_intake(sents)
        if intake:
            cand.intake = intake
            ev["intake"] = sent or intake
