import { apiFetch } from "./api";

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

/** Save a Blob through a temporary anchor with a download attribute. */
export function saveBlob(blob: Blob, filename: string): void {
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

/** Fetch a backend file with the token and save it. Returns the file name used. */
export async function downloadFromApi(path: string, fallbackName: string, init: RequestInit = {}): Promise<string> {
  const res = await apiFetch(path, init);
  if (!res.ok) throw new Error(`Download failed: HTTP ${res.status}`);
  const name = filenameFromDisposition(res.headers.get("Content-Disposition"), fallbackName);
  saveBlob(await res.blob(), name);
  return name;
}
