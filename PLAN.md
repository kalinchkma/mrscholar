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
16:12 Batch 8: 8W (window/titlebar/logo), 8G (Guide), 8B (backend: 854 pytest, multi-value filters, /vocab/options, /facets/*, /universities/search, /targets/universities/preview, interest-profile funding_types + migration 0006) all DONE, uncommitted.
Planner added app/src/lib/choices.ts(+test: buildQuery, facetOptions, enumOptions) and removed duplicate sidebar Logo in App.tsx.
Security review of backend+shell: PASS (1 pre-existing LOW: opener allow-list any http(s) URL). 8F1, 8F2, 8F3 DONE (181 vitest; planner switched remaining gold buttons). Batch verifier RUNNING.
Next: batch verifier (backend pytest/ruff/openapi; app tsc/lint/vitest/build; cargo clippy/test) + security-reviewer (new endpoints api/multi.py, facets.py, universities search, targets preview, migration 0006, window capabilities) -> commit -> clean run-head scratch copies, checkout new commit, relaunch.
Prior commits: d017a0e batch 7, 29557ac retheme. Open: backup restore LOW, window centring check, feeds "Failed" on Home, Sources Built-in badge, nationalities multi (follow-up), normalise stored country/fields.
