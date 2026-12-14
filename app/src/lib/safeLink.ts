import { inTauri } from "./tauri";
/** Return a normalised URL only if it is http(s); anything else (javascript:, data:, file:, ...) gives null. */
export function safeHttpUrl(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!/^https?:\/\//i.test(trimmed)) return null;
  try {
    const url = new URL(trimmed);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.href;
  } catch {
    return null;
  }
}

/** Return a normalised URL only if it is http, https or mailto; anything else gives null. */
export function safeOpenableUrl(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const http = safeHttpUrl(raw);
  if (http) return http;
  const trimmed = raw.trim();
  if (!/^mailto:/i.test(trimmed)) return null;
  try {
    const url = new URL(trimmed);
    return url.protocol === "mailto:" ? url.href : null;
  } catch {
    return null;
  }
}

/**
 * Open an allowed URL: through the opener plugin inside Tauri, in a new browser tab elsewhere.
 * Returns false (and opens nothing) when the scheme is not http, https or mailto.
 */
export async function openExternal(raw: string | null | undefined): Promise<boolean> {
  const url = safeOpenableUrl(raw);
  if (!url) return false;
  if (inTauri()) {
    const { openUrl } = await import("@tauri-apps/plugin-opener");
    await openUrl(url);
  } else {
    window.open(url, "_blank", "noopener,noreferrer");
  }
  return true;
}
