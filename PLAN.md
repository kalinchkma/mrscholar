# PLAN: MrScholar, items that need the user
Updated: 2026-12-15 15:55 | Status: IN PROGRESS (AI advisor 2.0). Earlier history is in PLAN-archive.md.

## Goal contract (Usability 3, 2026-12-15 16:25)
GOAL: The advisor flags missing profile/data and says what to add; the Opportunities, Tracker and Guide pages are cleaner and easier; professor finding covers universities worldwide with contact routes, links and publications.
ACCEPTANCE CRITERIA:
1. The advisor computes profile completeness and data coverage. /ask, strategy and SOP responses include a list of gaps; the prompt tells the model to say what is missing. The UI shows a "Improve your results" card with links to Profile/Sources.
2. Opportunities: a professional list (clear cards or rows, sort, filters, result count), multi-select with "Track selected". Tracker: add several at once, plus clear stages and bulk status change.
3. Guide: easy reading (short summary, steps, collapsible detail, search) without losing content.
4. Professors: discovery for any university or country (OpenAlex institutions to authors), enrichment with ORCID public links/emails, a homepage, recent publications, topics, and how-to-reach info; a background job; filters by country, university, topic and has-contact.
5. The Professors UI shows all of that and is usable (search, filters, detail page with contact, links, publications, outreach draft).
6. All suites green and the security review passes.
OUT OF SCOPE: scraping personal social media, paid APIs, guessing emails that are not published, new dependencies.

## Goal contract (Advisor 2.0, DONE in 3edad95)
GOAL: The AI advisor uses the collected data (opportunities, professors, papers) and the user's profile to answer questions with cited records, writes a formatted strategy and an SOP draft, exports them to PDF, and the Advisor UI is improved.
ACCEPTANCE CRITERIA:
1. /advisor/ask retrieves the top-k relevant opportunities, professors and papers (FTS plus best-match by profile), sends them as untrusted context, and returns the answer plus a list of cited sources (type, id, title, url). The UI shows the sources as links to the detail pages.
2. Strategy output is structured markdown (sections: profile summary, target list with deadlines, timeline, documents, risks). The UI renders it formatted with a safe renderer (no raw HTML).
3. SOP writer: draft an SOP from the profile plus a chosen opportunity, university or professor (with length and tone options); the existing review stays.
4. Generated documents (strategy, SOP) are saved (history) and can be exported to PDF (reportlab, user-approved 2026-12-15), .md and .html.
5. Advisor UI enhancement: a chat with history, source chips, a document panel, copy/export buttons; it matches the theme tokens and works on small widths.
6. Full suites green (pytest, vitest, tsc, eslint, ruff, cargo unaffected); the security review passes; the Windows runtime build includes reportlab.
OUT OF SCOPE: tool-calling or agents, web search by the AI, auto-submitting applications, new providers.

## Open items (need the user)
1. Smoke-test the Windows installer on a real Windows PC (app/src-tauri/target/x86_64-pc-windows-msvc/release/bundle/nsis/MrScholar_0.1.0_x64-setup.exe, unsigned).
2. Check and publish the v0.1.0 draft release on GitHub; decide on code signing (Windows/macOS).
3. Look at the platform title bar: the macOS traffic-light position, and window resizing on Linux without decorations.
4. Optional: point the git remote at the renamed repo (git@github.com:kalinchkma/mrscholar.git).
5. cargo audit: no vulnerabilities, 6 "unmaintained" warnings (zbus/zvariant via Tauri on Linux, no fix available).

## RESUME HERE
16:45 Usability 3 DONE. The verifier PASSED: pytest 1304, vitest 381, cargo 29, ruff/tsc/eslint/clippy clean, schema in sync. Security review PASS WITH NOTES; P1 fixed all 3 LOWs. Committed and pushed; the app was restarted.
Follow-ups:
- university_name on ProfessorRead (the UI takes names from a facet capped at 200)
- a Tracker batch-by-ids endpoint
- a PDF Unicode font (waiting on the user)
- raw-body IPC for large downloads
- a per-opportunity .ics export
- a Windows build check of reportlab
- the user sets MRSCHOLAR_OPENALEX_API_KEY
- a back-off-stamped professor counts as "enriched"
## RESUME HERE
16:40 P1 DONE: worldwide OpenAlex discovery, ORCID enrichment, contact routes, sweep job, filters/sort, migration 0011; full pytest 1293 passed, ruff clean. I regenerated the schema.
Running now: P2 frontend (Professors list and detail UI) and the security review of the backend changes.
Next: the verifier on all suites, then commit and push (with the git rm deletions and PLAN.md), restart the app, and report.
Recommend that the user sets MRSCHOLAR_OPENALEX_API_KEY. Without a key the daily budget is tiny and sweeps end "partial". The sweep takes about 9 days to cover all 1249 universities.
## RESUME HERE
16:25 Advisor 2.0 is DONE and committed as 3edad95 (pushed; PDF export confirmed by the user). New goal "Usability 3" (below). Batch 1 running:
- P1 backend: professor coverage and enrichment (the real DB has 338 professors at 12 of 1249 universities, with 0 emails and 0 websites).
- A1: DONE (ai/readiness.py, readiness on /ask, /strategy and /sop-draft, GET /advisor/readiness, ReadinessCard; 48 pytest and 38 vitest pass). I wired onNavigate in App.tsx; tsc is clean. Note: ruff E501/S608 in the P1 files must be fixed by P1.
- U1: DONE (Opportunities rebuilt with bulk track; Tracker with stages, bulk stage/remove and an add dialog; Guide with In short, steps checklist, folding and search; 333 vitest pass). Follow-up: the Tracker reads titles from /opportunities?limit=200, so items beyond that show "Opportunity #id". It needs a batch-by-ids endpoint.
Then P2 frontend: the Professors and ProfessorDetail UI against the P1 API. Then the schema regen, verifier, security review, commit and push, and restart the app.
## Goal contract
GOAL: The AI advisor uses the collected data (opportunities, professors, papers) and the user's profile to answer questions with cited records, writes a formatted strategy and an SOP draft, exports them to PDF, and the Advisor UI is improved.
ACCEPTANCE CRITERIA:
1. /advisor/ask retrieves the top-k relevant opportunities, professors and papers (FTS plus best-match by profile), sends them as untrusted context, and returns the answer plus a list of cited sources (type, id, title, url). The UI shows the sources as links to the detail pages.
2. Strategy output is structured markdown (sections: profile summary, target list with deadlines, timeline, documents, risks). The UI renders it formatted with a safe renderer (no raw HTML).
3. SOP writer: draft an SOP from the profile plus a chosen opportunity, university or professor (with length and tone options); the existing review stays.
4. Generated documents (strategy, SOP) are saved (history) and can be exported to PDF (reportlab, user-approved 2026-12-15), .md and .html.
5. Advisor UI enhancement: a chat with history, source chips, a document panel, copy/export buttons; it matches the theme tokens and works on small widths.
6. Full suites green (pytest, vitest, tsc, eslint, ruff, cargo unaffected); the security review passes; the Windows runtime build includes reportlab.
OUT OF SCOPE: tool-calling or agents, web search by the AI, auto-submitting applications, new providers.

## Open items (need the user)
1. Smoke-test the Windows installer on a real Windows PC (app/src-tauri/target/x86_64-pc-windows-msvc/release/bundle/nsis/MrScholar_0.1.0_x64-setup.exe, unsigned).
2. Check and publish the v0.1.0 draft release on GitHub; decide on code signing (Windows/macOS).
3. Look at the platform title bar: the macOS traffic-light position, and window resizing on Linux without decorations.
4. Optional: point the git remote at the renamed repo (git@github.com:kalinchkma/mrscholar.git).
5. cargo audit: no vulnerabilities, 6 "unmaintained" warnings (zbus/zvariant via Tauri on Linux, no fix available).

## RESUME HERE
16:10 Batch 1 running in parallel, both against the contract /private/tmp/claude-501/s/720991339783/scratchpad/advisor2-contract.md:
- B1 backend: DONE (pytest 1187, ruff clean, reportlab 5.1.3 plus pillow). The Windows runtime picks up dependencies from uv.lock automatically. Note: PDF export uses Helvetica, so non-Latin characters show as '?'.
- S1 security review of the advisor files: PASS WITH NOTES. B1 fixed the two LOW findings (document cap of 200 per kind, https-only source URLs; 42 advisor tests pass). Not fixed: synchronous PDF export takes about 3 s on a 60k body; no CVE audit tool is available. Open question for the user: bundle a Unicode font for PDF.
- F1 frontend: DONE (292 vitest pass). I wired onOpenSource in App.tsx myself; tsc and eslint are clean.
- R1 debugger agent: works out what is broken on the Research page and fixes it (user report 15:55). It must not touch the advisor files. DONE: the Trends job is fixed (it never ran, and growth was compared against a part year). Other tabs could not be checked live.
- R2 frontend agent: Research improvements (trends status and refresh, search papers from a trend, a local papers library, saved searches). It must not touch the advisor files. Regenerate the schema after B1 and R2.
- E1 frontend agent (16:01 user report): export buttons do nothing because the Tauri webview ignores <a download>. Fix: a Rust command save_download writes to Downloads, plus a 'Show in folder' button. No new dependencies. DONE: cargo test 28 pass, clippy clean, vitest pass; it also changed build.rs to declare the command. I changed the notice to show the full saved path. Not yet tested in the real app.
- D1: DONE (screens/opportunity/*, 9 tests). The old DetailSections.tsx and RelatedSections.tsx are now unused; remove them later. Follow-ups: a per-opportunity .ics export; a visual check of both themes.
- R2: DONE (/trends/status, /library/local-papers, the Saved papers and Saved searches tabs; schema regenerated).
- S2 security review (download.rs, research routes): PASS WITH NOTES. I fixed the MEDIUM finding myself: save_download now only accepts csv/ics/zip/bib/ris/pdf/md/html/json/txt, and a partial file is removed on a write error (cargo 29 pass, clippy clean). Still LOW: the 50 MB check runs after JSON deserialisation (faster IPC is a follow-up).
- Theme (user request 16:05): I rewrote the palette in app/src/index.css myself: a soft grey and slate light theme, a slate dark theme instead of near-black. All text pairs meet WCAG AA (checked with a script).
NEXT: the verifier is running the full suites. If they pass, commit and push, restart the app, and report.
