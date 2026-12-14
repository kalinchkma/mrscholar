# PLAN: MrScholar, a scholarship and research opportunity hunter
Updated: 2026-12-14 15:20 | Status: IN PROGRESS (batch 6 backend automation)
<!-- 15:20 COMMITTED c7bfeda batch 5 (634 pytest, security PASS WITH NOTES). Batch 6 started: 6DB database agent running (migration 0005: Source.category/origin/university_id/confidence/etag/last_modified/last_checked_at, discovery_runs, trend_topics, sources list ?category=&origin= filters). Next: 6A/6B/6C in parallel per RESUME HERE plan. Figma agent still running; app still running (bx02u9ryb). -->
<!-- 15:25 6DB DONE (652 pytest; reused sources.last_checked; origin default callable, auto code passes origin="auto"). 6A discovery, 6B feeds, 6C professors/trends/security LOWs running in parallel. After them: planner wires routers (api/discovery.py, api/trends.py) in api/__init__.py, scheduler jobs (weekly university discovery, daily feeds, professors, trends), pdfstore sweep at startup, then verifier + security, commit. -->
<!-- 15:30 6A DONE (675 pytest). Wire: app.include_router(mrscholar_backend.api.discovery.router); weekly `run_university_discovery(engine, university_ids=None, limit=10)` from mrscholar_backend.collect.discovery. OPEN: targets read AppSetting 'target_university_ids' then universities with Applications -> check where onboarding stores targets; fetcher follows off-domain redirects before discard; .xml.gz needs fetcher content-type change. Waiting 6B, 6C. -->
<!-- 15:35 FIGMA DONE: https://www.figma.com/design/kRhG3uBMms4ZjhRXLXq6eI (11 frames: 8 dark + light Home/Onboarding/Settings; tokens Theme Dark/Light; accent #FF5CA8 dark / #B3125F light). Sent to user; WAIT for user approval/changes before any UI code. Gaps: no light component board, placeholder icons, Guide/AI Advisor/Profile screens not designed. -->
<!-- 15:40 6C DONE (734 pytest). Wire: api.trends.router; research.trends.make_client(max_requests=None, mailto=AppSetting openalex_mailto, cache_dir=data_dir/cache/openalex); compute_trends(engine, field_ids, years, client=); research.professor_discovery.run_professor_discovery(engine, client=); research.pdfstore.sweep_incoming(data_dir) at startup. MAX_UPLOAD_BYTES raised to 1 GiB for backups with PDFs (tell user). Edited export/backup.py out of scope (ok). Waiting 6B feeds. -->
<!-- 15:45 USER: pink not good -> educational/professional palette (navy + scholarly blue + academic gold suggested), logo (Logo component), real sidebar line icons. Figma agent resumed on same file. Still no UI code until user approves. -->
<!-- 15:50 6B DONE (SEDIA via public key "SEDIA", Grants.gov keyed, EURAXESS; NIH + jobs.ac.uk skipped: ToS forbids reproduction, no RSS). Wiring DONE 773 pytest: jobs feeds-daily, universities-weekly, professors-daily, trends-weekly. Removed Bash(python3 -I -) from .claude/settings.local.json at user request. Figma v2 (navy/blue/gold, logo, icons) sent to user, awaiting approval; screenshots not visually checked. Verifier + security running -> commit batch 6 on pass. OPEN: no storage of user-selected target universities (need onboarding UI "target universities" -> AppSetting target_university_ids); Grants.gov schema unverified live. -->
<!-- 15:55 USER APPROVED FIGMA v2 (kRhG3uBMms4ZjhRXLXq6eI): "build with this, fully functional and automated, defaults enough, manual optional". BATCH 7 PLAN: after batch 6 commit -> 7B backend contract: vocab endpoint (fields/topics/countries/funding), target universities API (AppSetting target_university_ids; auto-suggest from countries+fields when empty), "bootstrap" on onboarding complete (kick feeds/professors/trends/universities runs now), automation status summary. Then parallel frontend: 7F1 theme tokens+toggle+logo+icons+shell; 7F2 onboarding redesign; 7F3 sources/research/home pages; 7R Rust keychain core_api_key+grants_api_key env. Explore agent mapping frontend now. -->
<!-- 16:00 Batch 6 security PASS WITH NOTES (LOWs: discovery off-domain redirect followed before discard -> add in_domain hop check; restore leaves staged PDFs on DB swap failure; feeds POST skip robots -> doc comment). Waiting verifier -> commit.
BATCH 7 detailed (frontend map: no router lib, App.tsx NAV+Shell; tokens CSS vars --c-* in index.css with .dark; components/ui.tsx; no icon lib -> hand SVG icons, no new deps; onboarding = comma TextFields; types hand-written lib/types.ts; secrets.rs:5 ALLOWED_NAMES, backend.rs:153 child_env; settings API /settings/{key} rejects secret-like keys):
 7B backend: GET /vocab (OpenAlex fields+subfields static, countries ISO, funding types, opportunity types), GET/PUT /targets/universities (AppSetting target_university_ids; suggest top-ranked in profile countries/fields when empty), POST /automation/bootstrap (run feeds/professors/trends/universities now in background), GET /automation/status (latest DiscoveryRun per kind + counts), + security LOWs above.
 7R Rust: ALLOWED_NAMES + core_api_key, grants_api_key; child_env passes MRSCHOLAR_CORE_API_KEY, MRSCHOLAR_GRANTS_API_KEY.
 7F1 theme/shell first: index.css tokens from Figma v2, theme toggle, Logo + icons.tsx, sidebar, ui.tsx restyle + MultiSelect component.
 then parallel 7F2 onboarding (+targets step, bootstrap on finish), 7F3 Home status+Sources+Settings keys, 7F4 Research source/author/PDF/trends. -->




## Goal contract
GOAL: A cross-platform desktop app (Tauri + Rust shell, Python backend, SQLite) that collects scholarship,
funded-program and research opportunities and a professor directory from top and
mid-ranked universities every day, guides the user through the whole application
process, and helps write and track personalised emails to professors.

ACCEPTANCE CRITERIA (MVP = all P0 items in FEATURES.md):
1. `python -m mrscholar.collect` fetches all enabled sources and stores opportunities in SQLite; re-running it on unchanged pages adds no duplicates.
2. At least 15 official sources (government schemes + universities) parse correctly; each has a test with a saved sample page.
3. The app lists, searches and filters opportunities (country, degree, field, funding, deadline, free/paid fee) and shows "Closing soon", "New this week" and "Free to apply".
4. Each opportunity page shows the official link, last-checked date, step-by-step plan with dates, document checklist and fee/waiver info.
5. First-run onboarding asks opportunity type, field (CS, medical, robotics, etc.), topics, funding, countries; the feed and filters default to these answers. Application tracker and user profile work, stored locally; secrets go to the OS keychain.
6. Installers for Windows, macOS and Linux build in GitHub Actions and launch; the app updates its data in the background and from the daily data pack.
7. CSV export and .ics deadline export work.
9. Application guide covers stages A-K (FEATURES.md section 5) with checklists and templates.
10. Professor directory for chosen universities/fields shows research topics, recent papers, "accepting students" label with evidence; a personalised email draft can be generated per professor and outreach is tracked with follow-up dates.
8. `pytest` passes; `ruff` passes.

OUT OF SCOPE (for MVP): mobile app, hosted web version, multi-user accounts, payments, writing SOPs for the user, bulk/automatic emailing of professors, scraping sites whose terms forbid it.

## Proposed architecture
```
sources (registry in DB)
   -> fetchers (RSS / API / HTML, polite, cached)
   -> change detection (page hash)
   -> extractors (per-source parser, optional LLM fallback)
   -> normaliser (dates, money, countries, degree levels) + de-dup
   -> SQLite (opportunities, sources, universities, deadlines, webinars,
              research_topics, professors, papers, accepting_signals,
              outreach_emails, templates, applications, profile, run_log)
   -> desktop UI (search, dashboard, guides, tracker, professors)
   -> notifier (Telegram / email digest)
Daily: in-app scheduler (while running) + GitHub Actions data pack that the app downloads
```

Proposed stack (desktop app; to confirm, then record in `.claude/stack.md`):
```
+--------------------------- Tauri 2 desktop app ---------------------------+
|  UI: TypeScript + React (or Svelte) + Tailwind, built with Vite (Node.js)  |
|        |  HTTP on 127.0.0.1 + session token                                |
|  Rust core (thin): window, tray, notifications, keychain, auto-update,     |
|                    starts/stops the Python sidecar, file dialogs            |
|        |                                                                    |
|  Python sidecar (FastAPI): collectors, parsers, AI, professor finder,      |
|                    email drafts, scheduler (APScheduler) -> SQLite        |
+----------------------------------------------------------------------------+
GitHub Actions: daily public data pack (opportunities + professors) + release builds
```
- **Tauri 2 + Rust**: small installers, native tray/notifications/keychain/updater on Win, macOS, Linux.
- **Node.js only as frontend tooling** (Vite, npm), not as a second backend. Python already does the backend and the AI; a Node backend would add a third runtime and duplicate logic.
- **Python 3.12 sidecar**: FastAPI, `httpx`, `selectolax`/BeautifulSoup, `feedparser`, `pydantic`, `SQLModel`/SQLite, APScheduler; AI through a provider interface (Ollama local, or a cloud API key). Packaged into a single binary with PyInstaller (or Nuitka) per OS and shipped as a Tauri sidecar.
- Charts: a JS chart library in the UI for the dashboard.
- Tests: `pytest` + `ruff` (Python), `vitest` + `eslint` (UI), `cargo clippy`/`cargo test` (Rust).
- Known costs: Python sidecar adds roughly 40-100 MB to the installer; macOS/Windows code signing costs money (unsigned builds work but show a warning); Playwright browsers are too large to bundle, so JS-heavy pages are an optional add-on.

## Tasks (phases)
| # | Task | Agent | Depends on | Status |
|---|------|-------|-----------|--------|
| 0 | DONE: git init, uv + Python 3.12, research. Confirm stack (research current Tauri 2 sidecar + PyInstaller setup), write `.claude/stack.md`, `git init`, monorepo skeleton (`app/` Tauri+UI, `backend/` Python), lint/test tooling | researcher, devops | user answers | TODO |
| 0b | Walking skeleton: Tauri window starts Python sidecar, UI calls `/health` with token, SQLite created in app-data; runs on dev machine | devops, backend | 0 | DONE (macOS arm64), verifier PASS after gitignore fix |
| 1 | DB schema + models (all tables above) | database | 0b | TODO |
| 2 | Fetch layer: source registry, polite fetcher, cache, change detection | backend | 1 | TODO |
| 3 | First 15 source parsers + sample-page tests | backend, tester | 2 | TODO |
| 4 | Normaliser, de-dup; seed university list (~1,000-1,500, ROR + OpenAlex/Leiden, tiers per field); default source discovery per university; custom-source add/test UI backend | backend | 1 | TODO |
| 5 | Desktop UI MVP: onboarding (interests), search/filters, detail page, guides, checklist, tracker, profile, login, exports | frontend | 1 | TODO |
| 5b | Professor directory: OpenAlex/ORCID import, lab-page signals, accepting label | backend | 2, 4 | TODO |
| 5c | Email templates, personalised drafts, outreach tracker, application guide content (A-K) | frontend, worker | 1 | TODO |
| 6 | Background scheduler in sidecar; installers for Win/macOS/Linux via GitHub Actions; daily public data pack job | devops | 3, 5, 5b | TODO |
| 6b | Rust shell features: tray, notifications, keychain, backup/restore | frontend, backend | 0b | TODO |
| 7 | Verify MVP on all 3 OS + security review (localhost API token, fetcher, user input, keychain) | verifier, security-reviewer | 6 | TODO |
| 8b | Research paper assistant (FEATURES section 13): paper search + similar papers, library, citations, reference checker, similarity check; AI parts later | backend, frontend | 1 | TODO |
| 8 | P1: AI Advisor tab (provider interface, demand/trend analysis, strategy, writing help), fit score, dashboard, webinars, digests, OpenAlex research topics, supervisor finder, SOP review | various | 7 | TODO |

## Decisions
- 2026-12-14: Added research paper assistant (FEATURES section 13). AI writing help is optional, cites only real library papers, and every reference is verified.
- 2026-12-14: User approved first commit (incl. PLAN.md in git) and asked to build everything.
- 2026-12-14: Data collection in Python (httpx, selectolax/BeautifulSoup, feedparser, trafilatura, dateparser, pyalex; Playwright optional). Default university list from open data (ROR, OpenAlex, open Leiden Ranking); commercial rankings linked only. Users can add custom sources.
- 2026-12-14: Desktop app: Tauri 2 + Rust shell, React + TypeScript UI, Node.js only for build tooling, Python FastAPI sidecar, SQLite. Recorded in `.claude/stack.md`.
- 2026-12-14: Web version later, from the same backend; desktop first.
- 2026-12-14: AI optional. MVP = data collection + rule-based Guide tab. AI Advisor tab (Ollama or cloud key) comes after data collection works (FEATURES.md section 12).
- Prefer official sources and open APIs; respect robots.txt and site terms.
- Every record keeps its source URL and last-checked date; the app always points to the official page.

## Open issues (questions for the user)
- Windows/Linux builds not tried yet (task 6). Normal-quit tree kill not observed (force-kill path verified). Placeholder icons.
1. Nationality / country you apply from (eligibility differs a lot).
2. Notifications: Telegram, email, or none for now?

## RESUME HERE
16:40 7F2 DONE (147 vitest). Follow-ups 7G after wave: backend GET /targets/universities?countries=&fields= for preview before save + /universities?q= server search; interest profile funding_types list field (currently mapped to single funding_need); then wire in Onboarding/TargetUniversities.
16:35 7S DONE (shadcn in components/ui, deps radix-ui 1.8.4, cva 0.7.1, clsx 2.1.1, tailwind-merge 3.7.3, lucide-react 1.91.0, tw-animate-css 1.4.0, cmdk 1.1.1; naming: muted=text colour, accent=navy). Running parallel: 7F2 Onboarding+Profile+lib/vocab, 7F3 Home+Sources+Settings+lib/automation (secrets UI SECURITY yes), 7F5 restyle other screens. Then: verifier + security-reviewer on batch 7 (backend 7B + Rust 7R + frontend secrets) -> commit -> restart app in run-head for user.
16:30 7B DONE (805 pytest). Shapes: GET /vocab {fields[{id,name,subfields[{id,name}]}],countries[{code,name}],funding_types,opportunity_types}; GET/PUT /targets/universities {ids,universities[{id,name,country,city,tier}],auto}; POST /automation/bootstrap 202 {started,skipped}; GET /automation/status {kinds{feeds|universities|professors|trends:{last_started,last_finished,status,found,added,error_type}},counts{opportunities,sources_auto,professors,trend_topics},running}. First-start bootstrap ~8s (MRSCHOLAR_AUTO_BOOTSTRAP=0 disables). Vocab is vocab_data.py. Waiting 7S then launch 7F2+7F3+7F5.
16:25 USER 15:35: use shadcn/ui (approved; recorded in .claude/stack.md). 7F4 Research DONE (131 vitest; backend source is single-value, no h-index). 7S shadcn adoption running (components/ui/, ui.tsx wrappers, MultiSelect on Command, lucide sidebar, theme event). After 7S + 7B: 7F2 onboarding, 7F3 Home/Sources/Settings, 7F5 restyle remaining screens with shadcn (Opportunities, Detail, Tracker, Guide, Professors, Outreach, Profile, Research*). App running for user: bg bwwaguy5v from run-head (031e10f + 7F1 files).
16:20 7R DONE (cargo 15 pass; I rustfmt-ed secrets.rs/backend.rs; build.rs fmt diff pre-existing, untouched). 7F1 DONE (122 vitest; MultiSelect, icons, Logo, tokens; note: Settings theme select does not sync sidebar toggle -> 7F3 fix via theme event). 7F4 Research running. Waiting 7B -> then 7F2 onboarding + 7F3 Home/Sources/Settings (new types in own files, not lib/types.ts).
16:10 Batch 6 verifier PASS, committed 031e10f. Batch 7 running: 7B backend (vocab/targets/bootstrap/status/security LOWs), 7R Rust keychain names, 7F1 theme+shell+MultiSelect (parallel, disjoint files). Next: when 7B+7F1 done -> 7F2 onboarding, 7F3 Home/Sources/Settings, 7F4 Research in parallel; then verifier+security+commit.
15:14 GIL research: NOT YET (I/O-bound, lxml/selectolax/regex unconfirmed GIL-free, PyInstaller 3.14t undocumented) -> told user, keep 3.12 unless user says otherwise.
BATCH 6 PLAN (automation, backend only; frontend waits for Figma approval). Start after batch 5 verifier PASS + commit.
 6DB database: migration 0005 + models: Source.kind/type values (official_body, university_page, job_board, funding_api, professor_lab, paper_source), Source.origin (builtin|auto|manual), discovery fields (etag, last_modified, last_checked, confidence), trend cache table; sources list API accepts multiple types (?type=a&type=b).
 then parallel: 6A auto source discovery per target university (ROR links -> robots -> sitemap(index) -> keyword filter multilingual -> path probes -> page validation signals -> save auto source; weekly; ETag; 1 req/3s/domain; via SSRF guard) files collect/discovery/*.
 6B feed connectors: EU F&T search API (keyless), NIH RePORTER (1 req/s), Grants.gov Simpler (optional key env MRSCHOLAR_GRANTS_API_KEY popped), Euraxess /jobs + sitemap JSON-LD (no '?' URLs per robots), jobs.ac.uk RSS (check robots/ToS live first) files collect/feeds/*.
 6C automation: scheduler jobs auto professor discovery for target universities x fields within OpenAlex budget (keyless $0.10/day -> recommend free key), trends endpoint (OpenAlex group_by primary_topic.id per year, growth), plus security LOWs (tmp sweep, PDF lock, IP fallback, PDFs in backup). Planner wires scheduler registration.
 Then verifier + security, commit. Tell user: free OpenAlex key strongly recommended (keyless budget tiny); Grants.gov optional key.
15:10 Batch 5 security PASS WITH NOTES (auth global middleware confirmed). LOWs for batch 6: sweep papers/.incoming-*.tmp at startup + threadpool writes (pdfstore.py:57, papers.py:786); lock PDF mutations (papers.py:676 _release_file race); download fallback to other validated IPs (download.py:46); PDFs not in backup zip; allow re-validated redirects. Waiting verifier -> commit batch 5.
15:08 USER 15:01: (a) GIL -> researcher checking 3.14t, report before changing; (b) Figma design FIRST (dark+light pink/black, toggle), user reviews then says what to build -> general-purpose agent building Figma file; NO UI code until user approves design; (c) onboarding Fields/Topics/Countries multi-select dropdown known values + custom, funding multi-select; (d) Sources multi-select types; (e) AUTOMATE discovery of sources/opportunities/professors/trends, keep manual input -> researcher vetting feeds/APIs, then backend batch 6 (after batch 5 commit). npm notification pinned 2.4.0 (user approved; vitest 117). Batch 5 backend DONE (633 pytest) -> verifier + security running; commit when pass. Open from A: PDFs not in backup zip; redirects refused for OA PDFs. Frontend C for batch-5 features waits for Figma approval.
14:57 App running for user from clean worktree scratchpad/run-head (b5b0891), bg task bx02u9ryb, backend ready, window off-screen (hidden to tray?). Tauri warns notification crate 2.4.0 vs npm 2.8.1 mismatch (ask user to align). Agent A resumed via SendMessage after 40-turn limit; then C frontend, verifier, security, commit.
14:46 COMMITTED b5b0891 batch 4. USER 14:44: work autonomously, commit each batch after verifier+security pass, ask only when necessary (local commits only, never push). Batch 5 running: A backend paper sources arXiv/S2/CORE + author search + OA PDF download/import (research/, api/papers.py, models, migration 0004, schema regen); B devops pin actions to SHAs + audits (npm/pip-audit/cargo-audit if installed). After A: C frontend UI for sources/author/PDF + Rust keychain allow-list core_api_key + env MRSCHOLAR_CORE_API_KEY. Then verifier+security, commit. Later: AI Advisor (provider design), real-window run check.
14:40 Batch 4 DONE: log leak fixed (httpx WARNING, RedactFilter, planner added RedactFormatter for tracebacks; tests fail without fixes). Security re-review PASS WITH NOTES (HIGH closed). 513 pytest, ruff clean; verifier PASS earlier (vitest 117, cargo 14). NOW: ask user to commit batch 4. Next: paper sources (arXiv/S2/CORE, author search, PDF), AI Advisor tab, release checks.
14:37 Batch 4 built (A key+alerts, B Sources; planner wired nav; vitest 117). Security BLOCK HIGH: api_key in httpx INFO logs -> agent A fixing (__main__.py log levels + redact filter + env pop + tests). Verifier running. After fix: security re-review, ask commit.
14:33 Batch 4 running: agent A (OpenAlex key in Settings via keychain -> sidecar env MRSCHOLAR_OPENALEX_API_KEY; deadline alerts lib/deadlineAlerts.ts; files Settings.tsx, App.tsx, backend.rs, openalex.py), agent B (new Sources screen: screens/Sources.tsx, lib/sources.ts; planner wires nav in App.tsx after A). Then verifier + security review (key handling), ask commit.
14:31 COMMITTED 88108de add-ons (user approved). 14:26 Tauri add-ons DONE + hardened (secret_is_set only, app commands gated by capabilities; workflows install libdbus-1-dev). Verifier PASS, security PASS WITH NOTES (LOWs fixed/accepted). Re-checked: clippy clean, cargo 12, vitest 83, build+lint ok. NOW: ask user to commit add-ons. Not run in real window. Next: API-key field in Settings, deadline notifications, custom-source UI, paper sources/PDF, AI tab.
14:22 COMMITTED cf728fe batch 3 (user approved). User approved 4 add-ons (opener, notification, tray-icon feature, keyring crate; recorded in stack.md). NOW: frontend agent building add-ons (app/src-tauri + app/src). Then verifier + security-reviewer (keychain commands, capabilities), ask commit.
14:25 gate fix + regression test DONE (test now fails without fix, passes with it; 503 pytest, ruff clean). NOW: ask user to commit batch 3; still waiting on approval of 4 Tauri plugins.
2026-12-14 13:10: T1 DONE (271 pytest pass, ruff clean, 40 API paths, schema in app/src/lib/api-schema.json). Content DONE (validate.py OK; spot-check 4 URLs: cscuk.fcdo.gov.uk, fulbrightprogram.org, studyinaustralia.gov.au, equator-network.org). Seed still running.
Batch 2 launched: T2 collection engine (backend collect/ + deps from stack.md), T3 UI shell (app/src, no new deps). After seed reports: loaders+professor directory (backend), then verifier, then commit (user said "build all", commit at batch ends).
T2 collect DONE (352 pytest, ruff ok, 18 official sources live-ok; missing: Chevening, DAAD, Australia Awards, Euraxess 403, si.se/ox robots 403). Follow-ups: DNS-rebinding (no IP pinning), default sources not linked to university_id.
T4 professor backend DONE (382 pytest; live ETH ML: 8 profs/35 papers, rerun 0 new). Open: OpenAlex key setting name (validator blocks "api_key"); no position guess.
T6 content loader DONE (390 pytest; hook load_university_seed(engine) in content.py is empty -> fill when seed reports; 3 tests had data changed for built-in baseline: verifier to confirm no loosening).
Seed DONE: data/seed/universities.json 1,249 (top 450 / mid 799), ROR+Leiden 2026 both cc-zero confirmed; 9 tests. CN 363 (29%) > US 222: ask user about per-country cap (config.json top_n/mid_n).
USER DECISION 13:47: keep all universities as ranked (no country cap); users filter by interest.
T5 Professors UI DONE (vitest 42). T6b seed loader DONE (393 pytest; 41ms load; conftest autouse empty seed dir for tests).
Verifier PASS (all suites). Security BLOCK: HIGH robots.txt ReDoS; MEDIUM DNS rebinding; LOW NAT64, trust_env, ror_id filter. Plus 10 suppression comments violate user rule.
13:58 COMMITTED 0440fc0 (user approved). 14:14 all batch-3 fixes DONE (502 pytest, ruff clean). NOW: security re-review (reviewer agent) + verifier batch 3 running. Then ask user to commit batch 3. Still waiting on user: approve 4 Tauri plugins. 14:13 frontend Research+exports+backup UI DONE (vitest 54, build/lint ok, curl-checked); follow-up sent: reload after restore + 503 msg. Datapack split + filename check DONE. 14:12 security batch 3 PASS WITH NOTES: MEDIUM bibtex accent ReDoS (papers agent fixing), LOW restore trigger/column validation + swap race (exports agent fixing, may touch app.py/scheduler), LOW datapack job split (devops fixing), LOW refcheck fan-out (accepted, note to user). Frontend agent still running. After fixes: security re-review on fixes, verifier, ask commit. 14:09 batch 3 backend ALL DONE (A exports/backup, B CI+datapack [actionlint not available], C papers PARTIAL: no arXiv/S2/CORE/PDF). Planner fixed test_migrations (derive version) + registered routers; 495 pytest, ruff clean; api-schema regenerated. NOW: frontend agent (Research screens, export/backup buttons) + security-reviewer batch 3 running. Then verifier, ask commit. 14:02 A DONE (30 tests), routers registered by planner; test_migrations rollback test failing mid-C (recheck after C). Batch 3 running: A exports+backup (api/exports.py, api/backup.py), C paper assistant backend (research/, api/papers.py, owns models/migrations), B devops workflows (.github/**, scripts/build_datapack.py). Planner registers routers in api/__init__.py after A and C. Then: UI for exports/backup/papers (frontend), verifier + security-reviewer, ask commit. Pending user question: approve Tauri plugins (opener, notification, tray, keychain) as new deps.
13:53 fixes DONE (414 pytest, ruff clean, live collector 18/18 ok with pinning). Security re-review PASS (notes: only addresses[0] tried; dependency audit still not run). NOW: asking user to approve commit of batches 1-2. studyinaustralia URL unverified (network).
OLD: fixes running (collector agent: robots/guard/fetcher pinning; professor agent: suppressions, openalex trust_env, ror_id). Then re-run security-reviewer on the fix + verifier quick rerun, recheck studyinaustralia URL, run a dependency audit if available, then ask user to commit. Next: Professors UI tab + seed loader; then verifier + security-reviewer on all batches; then ask user to commit.
T3 UI DONE (build/lint/vitest 32 pass; curl-checked vs seeded backend). I added server.fs.allow ../content in vite.config.ts. T3 follow-ups: opener plugin for external links (new dep -> ask user, with tray batch); tracker title lookup >200; plan offsets in lib/plan.ts are heuristic.
T1 notes: collector must truncate long fields (title<=500); free_to_apply needs fee=0 explicitly; created_at not DB default.
Earlier: Committed 9f3261a (skeleton). Batch 1 running in parallel:
- T1 backend: full schema + migrations + core CRUD/search API + api-schema.json + seed_dev (backend/**)
- T-content worker: guides A-K, document/research guides, email templates in content/** + validator
- T-seed worker: ROR + Leiden pipeline -> data/seed/universities.json (tools/seed_universities/**, data/seed/**)
Next batch after T1: collection engine (backend collect/), UI shell + onboarding + opportunities + tracker (frontend app/src), content+seed loaders/API (backend), professor directory (OpenAlex). Then: paper assistant, exports, tray/notifications/keychain, CI release builds + daily data pack, AI Advisor.
