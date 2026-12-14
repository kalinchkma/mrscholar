"""Discovery settings (AppSetting rows) and their validation.

discovery_scope: "all" (default) walks every university with a website, "targets" only the
user's targets (stored, applied-to or suggested), "off" fetches nothing on its own.
discovery_batch_size: universities per scheduled batch, 1..50 (default 15).
"""

import re

from sqlmodel import Session

from ...models import AppSetting

SCOPE_KEY = "discovery_scope"
BATCH_KEY = "discovery_batch_size"
SCOPES = ("all", "targets", "off")
DEFAULT_SCOPE = "all"
DEFAULT_BATCH = 15
MAX_BATCH = 50
RECHECK_DAYS = 30
RETRY_FAILED_DAYS = 7  # sites that were unreachable are tried again sooner
_DIGITS = re.compile(r"[0-9]{1,3}")


def validate_discovery_setting(key: str, value: str) -> None:
    """Raise ValueError for a bad value of one of the discovery settings; other keys pass."""
    if key == SCOPE_KEY:
        if value not in SCOPES:
            raise ValueError(f"{SCOPE_KEY} must be one of: {', '.join(SCOPES)}")
    elif key == BATCH_KEY:
        if not _DIGITS.fullmatch(value) or not 1 <= int(value) <= MAX_BATCH:
            raise ValueError(f"{BATCH_KEY} must be a whole number from 1 to {MAX_BATCH}")


def get_scope(session: Session) -> str:
    row = session.get(AppSetting, SCOPE_KEY)
    return row.value if row is not None and row.value in SCOPES else DEFAULT_SCOPE


def get_batch_size(session: Session) -> int:
    row = session.get(AppSetting, BATCH_KEY)
    if row is not None and _DIGITS.fullmatch(row.value) and 1 <= int(row.value) <= MAX_BATCH:
        return int(row.value)
    return DEFAULT_BATCH
