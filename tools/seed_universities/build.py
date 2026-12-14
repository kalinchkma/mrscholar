"""Build MrScholar's default university list from open CC0 data.

Sources: ROR data dump (Zenodo) and CWTS Leiden Ranking Open Edition (Zenodo).
Run:  uv run --python 3.12 --with httpx python tools/seed_universities/build.py
Downloaded files are treated as data only and cached in tools/seed_universities/.cache/.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
import time
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
OUT_DIR = HERE.parent.parent / "data" / "seed"
ROR_PREFIX = "https://ror.org/"

FIELD_KEYS = {
    1: "social_sciences_humanities",
    2: "biomedical_health_sciences",
    3: "physical_sciences_engineering",
    4: "life_earth_sciences",
    5: "mathematics_computer_science",
}
OVERALL_ID = 0
LEIDEN_FILES = ["university.tsv", "main_field.tsv", "period.tsv", "university_impact_indicators.tsv"]


# ----------------------------------------------------------------- pure logic

def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def read_tsv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE))


def latest_period(periods: list[dict]) -> int:
    return max(int(p["period_begin_year"]) for p in periods)


def select_indicators(rows, begin_year: int, core: int, fractional: int) -> dict:
    """Return {(university_id, main_field_id): row} for one period/counting scheme."""
    out = {}
    for r in rows:
        if (int(r["period_begin_year"]) == begin_year and int(r["core_pubs_only"]) == core
                and int(r["fractional_counting"]) == fractional):
            out[(r["university_id"], int(r["main_field_id"]))] = r
    return out


def _f(row, key):
    v = row.get(key, "")
    return float(v) if v not in ("", None) else None


def percentile_scores(items: dict, weights: dict) -> dict:
    """items: {id: {metric: value}} -> {id: score in 0..1}.

    score = sum(weight * percentile rank of metric among items); ties share the mean rank.
    """
    n = len(items)
    score = {k: 0.0 for k in items}
    if n == 0:
        return score
    for metric, w in weights.items():
        ordered = sorted(items, key=lambda k: items[k][metric])
        i = 0
        while i < n:
            j = i
            while j + 1 < n and items[ordered[j + 1]][metric] == items[ordered[i]][metric]:
                j += 1
            pct = ((i + j) / 2) / (n - 1) if n > 1 else 1.0
            for k in ordered[i:j + 1]:
                score[k] += w * pct
            i = j + 1
    return score


def rank_tiers(scores: dict, top: int, mid: int) -> dict:
    """Best `top` ids -> 'top', next `mid` -> 'mid', the rest are omitted. Ties broken by id."""
    order = sorted(scores, key=lambda k: (-scores[k], str(k)))
    tiers = {}
    for i, k in enumerate(order[:top + mid]):
        tiers[k] = "top" if i < top else "mid"
    return tiers


def compute_tiers(universities: dict, indicators: dict, cfg: dict) -> dict:
    """universities: {uid: leiden university row}. Returns {uid: result} for included universities.

    Overall: score over all-sciences rows of in-scope universities with P >= min_pubs_overall;
    top = best top_n, mid = next mid_n. Per field: among included universities with
    P >= min_pubs_field, top = best field_top_fraction, mid = next field_mid_fraction.
    """
    weights = cfg["score_weights"]
    countries = set(cfg["countries"])

    def metrics(row):
        p, ptop, pp = _f(row, "p"), _f(row, "p_top_10"), _f(row, "pp_top_10")
        if p is None or ptop is None or pp is None:
            return None
        return {"p": p, "p_top_10": ptop, "pp_top_10": pp}

    cand = {}
    for uid, u in universities.items():
        if u["country_code"] not in countries:
            continue
        row = indicators.get((uid, OVERALL_ID))
        m = metrics(row) if row else None
        if m and m["p"] >= cfg["min_pubs_overall"]:
            cand[uid] = m
    overall_scores = percentile_scores(cand, weights)
    overall = rank_tiers(overall_scores, cfg["top_n"], cfg["mid_n"])

    result = {
        uid: {"tier_overall": t, "tiers_by_field": {}, "leiden_scores": {
            "overall": {**_round(cand[uid]), "score": round(overall_scores[uid], 4)}, "fields": {}}}
        for uid, t in overall.items()
    }
    for fid, fkey in FIELD_KEYS.items():
        fm = {}
        for uid in result:
            row = indicators.get((uid, fid))
            m = metrics(row) if row else None
            if m and m["p"] >= cfg["min_pubs_field"]:
                fm[uid] = m
        fs = percentile_scores(fm, weights)
        n = len(fm)
        ft = rank_tiers(fs, round(n * cfg["field_top_fraction"]), round(n * cfg["field_mid_fraction"]))
        for uid, t in ft.items():
            result[uid]["tiers_by_field"][fkey] = t
        for uid in fm:
            result[uid]["leiden_scores"]["fields"][fkey] = {**_round(fm[uid]), "score": round(fs[uid], 4)}
    return result


def _round(m):
    return {"p": round(m["p"], 1), "p_top_10": round(m["p_top_10"], 1), "pp_top_10": round(m["pp_top_10"], 4)}


def ror_short(rid: str) -> str:
    return rid.replace(ROR_PREFIX, "").strip()


def ror_record_view(rec: dict) -> dict:
    """Flatten a ROR v2 record into what we ship."""
    names = rec.get("names", [])
    display = next((n["value"] for n in names if "ror_display" in n.get("types", [])),
                   names[0]["value"] if names else "")
    aliases, seen = [], {display}
    for n in names:
        if n["value"] not in seen and set(n.get("types", [])) & {"alias", "acronym", "label"}:
            seen.add(n["value"])
            aliases.append(n["value"])
    loc = (rec.get("locations") or [{}])[0].get("geonames_details", {})
    site = next((l["value"] for l in rec.get("links", []) if l.get("type") == "website"), None)
    return {"ror_id": rec["id"], "name": display, "aliases": aliases,
            "country_code": loc.get("country_code"), "country": loc.get("country_name"),
            "city": loc.get("name"), "website": site, "status": rec.get("status"),
            "successor": next((x["id"] for x in rec.get("relationships", []) if x.get("type") == "successor"), None)}


def resolve_active(rid: str, ror_by_id: dict) -> str | None:
    """Return rid if active; follow 'successor' links for merged organisations; else None."""
    for _ in range(4):
        r = ror_by_id.get(rid)
        if r is None:
            return None
        if r["status"] == "active":
            return rid
        rid = r["successor"]
    return None


def join_leiden_to_ror(universities: dict, ror_by_id: dict, manual: dict) -> tuple[dict, list]:
    """Return ({uid: ror_id_url}, [missed leiden rows]).

    Inactive ROR records are replaced by their successor (e.g. merged universities).
    Order: manual fix by Leiden university_id, Leiden's own ROR id, then exact normalised
    name + country match against ROR records.
    """
    by_name = {}
    for rid, r in ror_by_id.items():
        if r["status"] != "active":
            continue
        for nm in [r["name"], *r["aliases"]]:
            by_name.setdefault((norm_name(nm), r["country_code"]), []).append(rid)
    joined, missed = {}, []
    for uid, u in universities.items():
        cands = []
        if uid in manual:
            cands.append(manual[uid])
        if u.get("university_ror_id"):
            cands.append(ROR_PREFIX + u["university_ror_id"])
        rid = next((resolve_active(c, ror_by_id) for c in cands if resolve_active(c, ror_by_id)), None)
        if rid is None:
            for nm in (u.get("university_ror_name"), u.get("university_full_name"), u.get("university")):
                hits = by_name.get((norm_name(nm), u["country_code"]), []) if nm else []
                if len(hits) == 1:
                    rid = hits[0]
                    break
        if rid:
            joined[uid] = rid
        else:
            missed.append(u)
    return joined, missed


def build_records(tiers: dict, joined: dict, ror_by_id: dict, universities: dict) -> list[dict]:
    out = []
    for uid, t in tiers.items():
        rid = joined.get(uid)
        if not rid:
            continue
        r = ror_by_id[rid]
        out.append({
            "ror_id": rid, "name": r["name"], "aliases": r["aliases"],
            "country_code": r["country_code"] or universities[uid]["country_code"],
            "country": r["country"], "city": r["city"], "website": r["website"],
            "tier_overall": t["tier_overall"], "tiers_by_field": t["tiers_by_field"],
            "leiden_scores": t["leiden_scores"],
        })
    best = {}  # two Leiden universities can merge into one ROR record: keep the stronger one
    for r in out:
        cur = best.get(r["ror_id"])
        if cur is None or r["leiden_scores"]["overall"]["score"] > cur["leiden_scores"]["overall"]["score"]:
            best[r["ror_id"]] = r
    out = list(best.values())
    out.sort(key=lambda x: (x["country_code"], -x["leiden_scores"]["overall"]["score"], x["name"]))
    return out


# ------------------------------------------------------------------- network

def _client():
    import httpx
    return httpx.Client(follow_redirects=True, timeout=300, headers={"User-Agent": "mrscholar-seed-build"})


def zenodo_record(client, rec_id: str, accepted: list[str]) -> dict:
    r = client.get(f"https://zenodo.org/api/records/{rec_id}")
    r.raise_for_status()
    d = r.json()
    lic = (d["metadata"].get("license") or {}).get("id", "")
    if lic.lower() not in accepted:
        sys.exit(f"STOP: Zenodo record {rec_id} licence is {lic!r}, not one of {accepted}")
    return d


def download(client, url: str, dest: Path, md5: str | None = None):
    if dest.exists():
        return
    part = dest.with_suffix(dest.suffix + ".part")
    h = hashlib.md5()
    with client.stream("GET", url) as r, open(part, "wb") as f:
        r.raise_for_status()
        for chunk in r.iter_bytes(1 << 20):
            f.write(chunk)
            h.update(chunk)
    if md5 and h.hexdigest() != md5:
        part.unlink()
        sys.exit(f"checksum mismatch for {url}")
    part.rename(dest)


class RangeFile(io.RawIOBase):
    """Read-only seekable file over HTTP Range requests, so we can pull a few members out of a 5 GB zip."""

    def __init__(self, client, url):
        self.c, self.url, self.pos = client, url, 0
        r = client.get(url, headers={"Range": "bytes=0-0"})
        if r.status_code != 206:
            sys.exit("server does not support Range requests")
        self.size = int(r.headers["content-range"].split("/")[1])

    def _get(self, rng):
        for attempt in range(6):
            r = self.c.get(self.url, headers={"Range": rng})
            if r.status_code == 206 or r.status_code == 200:
                return r
            if r.status_code not in (429, 500, 502, 503, 504):
                break
            time.sleep(min(60, 2 ** attempt * 3))
        r.raise_for_status()
        return r

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos

    def seek(self, off, whence=0):
        self.pos = {0: off, 1: self.pos + off, 2: self.size + off}[whence]
        return self.pos

    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        r = self._get(f"bytes={self.pos}-{self.pos + n - 1}")
        b[:len(r.content)] = r.content
        self.pos += len(r.content)
        return len(r.content)


def fetch_leiden(client, rec: dict) -> Path:
    d = CACHE / f"leiden_{rec['id']}"
    d.mkdir(parents=True, exist_ok=True)
    if all((d / n).exists() for n in LEIDEN_FILES):
        return d
    f = rec["files"][0]
    z = zipfile.ZipFile(io.BufferedReader(RangeFile(client, f["links"]["self"]), buffer_size=1 << 20))
    for info in z.infolist():
        name = Path(info.filename).name
        if name in LEIDEN_FILES and not (d / name).exists():
            print(f"  extracting {name} ({info.compress_size / 1e6:.0f} MB compressed)")
            part = d / (name + ".part")
            with z.open(info) as src, open(part, "wb") as dst:
                while chunk := src.read(1 << 20):
                    dst.write(chunk)
            if part.stat().st_size != info.file_size:
                sys.exit(f"incomplete extraction of {name}")
            part.rename(d / name)
    return d


def fetch_ror(client, rec: dict) -> list[dict]:
    f = rec["files"][0]
    zpath = CACHE / f["key"]
    download(client, f["links"]["self"], zpath, f["checksum"].split(":")[-1])
    with zipfile.ZipFile(zpath) as z:
        name = next(n for n in z.namelist() if n.endswith(".json"))
        with z.open(name) as fh:
            return json.load(fh)


# ----------------------------------------------------------------------- main

def load_manual(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {r["leiden_university_id"]: r["ror_id"] for r in csv.DictReader(f)
                if r.get("leiden_university_id") and r.get("ror_id")}


def write_attribution(path: Path, ror_rec: dict, leiden_rec: dict, period: str):
    rm, lm = ror_rec["metadata"], leiden_rec["metadata"]
    path.write_text(f"""# Attribution

The university list in `universities.json` is derived from two open datasets, both released under
CC0 1.0 (public domain dedication). Credit is given as good practice.

## ROR (Research Organization Registry)
- Used for: names, aliases, country, city, website, ROR id.
- Dataset: "{rm['title']}", version {rm.get('version')}, published {rm['publication_date']}.
- DOI: {rm.get('doi')} (concept DOI 10.5281/zenodo.6347574). Source: https://ror.org
- Licence (Zenodo record {ror_rec['id']}): {rm['license']['id']} (CC0 1.0).

## CWTS Leiden Ranking Open Edition
- Used for: publication counts and top-10% citation indicators (period {period}, core
  publications, fractional counting) per university and main field, from which tiers are computed.
- Dataset: "{lm['title']}", published {lm['publication_date']}.
- DOI: {lm.get('doi')}. Source: https://open.leidenranking.com
- Licence (Zenodo record {leiden_rec['id']}): {lm['license']['id']} (CC0 1.0).
- Based on the OpenAlex snapshot referenced in the Zenodo record. Centre for Science and
  Technology Studies (CWTS), Leiden University.

Tiers and scores in `universities.json` are our own derivation (see tools/seed_universities/README.md)
and are not an official Leiden Ranking.
""", encoding="utf-8")


def main():
    cfg = json.loads((HERE / "config.json").read_text())
    CACHE.mkdir(exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with _client() as client:
        ror_rec = zenodo_record(client, cfg["ror_record"], cfg["accepted_licenses"])
        # concept DOI record resolves to the latest version; check that record's licence too
        leiden_rec = zenodo_record(client, cfg["leiden_record"], cfg["accepted_licenses"])
        print("ROR:", ror_rec["metadata"]["title"], ror_rec["metadata"]["license"])
        print("Leiden:", leiden_rec["metadata"]["title"], leiden_rec["metadata"]["license"])
        ldir = fetch_leiden(client, leiden_rec)
        ror_raw = fetch_ror(client, ror_rec)

    universities = {r["university_id"]: r for r in read_tsv((ldir / "university.tsv").read_text(encoding="utf-8"))}
    periods = read_tsv((ldir / "period.tsv").read_text())
    begin = latest_period(periods)
    period = next(p["period"] for p in periods if int(p["period_begin_year"]) == begin)
    with open(ldir / "university_impact_indicators.tsv", newline="", encoding="utf-8") as f:
        indicators = select_indicators(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE),
                                       begin, cfg["core_pubs_only"], cfg["fractional_counting"])
    print(f"Leiden universities: {len(universities)}, period {period}, indicator rows {len(indicators)}")

    ror_by_id = {r["id"]: ror_record_view(r) for r in ror_raw}
    manual = load_manual(HERE / "manual_fixes.csv")
    joined, missed = join_leiden_to_ror(universities, ror_by_id, manual)
    # country filter uses the ROR country (Leiden files e.g. Macao under another code)
    scoped = {u: {**universities[u], "country_code": ror_by_id[r]["country_code"]} for u, r in joined.items()}
    tiers = compute_tiers(scoped, indicators, cfg)
    records = build_records(tiers, joined, ror_by_id, universities)
    print(f"ROR join: {len(joined)}/{len(universities)} joined, {len(missed)} Leiden misses "
          f"(see join_misses.txt; add fixes to manual_fixes.csv)")
    (HERE / "join_misses.txt").write_text("\n".join(
        f"{m['university_id']}\t{m['country_code']}\t{m['university_full_name']}\t{m['university_ror_id']}"
        for m in missed) + "\n")

    (OUT_DIR / "universities.json").write_text(
        json.dumps(records, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    write_attribution(OUT_DIR / "ATTRIBUTION.md", ror_rec, leiden_rec, period)

    print(f"Wrote {len(records)} universities")
    print("per tier:", dict(Counter(r["tier_overall"] for r in records)))
    print("per country:", dict(sorted(Counter(r["country_code"] for r in records).items())))


if __name__ == "__main__":
    main()
