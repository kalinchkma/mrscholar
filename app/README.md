# MrScholar desktop app

Tauri 2.13.1 + React 19 + TypeScript + Vite + Tailwind 4. Rust owns the Python sidecar:
it generates a per-launch token (32 bytes from the OS RNG), spawns the backend with
`--data-dir <app_data_dir>` and `MRSCHOLAR_TOKEN`, reads the `{"event":"ready","port":N}` stdout
line, and exposes `{state, port, token}` through the `backend_info` command. The webview gets no
shell permission (the spawn is Rust-only). On exit the sidecar and its process tree are killed.

## Commands

    npm install
    npm run build        # tsc + vite build
    npx eslint .
    npx vitest run
    cd src-tauri && cargo build && cargo clippy --all-targets -- -D warnings && cargo test

## Running with the packaged sidecar

`bundle.externalBin` needs `src-tauri/binaries/mrscholar-backend-<target-triple>` to exist at
build time (the backend agent/`backend/scripts` produce it; the folder is git-ignored).
Build the backend first, then `npx tauri dev` or `npx tauri build --debug --no-bundle`.

## Running the backend from source (debug builds only)

    MRSCHOLAR_BACKEND_DEV=1 npx tauri dev --config src-tauri/tauri.nosidecar.conf.json

Rust then runs `uv run python -m mrscholar_backend --data-dir ...` in `../backend` with the same
env and stdout protocol. `tauri.nosidecar.conf.json` empties `externalBin`, so no built binary is
needed. For plain `cargo build` use
`TAURI_CONFIG='{"bundle":{"externalBin":[]}}' cargo build`. The dev spawn is compiled out of
release builds.

## Security notes

- Token is never logged and the `backend_info` reply type is not `Debug`.
- CSP: `default-src 'self'`, no `unsafe-eval`; `connect-src` allows only `ipc:` and `http://127.0.0.1:*`.
- Capability `default` grants `core:default` only.
