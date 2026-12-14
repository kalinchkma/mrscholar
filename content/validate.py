"""Validate MrScholar content. Stdlib only. Run: uv run --python 3.12 python content/validate.py [--write-index]"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GUIDE_DIRS = {"guides": "guide", "documents": "document", "research": "research"}
SECTIONS = ["Checklist", "Steps", "Tips", "Common mistakes"]
FIELDS = ["id", "title", "stage", "order", "summary", "est_time", "tags", "official_links"]
KINDS = ["professor_first_contact_phd", "professor_first_contact_masters_research", "professor_ra_inquiry",
         "professor_internship_inquiry", "follow_up", "thank_you_after_meeting", "reference_request_to_referee",
         "referee_brief", "fee_waiver_request", "deadline_extension_request", "offer_acceptance", "offer_decline_polite"]
FIRST_CONTACT = KINDS[:4]
PH = re.compile(r"\{([a-z][a-z0-9_]*)\}")
errors = []


def err(msg):
    errors.append(msg)


def parse_front_matter(text, name):
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        err(f"{name}: missing front matter")
        return None, ""
    fm = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(": ")
        try:
            fm[k] = json.loads(v)  # every value is JSON
        except json.JSONDecodeError:
            err(f"{name}: front matter value for '{k}' is not valid JSON")
    return fm, m.group(2)


def load_guides():
    items = []
    for d, kind in GUIDE_DIRS.items():
        for p in sorted((ROOT / d).glob("*.md")):
            rel = p.relative_to(ROOT).as_posix()
            fm, body = parse_front_matter(p.read_text(encoding="utf-8"), rel)
            if fm is None:
                continue
            for f in FIELDS:
                if f not in fm:
                    err(f"{rel}: missing field '{f}'")
            if fm.get("id") != p.stem:
                err(f"{rel}: id must equal file name")
            if not isinstance(fm.get("order"), int):
                err(f"{rel}: order must be an integer")
            if not isinstance(fm.get("tags"), list) or not fm.get("tags"):
                err(f"{rel}: tags must be a non-empty list")
            links = fm.get("official_links")
            if not isinstance(links, list):
                err(f"{rel}: official_links must be a list")
            else:
                for l in links:
                    if not (isinstance(l, dict) and l.get("label") and str(l.get("url", "")).startswith("https://")):
                        err(f"{rel}: bad official link {l}")
            heads = re.findall(r"^## (.+)$", body, re.M)
            for s in SECTIONS:
                if s not in heads:
                    err(f"{rel}: missing section '## {s}'")
            if "Checklist" in heads:
                chk = body.split("## Checklist")[1].split("\n## ")[0]
                if not re.search(r"^- \[ \] ", chk, re.M):
                    err(f"{rel}: checklist has no task items")
            if "Steps" in heads:
                st = body.split("## Steps")[1].split("\n## ")[0]
                if not re.search(r"^1\. ", st, re.M):
                    err(f"{rel}: steps must be a numbered list")
            items.append({"id": fm.get("id"), "path": rel, "kind": kind, "title": fm.get("title"), "stage": fm.get("stage")})
    return items


def load_templates():
    items = []
    for p in sorted((ROOT / "templates").glob("*.json")):
        rel = p.relative_to(ROOT).as_posix()
        try:
            t = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            err(f"{rel}: invalid JSON ({e})")
            continue
        for f in ["id", "kind", "name", "subject", "body", "placeholders"]:
            if f not in t:
                err(f"{rel}: missing field '{f}'")
        if t.get("id") != p.stem:
            err(f"{rel}: id must equal file name")
        if t.get("kind") not in KINDS:
            err(f"{rel}: unknown kind {t.get('kind')}")
        declared = []
        for ph in t.get("placeholders", []):
            if not (isinstance(ph, dict) and ph.get("name") and ph.get("description")):
                err(f"{rel}: placeholder needs name and description")
                continue
            if not re.fullmatch(r"[a-z][a-z0-9_]*", ph["name"]):
                err(f"{rel}: placeholder '{ph['name']}' is not snake_case")
            declared.append(ph["name"])
        if len(declared) != len(set(declared)):
            err(f"{rel}: duplicate placeholder declared")
        used = set(PH.findall(t.get("subject", "") + "\n" + t.get("body", "")))
        for u in sorted(used - set(declared)):
            err(f"{rel}: placeholder {{{u}}} used but not declared")
        for d in sorted(set(declared) - used):
            err(f"{rel}: placeholder {{{d}}} declared but not used")
        if t.get("kind") in FIRST_CONTACT:
            n = len(t.get("body", "").split())
            if not 120 <= n <= 250:
                err(f"{rel}: body has {n} words (expected 120 to 250 before placeholders are filled)")
            for need in ("professor_recent_paper_title", "why_it_connects"):
                if need not in declared:
                    err(f"{rel}: must use {{{need}}}")
            if "CV" not in t.get("body", ""):
                err(f"{rel}: body must mention the attached CV")
        items.append({"id": t.get("id"), "path": rel, "kind": "template", "title": t.get("name"), "stage": None, "_k": t.get("kind")})
    have = {i["_k"] for i in items}
    for k in KINDS:
        if k not in have:
            err(f"templates: missing kind {k}")
    for i in items:
        i.pop("_k")
    return items


def main():
    guides = load_guides()
    temps = load_templates()
    idx_path = ROOT / "index.json"
    if "--write-index" in sys.argv:
        order = {"guide": 0, "document": 1, "research": 2, "template": 3}
        entries = sorted(guides + temps, key=lambda e: (order[e["kind"]], e["path"]))
        idx_path.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        index = json.loads(idx_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        err(f"index.json: cannot read ({e})")
        index = []
    actual = {e["path"]: e for e in guides + temps}
    listed = {}
    for e in index:
        for f in ("id", "path", "kind", "title", "stage"):
            if f not in e:
                err(f"index.json: entry {e.get('path')} missing '{f}'")
        listed[e.get("path")] = e
        if e.get("path") not in actual:
            err(f"index.json: {e.get('path')} does not exist or is invalid")
        elif actual[e["path"]] != e:
            err(f"index.json: entry for {e['path']} differs from the file")
    for p in actual:
        if p not in listed:
            err(f"index.json: missing entry for {p}")
    ids = [e["id"] for e in guides + temps]
    for i in set(ids):
        if ids.count(i) > 1:
            err(f"duplicate id {i}")
    stages = {e["stage"] for e in guides if e["kind"] == "guide"}
    for s in "ABCDEFGHIJK":
        if s not in stages:
            err(f"guides: missing stage {s}")
    counts = {k: sum(1 for e in guides if e["kind"] == k) for k in GUIDE_DIRS.values()}
    print(f"guides={counts['guide']} documents={counts['document']} research={counts['research']} templates={len(temps)} index_entries={len(index)}")
    if errors:
        print(f"{len(errors)} error(s):")
        for e in errors:
            print(" -", e)
        sys.exit(1)
    print("OK")


main()
