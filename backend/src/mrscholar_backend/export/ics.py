"""Minimal RFC 5545 writer for all-day deadline events."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

PRODID = "-//MrScholar//Deadlines//EN"
_MAX_OCTETS = 75


@dataclass(frozen=True)
class DeadlineEvent:
    uid: str
    day: date
    summary: str
    description: str = ""
    url: str | None = None


def escape_text(value: str) -> str:
    """Escape a TEXT value (RFC 5545 3.3.11) and drop control characters."""
    cleaned = "".join(
        ch for ch in value.replace("\r\n", "\n").replace("\r", "\n") if ch == "\n" or ch >= " "
    )
    cleaned = cleaned.replace("\x7f", "")
    return (
        cleaned.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    )


def _clean_uri(value: str | None) -> str | None:
    """URI values are not TEXT: no escaping, but no whitespace or control characters either."""
    if not value or not value.lower().startswith(("http://", "https://")):
        return None
    if any(ch <= " " or ch == "\x7f" or ch > "~" for ch in value):
        return None
    return value


def fold(line: str) -> list[str]:
    """Fold to at most 75 octets per physical line, never splitting a UTF-8 character."""
    out: list[str] = []
    cur = ""
    cur_len = 0
    limit = _MAX_OCTETS
    for ch in line:
        n = len(ch.encode("utf-8"))
        if cur_len + n > limit:
            out.append(cur)
            cur, cur_len, limit = " ", 1, _MAX_OCTETS  # continuation lines start with a space
        cur += ch
        cur_len += n
    out.append(cur)
    return out


def render_calendar(events: list[DeadlineEvent], *, now: datetime | None = None) -> bytes:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:MrScholar deadlines",
    ]
    for ev in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{ev.uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{ev.day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{ev.day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{escape_text(ev.summary)}",
        ]
        if ev.description:
            lines.append(f"DESCRIPTION:{escape_text(ev.description)}")
        url = _clean_uri(ev.url)
        if url:
            lines.append(f"URL:{url}")
        lines += ["TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    folded = [part for line in lines for part in fold(line)]
    return ("\r\n".join(folded) + "\r\n").encode("utf-8")
