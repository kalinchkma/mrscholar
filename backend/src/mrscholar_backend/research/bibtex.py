"""A small, safe BibTeX reader. Pure text scanning, no eval. Regexes use bounded repeats only
(no adjacent unbounded quantifiers), so none can backtrack quadratically.

Hard limits keep hostile input linear and bounded: total size, entry count, brace depth, value
size and fields per entry. A malformed entry is skipped (with a warning) and scanning resumes
after the point where it went wrong, so the whole run stays O(n).
"""

import re
import unicodedata
from dataclasses import dataclass, field

MAX_CHARS = 500_000
MAX_ENTRIES = 500
MAX_DEPTH = 20
MAX_VALUE = 20_000
MAX_FIELDS = 60

_HEAD = re.compile(r"@\s*([A-Za-z]{1,30})\s*([{(])")
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_:-]{0,40}")
_BARE = re.compile(r"[^\s,#{}()\"=]{1,100}")
_WS = re.compile(r"\s*")
_SPECIAL = re.compile(r"[{}\\]")
_ACCENTS = {
    '"': "\u0308",
    "'": "\u0301",
    "`": "\u0300",
    "^": "\u0302",
    "~": "\u0303",
    "c": "\u0327",
}
_ACCENT_RE = re.compile(r"\\([\"'`^~c])[ \t]{0,8}\{?[ \t]{0,8}([A-Za-z])\}?")
_ESCAPED = re.compile(r"\\([&%_#$])")
_SKIP = {"comment", "preamble", "string"}


class _Bad(Exception):
    def __init__(self, pos: int, why: str) -> None:
        super().__init__(why)
        self.pos, self.why = pos, why


@dataclass
class Entry:
    kind: str
    key: str
    fields: dict[str, str] = field(default_factory=dict)


def clean(value: str) -> str:
    value = value[:MAX_VALUE]
    value = _ACCENT_RE.sub(lambda m: unicodedata.normalize("NFC", m[2] + _ACCENTS[m[1]]), value)
    value = _ESCAPED.sub(r"\1", value)
    value = value.replace("{", "").replace("}", "").replace("~", " ").replace("\x00", "")
    return " ".join(value.split())[:MAX_VALUE]


def _skip_ws(text: str, pos: int) -> int:
    m = _WS.match(text, pos)
    return m.end() if m else pos


def _braced(text: str, pos: int) -> tuple[str, int]:
    """``text[pos] == '{'``; return the inside and the index after the matching brace."""
    depth, i, start = 0, pos, pos + 1
    while True:
        m = _SPECIAL.search(text, i)
        if m is None:
            raise _Bad(len(text), "unterminated brace")
        c = m.group()
        i = m.end()
        if c == "\\":
            i += 1  # skip the escaped character
        elif c == "{":
            depth += 1
            if depth > MAX_DEPTH:
                raise _Bad(i, "braces nested too deeply")
        else:
            depth -= 1
            if depth == 0:
                return text[start : i - 1], i
        if i - start > MAX_VALUE * 5:
            raise _Bad(i, "value too long")


def _quoted(text: str, pos: int) -> tuple[str, int]:
    depth, i = 0, pos + 1
    limit = min(len(text), pos + MAX_VALUE * 5)
    while i < limit:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
            if depth > MAX_DEPTH:
                raise _Bad(i, "braces nested too deeply")
        elif c == "}":
            depth = max(0, depth - 1)
        elif c == '"' and depth == 0:
            return text[pos + 1 : i], i + 1
        i += 1
    raise _Bad(limit, "unterminated string")


def _value(text: str, pos: int) -> tuple[str, int]:
    parts: list[str] = []
    while True:
        pos = _skip_ws(text, pos)
        if pos >= len(text):
            raise _Bad(pos, "unexpected end")
        c = text[pos]
        if c == "{":
            part, pos = _braced(text, pos)
        elif c == '"':
            part, pos = _quoted(text, pos)
        else:
            m = _BARE.match(text, pos)
            if m is None:
                raise _Bad(pos + 1, "bad value")
            part, pos = m.group(), m.end()
        parts.append(part)
        if sum(map(len, parts)) > MAX_VALUE * 5:
            raise _Bad(pos, "value too long")
        pos = _skip_ws(text, pos)
        if pos < len(text) and text[pos] == "#":
            pos += 1
            continue
        return "".join(parts), pos


def _entry(text: str, start: int, kind: str, close: str, pos: int) -> tuple[Entry, int]:
    key_end = pos
    while key_end < len(text) and text[key_end] not in ",{}()" and key_end - pos < 200:
        key_end += 1
    if key_end >= len(text) or text[key_end] not in ",}" + close:
        raise _Bad(max(key_end, start + 1), "bad entry key")
    key = text[pos:key_end].strip()
    if "=" in key or any(c.isspace() for c in key):
        raise _Bad(max(key_end, start + 1), "bad entry key")
    entry = Entry(kind, clean(key)[:200])
    pos = key_end
    while True:
        pos = _skip_ws(text, pos)
        while pos < len(text) and text[pos] == ",":
            pos = _skip_ws(text, pos + 1)
        if pos >= len(text):
            raise _Bad(pos, "unterminated entry")
        if text[pos] in "})":
            return entry, pos + 1
        m = _NAME.match(text, pos)
        if m is None:
            raise _Bad(pos + 1, "bad field name")
        name = m.group().lower()
        pos = _skip_ws(text, m.end())
        if pos >= len(text) or text[pos] != "=":
            raise _Bad(pos + 1, "missing '='")
        raw, pos = _value(text, pos + 1)
        if len(entry.fields) >= MAX_FIELDS:
            raise _Bad(pos, "too many fields")
        entry.fields.setdefault(name, clean(raw))


def parse_bibtex(text: str) -> tuple[list[Entry], list[str]]:
    """Return (entries, warnings). Never raises on malformed input."""
    if len(text) > MAX_CHARS:
        return [], ["input too large"]
    entries: list[Entry] = []
    warnings: list[str] = []
    i = 0
    while len(entries) < MAX_ENTRIES:
        at = text.find("@", i)
        if at < 0:
            break
        head = _HEAD.match(text, at)
        if head is None:
            i = at + 1
            continue
        kind = head.group(1).lower()
        close = "}" if head.group(2) == "{" else ")"
        try:
            if kind in _SKIP:
                if head.group(2) == "{":
                    _, i = _braced(text, head.end() - 1)
                else:
                    i = head.end()
                continue
            entry, i = _entry(text, at, kind, close, head.end())
            entries.append(entry)
        except _Bad as bad:
            if len(warnings) < 20:
                warnings.append(f"skipped an entry near offset {at}: {bad.why}")
            i = max(bad.pos, at + 1)
    if len(entries) >= MAX_ENTRIES:
        warnings.append(f"stopped after {MAX_ENTRIES} entries")
    return entries, warnings
