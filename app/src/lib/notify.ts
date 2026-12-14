import { inTauri } from "./tauri";

const KEY = "mrscholar.notifications";

/** Whether the user turned desktop notifications on (off by default). */
export function notificationsEnabled(): boolean {
  try {
    return localStorage.getItem(KEY) === "on";
  } catch {
    return false;
  }
}

export function setNotificationsEnabled(on: boolean): void {
  try {
    localStorage.setItem(KEY, on ? "on" : "off");
  } catch {
    /* storage unavailable */
  }
}

let permission: Promise<boolean> | null = null;

/** Ask for permission once per session; resolves false outside Tauri or when refused. */
export function ensureNotificationPermission(): Promise<boolean> {
  if (!inTauri()) return Promise.resolve(false);
  permission ??= (async () => {
    const { isPermissionGranted, requestPermission } = await import("@tauri-apps/plugin-notification");
    if (await isPermissionGranted()) return true;
    return (await requestPermission()) === "granted";
  })().catch(() => false);
  return permission;
}

/** Send a desktop notification if the user enabled them and the OS allows it. Returns whether one was sent. */
export async function notify(title: string, body: string): Promise<boolean> {
  if (!notificationsEnabled() || !(await ensureNotificationPermission())) return false;
  try {
    const { sendNotification } = await import("@tauri-apps/plugin-notification");
    sendNotification({ title, body });
    return true;
  } catch {
    return false;
  }
}

/** Reset the cached permission answer (tests). */
export function resetNotificationPermission(): void {
  permission = null;
}
