"""robots.txt parsing (RFC 9309 rules: longest match wins, Allow wins ties, * and $ supported)."""

from dataclasses import dataclass, field

AGENT_NAME = "mrscholar"


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, path pattern)


MAX_RULES = 1000  # in total, per file
MAX_RULE_LENGTH = 512
MAX_PATH_LENGTH = 2048


def _match(pattern: str, path: str) -> bool:
    """Match ``path`` against a robots pattern ('*' wildcard, trailing '$' anchor) in linear time.

    No regular expressions: only prefix checks and left-to-right substring searches, so a hostile
    rule such as ``*a*a*a*b`` cannot cause catastrophic backtracking.
    """
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    parts = body.split("*")  # consecutive '*' give empty parts, which are skipped below
    first = parts[0]
    if not path.startswith(first):
        return False
    if len(parts) == 1:
        return path == first if anchored else True
    pos = len(first)
    for middle in parts[1:-1]:
        if not middle:
            continue
        found = path.find(middle, pos)
        if found < 0:
            return False
        pos = found + len(middle)
    last = parts[-1]
    if not last:
        return True
    if anchored:
        return path.endswith(last) and len(path) - len(last) >= pos
    return path.find(last, pos) >= 0


class Robots:
    def __init__(self, text: str | None, *, allow_all: bool = False, deny_all: bool = False):
        self.allow_all, self.deny_all = allow_all, deny_all
        self.groups: list[_Group] = []
        self._rule_count = 0
        if text:
            self._parse(text)

    def _parse(self, text: str) -> None:
        current: _Group | None = None
        last_was_agent = False
        for raw in text.splitlines()[:5000]:
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            name, _, value = line.partition(":")
            name, value = name.strip().lower(), value.strip()
            if name == "user-agent":
                if current is None or not last_was_agent:
                    current = _Group()
                    self.groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
            elif name in ("allow", "disallow") and current is not None:
                last_was_agent = False
                if value and len(value) <= MAX_RULE_LENGTH and self._rule_count < MAX_RULES:
                    # an empty Disallow means "allow everything"
                    self._rule_count += 1
                    current.rules.append((name == "allow", value))
            else:
                last_was_agent = False

    def can_fetch(self, path_and_query: str) -> bool:
        if self.deny_all:
            return False
        if self.allow_all:
            return True
        specific = [g for g in self.groups if any(AGENT_NAME in a for a in g.agents)]
        groups = specific or [g for g in self.groups if "*" in g.agents]
        path_and_query = path_and_query[:MAX_PATH_LENGTH]
        best_len, allowed = -1, True
        for g in groups:
            for allow, pattern in g.rules:
                if not _match(pattern, path_and_query):
                    continue
                if len(pattern) > best_len or (allow and len(pattern) == best_len):
                    best_len, allowed = len(pattern), allow
        return allowed
