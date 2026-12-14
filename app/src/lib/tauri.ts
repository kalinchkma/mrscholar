/** True when running inside the Tauri webview (false in vitest and the dev browser). */
export function inTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}
