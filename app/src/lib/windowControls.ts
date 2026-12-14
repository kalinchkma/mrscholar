import { getCurrentWindow } from "@tauri-apps/api/window";
import { inTauri } from "./tauri";

/**
 * Thin wrapper over the Tauri window API for the custom title bar.
 * Every function is a harmless no-op outside Tauri (vitest, plain browser).
 */
export const hasWindowControls = inTauri;

export async function minimizeWindow(): Promise<void> {
  if (!inTauri()) return;
  await getCurrentWindow().minimize();
}

export async function toggleMaximizeWindow(): Promise<void> {
  if (!inTauri()) return;
  await getCurrentWindow().toggleMaximize();
}

export async function closeWindow(): Promise<void> {
  if (!inTauri()) return;
  await getCurrentWindow().close();
}

export async function isWindowMaximized(): Promise<boolean> {
  if (!inTauri()) return false;
  return getCurrentWindow().isMaximized();
}

/** Calls `cb` whenever the window is resized (maximize and restore resize it). Returns an unsubscribe function. */
export function onWindowResized(cb: () => void): () => void {
  if (!inTauri()) return () => undefined;
  let off: (() => void) | undefined;
  let gone = false;
  void getCurrentWindow()
    .onResized(cb)
    .then((fn) => {
      if (gone) fn();
      else off = fn;
    })
    .catch(() => undefined);
  return () => {
    gone = true;
    off?.();
  };
}
