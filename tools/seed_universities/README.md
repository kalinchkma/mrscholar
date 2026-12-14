# Seed university list

Builds `data/seed/universities.json` (+ `ATTRIBUTION.md`) from ROR and the CWTS Leiden Ranking Open Edition
(both CC0 on Zenodo; the build stops if a record's licence is not CC0/CC-BY).

    uv run --python 3.12 --with httpx python tools/seed_universities/build.py
    uv run --python 3.12 --with pytest --with httpx pytest tools/seed_universities

Downloads go to `.cache/` (gitignored). The 5 GB Leiden zip is not downloaded whole: only four small tables are
pulled via HTTP Range requests (the impact table is ~207 MB compressed, takes ~15 min the first time).
Settings are in `config.json` (countries, thresholds, weights); Leiden-to-ROR fixes go in `manual_fixes.csv`
(`leiden_university_id,ror_id,note`); unmatched Leiden rows are listed in `join_misses.txt`.

## Tiering rule
Indicators: latest Leiden period (2021-2024), core publications, fractional counting.
1. Join Leiden to ROR by Leiden's ROR id (manual fix first); fall back to exact normalised name + country.
   Inactive ROR records are replaced by their successor (Adelaide + South Australia merged: the stronger is kept).
2. Keep universities whose ROR country is in `config.json` `countries` and with P >= `min_pubs_overall` (300).
3. Score = 0.8 * percentile(P_top10%, count) + 0.2 * percentile(PP_top10%, share), percentile among candidates.
4. `tier_overall`: best `top_n` (450) = top, next `mid_n` (800) = mid; the rest are excluded (about 1,250 total).
5. `tiers_by_field` (5 Leiden main fields): among included universities with field P >= `min_pubs_field` (150),
   same score within the field; best 30% = top, next 40% = mid, others omitted from that field.

## Record shape
`{ror_id (full URL), name, aliases[], country_code, country, city, website, tier_overall: "top"|"mid",
tiers_by_field: {field_key: "top"|"mid"}, leiden_scores: {overall: {p, p_top_10, pp_top_10, score},
fields: {field_key: {p, p_top_10, pp_top_10, score}}}}`
Field keys: social_sciences_humanities, biomedical_health_sciences, physical_sciences_engineering,
life_earth_sciences, mathematics_computer_science. `website`/`city` may be null.
