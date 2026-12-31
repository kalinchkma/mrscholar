# Contributing to MrScholar

Thanks for your interest. This guide explains how to set up the project, make a
change and send it back.

## Ways to help

- Report bugs and request features in GitHub Issues.
- Fix bugs or add features.
- Add or fix sources and parsers.
- Improve guide content in `content/`.
- Improve the docs and translations.

## Development setup

Requirements:

- Node.js 24 and npm
- Rust stable (for the Tauri shell)
- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- On Linux: WebKitGTK and the other Tauri system libraries
  (`libwebkit2gtk-4.1-dev`, `libayatana-appindicator3-dev`, `librsvg2-dev`, `libdbus-1-dev`, `libssl-dev`, `libxdo-dev`, `build-essential`, `pkg-config`)

Setup and checks:

```sh
cd backend
uv sync
uv run pytest -q
uv run ruff check .
uv run ruff format --check .

cd ../app
npm ci
npm run lint
npm test
npm run build

cd src-tauri
cargo clippy --all-targets -- -D warnings
cargo test

# Content and seed data
uv run --python 3.12 python content/validate.py
uv run --python 3.12 --with pytest --with httpx pytest tools/seed_universities -q
```

Run the app with the backend from source:

```sh
cd app
MRSCHOLAR_BACKEND_DEV=1 npx tauri dev --config src-tauri/tauri.nosidecar.conf.json
```

CI runs all of the checks above. Make sure they pass before you open a pull request.

## Making a change

1. Open an issue first for large features, so we can agree on the design.
2. Fork the repo and create a branch from `main`.
3. Keep each change small and focused. Follow the style of the existing code.
4. Add or update tests for your change. Add a test for every new parser.
5. Update `FEATURES.md` or the docs if behavior changes.
6. Run the checks, then open a pull request with a short description of what
   changed and why.

## Rules

- **No secrets in the repo.** API keys, tokens and `.env` files must stay in the
  OS keychain or in local ignored files. Never commit personal data.
- **Polite crawling.** Obey `robots.txt` and site terms, rate limit per domain,
  and do not add sources whose terms forbid scraping.
- **AI is optional.** The app must remain fully usable with AI off. AI must not
  invent references or send anything automatically.
- **Privacy.** Store only public, work-related professor information.
- **Content style.** Guide text is plain English, no fixed numbers for facts
  that change (fees, visa rules); link the official page instead.

## License

By contributing, you agree that your contributions are licensed under the
Apache License, Version 2.0 (see `LICENSE`).
