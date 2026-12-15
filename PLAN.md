# PLAN: MrScholar, items that need the user
Updated: 2026-12-15 15:55 | Status: IN PROGRESS (AI advisor 2.0). Earlier history is in PLAN-archive.md.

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
