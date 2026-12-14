"""Built-in content (guides and email templates) shipped in the repo-root ``content/`` folder.

Where it is found, first match wins:
1. env ``MRSCHOLAR_CONTENT_DIR``
2. ``sys._MEIPASS/content`` (frozen PyInstaller binary; see scripts/build_sidecar.py)
3. repo-root ``content/`` (development)

Guide files are Markdown with front matter between ``---`` lines; every front matter line is
``key: <JSON value>``. Anything malformed is skipped with a log line and never crashes startup.
Only ids listed in ``index.json`` are ever read, so a request cannot reach other files.
"""

import hashlib
import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from .db import AppMeta
from .models import Template, University

log = logging.getLogger(__name__)

MAX_FILE_BYTES = 1_000_000
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,100}$")
SEED_FILE = "universities.json"
SEED_HASH_KEY = "university_seed_sha256"
MAX_SEED_BYTES = 20_000_000
GUIDE_KINDS = {"guide", "document", "research"}

# Content template kinds are fine-grained; Template.kind uses the coarse TemplateKind enum.
TEMPLATE_KIND_MAP = {
    "professor_first_contact_phd": "professor_email",
    "professor_first_contact_masters_research": "professor_email",
    "professor_ra_inquiry": "professor_email",
    "professor_internship_inquiry": "professor_email",
    "follow_up": "follow_up",
    "fee_waiver_request": "fee_waiver",
    "reference_request_to_referee": "reference_request",
    "referee_brief": "reference_request",
}


def content_dir() -> Path | None:
    env = os.environ.get("MRSCHOLAR_CONTENT_DIR")
    candidates: list[Path] = []
    if env:
        candidates.append(Path(env))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "content")
    candidates.append(Path(__file__).resolve().parents[3] / "content")
    for c in candidates:
        if (c / "index.json").is_file():
            return c
    log.warning("content directory not found; built-in content is unavailable")
    return None


@dataclass
class Guide:
    id: str
    title: str
    stage: str | None
    kind: str
    tags: list[str]
    meta: dict[str, Any] = field(default_factory=dict)
    body: str = ""


@dataclass
class BuiltinTemplate:
    id: str
    kind: str
    subject: str
    body: str


def _read_text(path: Path) -> str:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("file too large")
    return path.read_text(encoding="utf-8")


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing front matter")
    meta: dict[str, Any] = {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return meta, "\n".join(lines[i + 1 :]).strip("\n")
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        if not sep or not key.strip():
            raise ValueError(f"bad front matter line {i}")
        meta[key.strip()] = json.loads(value)
    raise ValueError("unterminated front matter")


def _index(root: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(_read_text(root / "index.json"))
    except (OSError, ValueError) as exc:
        log.warning("content index unreadable: %s", type(exc).__name__)
        return []
    if not isinstance(data, list):
        log.warning("content index is not a list")
        return []
    return [e for e in data if isinstance(e, dict)]


def _safe_path(root: Path, rel: object) -> Path | None:
    if not isinstance(rel, str) or "\x00" in rel:
        return None
    p = (root / rel).resolve()
    return p if p.is_relative_to(root.resolve()) and p.is_file() else None


def _load_guide(root: Path, entry: dict[str, Any]) -> Guide | None:
    gid = entry.get("id")
    if not isinstance(gid, str) or not ID_RE.match(gid):
        log.warning("content: skipping index entry with invalid id")
        return None
    path = _safe_path(root, entry.get("path"))
    if path is None:
        log.warning("content: skipping %s (file missing or outside content dir)", gid)
        return None
    try:
        meta, body = parse_front_matter(_read_text(path))
        if meta.get("id") != gid or not isinstance(meta.get("title"), str):
            raise ValueError("front matter id/title mismatch")
        tags = meta.get("tags", [])
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ValueError("tags must be a list of strings")
    except (OSError, ValueError) as exc:  # JSONDecodeError and UnicodeDecodeError are ValueErrors
        log.warning("content: skipping guide %s (%s)", gid, type(exc).__name__)
        return None
    stage = meta.get("stage")
    return Guide(
        id=gid,
        title=meta["title"],
        stage=stage if isinstance(stage, str) else None,
        kind=str(entry.get("kind")),
        tags=tags,
        meta=meta,
        body=body,
    )


def load_guides(root: Path | None = None) -> dict[str, Guide]:
    """Guides listed in the index, in index order. Broken ones are skipped."""
    root = root or content_dir()
    if root is None:
        return {}
    out: dict[str, Guide] = {}
    for entry in _index(root):
        if entry.get("kind") in GUIDE_KINDS and (g := _load_guide(root, entry)):
            out[g.id] = g
    return out


def load_templates(root: Path | None = None) -> list[BuiltinTemplate]:
    root = root or content_dir()
    if root is None:
        return []
    out: list[BuiltinTemplate] = []
    for entry in _index(root):
        if entry.get("kind") != "template":
            continue
        tid = entry.get("id")
        try:
            if not isinstance(tid, str) or not ID_RE.match(tid):
                raise ValueError("invalid id")
            path = _safe_path(root, entry.get("path"))
            if path is None:
                raise ValueError("file missing")
            data = json.loads(_read_text(path))
            if data.get("id") != tid or not isinstance(data.get("body"), str):
                raise ValueError("id/body mismatch")
            subject = data.get("subject")
            if not isinstance(subject, str):
                raise ValueError("subject must be a string")
            out.append(
                BuiltinTemplate(
                    id=tid,
                    kind=TEMPLATE_KIND_MAP.get(str(data.get("kind")), "other"),
                    subject=subject,
                    body=data["body"],
                )
            )
        except (OSError, ValueError, AttributeError) as exc:
            log.warning("content: skipping template %s (%s)", tid, type(exc).__name__)
    return out


def sync_builtin_templates(session: Session, templates: list[BuiltinTemplate]) -> int:
    """Upsert built-ins by name. User templates (built_in false) are never touched."""
    changed = 0
    for t in templates:
        row = session.exec(
            select(Template).where(Template.name == t.id, col(Template.built_in).is_(True))
        ).first()
        if row is None:
            session.add(
                Template(kind=t.kind, name=t.id, subject=t.subject, body=t.body, built_in=True)
            )
            changed += 1
        elif (row.kind, row.subject, row.body) != (t.kind, t.subject, t.body):
            row.kind, row.subject, row.body = t.kind, t.subject, t.body
            session.add(row)
            changed += 1
    session.commit()
    return changed


def seed_dir() -> Path | None:
    """env MRSCHOLAR_SEED_DIR, then sys._MEIPASS/data/seed (frozen), then repo data/seed."""
    candidates: list[Path] = []
    if env := os.environ.get("MRSCHOLAR_SEED_DIR"):
        candidates = [Path(env)]  # explicit override: no fallback
    elif meipass := getattr(sys, "_MEIPASS", None):
        candidates.append(Path(meipass) / "data" / "seed")
    if not env:
        candidates.append(Path(__file__).resolve().parents[3] / "data" / "seed")
    for c in candidates:
        if (c / SEED_FILE).is_file():
            return c
    log.warning("university seed not found; skipping")
    return None


def _clean_str(value: object, limit: int) -> str | None:
    if not isinstance(value, str) or "\x00" in value:
        return None
    value = value.strip()
    return value if value and len(value) <= limit else None


def parse_university(rec: object) -> dict[str, Any] | None:
    """Validate one seed record. Returns University column values or None (skip).

    leiden_scores has no University column, so it is not stored.
    """
    if not isinstance(rec, dict):
        return None
    ror = _clean_str(rec.get("ror_id"), 64)
    name = _clean_str(rec.get("name"), 500)
    if not ror or not ror.startswith("https://ror.org/") or not name:
        return None
    cc = _clean_str(rec.get("country_code"), 2)
    aliases = rec.get("aliases")
    aliases = aliases if isinstance(aliases, list) else []
    tiers = rec.get("tiers_by_field")
    tiers = tiers if isinstance(tiers, dict) else {}
    tier = rec.get("tier_overall")
    website = _clean_str(rec.get("website"), 2048)
    return {
        "ror_id": ror,
        "name": name,
        "aliases": [a for a in (_clean_str(x, 200) for x in aliases[:100]) if a],
        "country": cc.upper() if cc and len(cc) == 2 and cc.isalpha() else None,
        "city": _clean_str(rec.get("city"), 200),
        "website": website if website and website.lower().startswith("https://") else None,
        "tier_overall": tier if tier in ("top", "mid") else None,
        "tiers": {
            k: v
            for k, v in tiers.items()
            if isinstance(k, str) and len(k) <= 200 and v in ("top", "mid")
        },
    }


def load_university_seed(engine: Engine, root: Path | None = None) -> int:
    """Upsert the seed universities by ror_id; returns rows written.

    Skipped when the seed file hash equals the one stored in app_meta. Seed-owned fields
    (name, aliases, country, city, website, tiers) are refreshed when the seed changes;
    ``enabled`` and every user-added university (other ror_id or none) are never touched.
    """
    root = root or seed_dir()
    if root is None:
        return 0
    path = root / SEED_FILE
    if path.stat().st_size > MAX_SEED_BYTES:
        log.warning("university seed too large; skipping")
        return 0
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    with Session(engine) as session:
        meta = session.get(AppMeta, SEED_HASH_KEY)
        if meta is not None and meta.value == digest:
            return 0
        try:
            records = json.loads(raw)
        except ValueError:
            log.warning("university seed is not valid JSON; skipping")
            return 0
        if not isinstance(records, list):
            log.warning("university seed is not a list; skipping")
            return 0
        existing = {
            u.ror_id: u
            for u in session.exec(select(University).where(col(University.ror_id).is_not(None)))
        }
        written = skipped = 0
        for rec in records:
            vals = parse_university(rec)
            if vals is None:
                skipped += 1
                continue
            row = existing.get(vals["ror_id"])
            if row is None:
                session.add(University(**vals))
                written += 1
                continue
            changed = False
            for k, v in vals.items():
                if getattr(row, k) != v:
                    setattr(row, k, v)
                    changed = True
            if changed:
                session.add(row)
                written += 1
        if skipped:
            log.warning("university seed: skipped %d malformed records", skipped)
        if meta is None:
            session.add(AppMeta(key=SEED_HASH_KEY, value=digest))
        else:
            meta.value = digest
            session.add(meta)
        session.commit()
        return written


def load_builtin_content(engine: Engine) -> None:
    """Startup entry point, called after migrations. Never raises for bad content."""
    try:
        with Session(engine) as session:
            sync_builtin_templates(session, load_templates())
    except Exception:
        log.exception("loading built-in templates failed")
    try:
        load_university_seed(engine)
    except Exception:
        log.exception("loading university seed failed")
