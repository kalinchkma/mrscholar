"""Offline tests for tiering and join logic (tiny fixtures, no network)."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("build", Path(__file__).resolve().parent / "build.py")
assert _spec is not None and _spec.loader is not None
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

CFG = {
    "countries": ["US", "GB"],
    "min_pubs_overall": 100,
    "min_pubs_field": 50,
    "top_n": 1,
    "mid_n": 2,
    "field_top_fraction": 0.5,
    "field_mid_fraction": 0.5,
    "score_weights": {"p_top_10": 0.5, "pp_top_10": 0.5},
}


def uni(uid, cc, ror="", name=None):
    return {"university_id": uid, "country_code": cc, "university_ror_id": ror,
            "university": name or f"U{uid}", "university_full_name": name or f"U{uid}",
            "university_ror_name": name or ""}


def ind(rows):
    """rows: (uid, field, p, p_top_10, pp_top_10)"""
    return {(u, f): {"p": str(p), "p_top_10": str(t), "pp_top_10": str(pp)} for u, f, p, t, pp in rows}


def test_percentile_scores_ties_and_order():
    s = build.percentile_scores({"a": {"m": 1}, "b": {"m": 2}, "c": {"m": 2}}, {"m": 1.0})
    assert s["a"] == 0.0 and s["b"] == s["c"] == 0.75


def test_rank_tiers_bands():
    t = build.rank_tiers({"a": 0.9, "b": 0.8, "c": 0.7, "d": 0.1}, 1, 2)
    assert t == {"a": "top", "b": "mid", "c": "mid"}


def test_overall_tiers_filters_country_and_size():
    unis = {"1": uni("1", "US"), "2": uni("2", "GB"), "3": uni("3", "US"), "4": uni("4", "US"),
            "5": uni("5", "DE"), "6": uni("6", "US")}
    ii = ind([("1", 0, 1000, 200, 0.2), ("2", 0, 800, 100, 0.15), ("3", 0, 500, 40, 0.08),
              ("4", 0, 400, 20, 0.05),   # best-ranked after the 3 bands, excluded
              ("5", 0, 5000, 900, 0.3),  # country not in scope
              ("6", 0, 50, 30, 0.6)])    # below min_pubs_overall
    r = build.compute_tiers(unis, ii, CFG)
    assert {k: v["tier_overall"] for k, v in r.items()} == {"1": "top", "2": "mid", "3": "mid"}


def test_field_tiers_independent_of_overall():
    unis = {"1": uni("1", "US"), "2": uni("2", "US"), "3": uni("3", "US")}
    ii = ind([("1", 0, 1000, 200, 0.2), ("2", 0, 900, 150, 0.15), ("3", 0, 800, 100, 0.1),
              # field 5: uni 3 is the strongest; uni 1 has too few papers to be rated
              ("1", 5, 10, 5, 0.5), ("2", 5, 200, 20, 0.1), ("3", 5, 300, 90, 0.3)])
    r = build.compute_tiers(unis, ii, CFG)
    assert r["1"]["tier_overall"] == "top"
    f = "mathematics_computer_science"
    assert f not in r["1"]["tiers_by_field"]
    assert r["3"]["tiers_by_field"][f] == "top"
    assert r["2"]["tiers_by_field"][f] == "mid"


def test_select_indicators_filters_period_and_counting():
    base = {"university_id": "1", "main_field_id": "0"}
    rows = [
        {**base, "period_begin_year": "2021", "core_pubs_only": "1", "fractional_counting": "1", "p": "a"},
        {**base, "period_begin_year": "2021", "core_pubs_only": "1", "fractional_counting": "0", "p": "b"},
        {**base, "period_begin_year": "2020", "core_pubs_only": "1", "fractional_counting": "1", "p": "c"},
    ]
    assert build.select_indicators(rows, 2021, 1, 1)[("1", 0)]["p"] == "a"
    assert len(build.select_indicators(rows, 2021, 1, 1)) == 1


def ror_rec(rid, name, cc, aliases=()):
    names = [{"value": name, "types": ["ror_display", "label"]}]
    names += [{"value": a, "types": ["alias"]} for a in aliases]
    return {"id": build.ROR_PREFIX + rid, "status": "active", "names": names, "links": [{"type": "website", "value": "https://x.edu"}],
            "locations": [{"geonames_details": {"country_code": cc, "country_name": "C", "name": "City"}}]}


def test_ror_record_view():
    v = build.ror_record_view(ror_rec("abc", "Univ A", "US", ["UA", "Univ A"]))
    assert v["name"] == "Univ A" and v["aliases"] == ["UA"] and v["website"] == "https://x.edu"
    assert v["country_code"] == "US" and v["city"] == "City"


def test_join_by_id_manual_and_name():
    rors = {r["id"]: build.ror_record_view(r) for r in [
        ror_rec("aaa", "Alpha University", "US"), ror_rec("bbb", "Beta Universität", "GB"),
        ror_rec("ccc", "Gamma University", "US"), ror_rec("ddd", "Gamma University", "US")]}
    unis = {
        "1": uni("1", "US", "aaa"),                          # direct id
        "2": uni("2", "GB", "zzz", "Beta Universitat"),      # bad id, name match (accent-insensitive)
        "3": uni("3", "US", "", "Gamma University"),         # ambiguous name -> miss
        "4": uni("4", "US", "", "Nowhere College"),          # miss
        "5": uni("5", "US", "", "Nowhere College"),          # manual fix
    }
    joined, missed = build.join_leiden_to_ror(unis, rors, {"5": build.ROR_PREFIX + "ddd"})
    assert joined == {"1": build.ROR_PREFIX + "aaa", "2": build.ROR_PREFIX + "bbb", "5": build.ROR_PREFIX + "ddd"}
    assert sorted(m["university_id"] for m in missed) == ["3", "4"]


def test_build_records_skips_unjoined():
    rors = {build.ROR_PREFIX + "aaa": build.ror_record_view(ror_rec("aaa", "Alpha", "US"))}
    unis = {"1": uni("1", "US"), "2": uni("2", "US")}
    tiers = {u: {"tier_overall": "top", "tiers_by_field": {}, "leiden_scores": {"overall": {"score": 1}}} for u in unis}
    recs = build.build_records(tiers, {"1": build.ROR_PREFIX + "aaa"}, rors, unis)
    assert [r["name"] for r in recs] == ["Alpha"]


def test_join_follows_successor_of_inactive():
    old = ror_rec("old", "Old Univ", "AU")
    old["status"] = "inactive"
    old["relationships"] = [{"type": "successor", "id": build.ROR_PREFIX + "new"}]
    rors = {r["id"]: build.ror_record_view(r) for r in [old, ror_rec("new", "New Univ", "AU")]}
    joined, missed = build.join_leiden_to_ror({"1": uni("1", "AU", "old")}, rors, {})
    assert joined == {"1": build.ROR_PREFIX + "new"} and not missed
