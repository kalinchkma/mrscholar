# MrScholar

MrScholar is a free, open-source desktop app (Windows, macOS, Linux) that finds
scholarships, funded research positions and professors that match your interests.
It keeps the data current every day and guides you through the whole application
process, from choosing programs to visa and pre-departure.

All your data stays on your computer: profile, applications, documents and
professor emails are kept in a local SQLite file. AI is optional; the app works
fully with AI turned off.

## What it does

- **Collects opportunities** from official scholarship programs, university pages,
  RSS feeds and open APIs (OpenAlex, EURAXESS), plus manual add by URL or text.
- **Cleans the data**: rules and optional AI extract deadlines, funding, eligibility,
  fees and documents. It shows the source sentence for every field and de-duplicates.
- **Keeps it fresh**: scheduled runs, change detection, expiry archiving and a
  daily public data pack built by GitHub Actions.
- **Finds and scores opportunities**: search and filters, "free to apply" view,
  closing soon, fit score against your profile, export to CSV and calendar (.ics).
- **Guides the application**: stage-by-stage guide (A to K), per-opportunity
  checklists with dates, document templates (SOP, CV, emails), fee waiver help,
  interview prep and country guides.
- **Builds a professor directory**: researchers by university and topic (worldwide
  via OpenAlex), ORCID and contact links, recent papers, signals for "accepting
  students", and personalised cold-email drafts with an outreach tracker.
- **Research paper assistant**: search similar papers, library, citations,
  reference checking and optional AI summaries.
- **Tracks applications** on a board (Interested to Accepted) with notes, costs
  and reminders, plus an optional AI Advisor that answers from the collected data
  and cites its sources.

See [`FEATURES.md`](FEATURES.md) for the full feature list.

## Tech stack

- **Desktop shell**: Tauri 2 (Rust) with tray, notifications and the OS keychain.
- **UI**: React 19, TypeScript, Vite, Tailwind CSS, shadcn/ui.
- **Backend**: Python 3.12 sidecar, FastAPI on `127.0.0.1` with a per-session token.
- **Database**: SQLite in the OS app-data folder.
- **AI (optional)**: Ollama (local) or your own cloud API key.

## Development

Requirements: Node.js 24, Rust (stable), Python 3.12, [uv](https://docs.astral.sh/uv/).

```sh
# Backend
cd backend
uv sync
uv run pytest -q
uv run ruff check .

# Frontend
cd ../app
npm install
npm run lint
npm test
npm run build

# Rust shell
cd src-tauri
cargo test
cargo clippy --all-targets -- -D warnings
```

To run the app during development with the backend from source:

```sh
cd app
npm install
MRSCHOLAR_BACKEND_DEV=1 npx tauri dev --config src-tauri/tauri.nosidecar.conf.json
```

More details: [`app/README.md`](app/README.md) covers the sidecar protocol and
packaging; [`content/README.md`](content/README.md) covers the guide content;
[`.claude/stack.md`](.claude/stack.md) lists pinned library versions.

## Contributing

Contributions are welcome: bug fixes, new sources, guide content, translations
and features. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) first.

## Data and attribution

The built-in university list is derived from ROR and the CWTS Leiden Ranking Open
Edition (both CC0). See [`data/seed/ATTRIBUTION.md`](data/seed/ATTRIBUTION.md).

MrScholar is a helper tool. Always confirm details (deadlines, fees, requirements)
on the official page before you apply.

## License

Licensed under the Apache License, Version 2.0. See [`LICENSE`](LICENSE).
