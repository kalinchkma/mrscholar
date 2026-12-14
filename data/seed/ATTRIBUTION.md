# Attribution

The university list in `universities.json` is derived from two open datasets, both released under
CC0 1.0 (public domain dedication). Credit is given as good practice.

## ROR (Research Organization Registry)
- Used for: names, aliases, country, city, website, ROR id.
- Dataset: "ROR Data", version v2.16, published 2026-11-19.
- DOI: 10.5281/zenodo.24378467 (concept DOI 10.5281/zenodo.6347574). Source: https://ror.org
- Licence (Zenodo record 24378467): cc-zero (CC0 1.0).

## CWTS Leiden Ranking Open Edition
- Used for: publication counts and top-10% citation indicators (period 2021-2024, core
  publications, fractional counting) per university and main field, from which tiers are computed.
- Dataset: "CWTS Leiden Ranking Open Edition 2026 - Data", published 2026-11-04.
- DOI: 10.5281/zenodo.23598555. Source: https://open.leidenranking.com
- Licence (Zenodo record 23598555): cc-zero (CC0 1.0).
- Based on the OpenAlex snapshot referenced in the Zenodo record. Centre for Science and
  Technology Studies (CWTS), Leiden University.

Tiers and scores in `universities.json` are our own derivation (see tools/seed_universities/README.md)
and are not an official Leiden Ranking.
