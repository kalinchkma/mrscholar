# PLAN: MrScholar, items that need the user
Updated: 2026-12-15 15:10 | Status: DONE (build work). The full history is in PLAN-archive.md.

## Open items (need the user)
1. Smoke-test the Windows installer on a real Windows PC (app/src-tauri/target/x86_64-pc-windows-msvc/release/bundle/nsis/MrScholar_0.1.0_x64-setup.exe, unsigned).
2. Check and publish the v0.1.0 draft release on GitHub; decide on code signing (Windows/macOS).
3. Look at the platform title bar: the macOS traffic-light position, and window resizing on Linux without decorations.
4. Optional: point the git remote at the renamed repo (git@github.com:kalinchkma/mrscholar.git).
5. cargo audit: no vulnerabilities, 6 "unmaintained" warnings (zbus/zvariant via Tauri on Linux, no fix available).

## RESUME HERE
Nothing in progress. Start a new goal from the items above or from new user requests.
