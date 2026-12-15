import { invoke } from "@tauri-apps/api/core";
import { apiFetch } from "./api";
import { inTauri } from "./tauri";

/** Extract a safe file name from a Content-Disposition header, or return the fallback. */
export function filenameFromDisposition(header: string | null | undefined, fallback: string): string {
  const m = header ? /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(header) : null;
  if (!m) return fallback;
  let name = m[1];
  try {
    name = decodeURIComponent(name);
  } catch {
    /* keep the raw value */
  }
  // Keep only a base name made of harmless characters; never a path.
  const base = name.split(/[\\/]/).pop() ?? "";
  const clean = base.replace(/[^\w.\- ()]/g, "_").replace(/^\.+/, "");
  return clean || fallback;
}

/** Save a Blob through a temporary anchor with a download attribute (browser only). */
function saveViaAnchor(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.rel = "noopener";
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/** Last path segment, for either separator. */
export function baseName(path: string): string {
  return path.split(/[\\/]/).pop() || path;
}

/**
 * Save a Blob. In the desktop app the bytes go to the `save_download` command, which writes them to
 * the Downloads folder and returns the path (the webview ignores anchor downloads). In a browser an
 * anchor is used and no path is returned.
 */
export async function saveBlob(blob: Blob, filename: string): Promise<string | undefined> {
  if (!inTauri()) {
    saveViaAnchor(blob, filename);
    return undefined;
  }
  const bytes = Array.from(new Uint8Array(await blob.arrayBuffer()));
  return invoke<string>("save_download", { filename, bytes });
}

export interface SavedDownload {
  name: string;
  /** Full path of the saved file (desktop app only). */
  path?: string;
}

/** Fetch a backend file with the token and save it. Returns the name used and, in the app, the saved path. */
export async function downloadFromApi(path: string, fallbackName: string, init: RequestInit = {}): Promise<SavedDownload> {
  const res = await apiFetch(path, init);
  if (!res.ok) throw new Error(`Download failed: HTTP ${res.status}`);
  const name = filenameFromDisposition(res.headers.get("Content-Disposition"), fallbackName);
  const saved = await saveBlob(await res.blob(), name);
  return saved ? { name: baseName(saved), path: saved } : { name };
}

/** Show a saved file in the system file manager (desktop app only). */
export async function revealSaved(path: string): Promise<void> {
  const { revealItemInDir } = await import("@tauri-apps/plugin-opener");
  await revealItemInDir(path);
}
