import { beforeEach, describe, expect, it, vi } from "vitest";

const plugin = {
  isPermissionGranted: vi.fn(),
  requestPermission: vi.fn(),
  sendNotification: vi.fn(),
};
vi.mock("@tauri-apps/plugin-notification", () => plugin);

import { notify, resetNotificationPermission, setNotificationsEnabled } from "./notify";

beforeEach(() => {
  Object.values(plugin).forEach((f) => f.mockReset());
  resetNotificationPermission();
  localStorage.clear();
  delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
});

describe("notify", () => {
  it("does nothing outside Tauri", async () => {
    setNotificationsEnabled(true);
    expect(await notify("t", "b")).toBe(false);
  });
  it("does nothing when the setting is off", async () => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    expect(await notify("t", "b")).toBe(false);
    expect(plugin.sendNotification).not.toHaveBeenCalled();
  });
  it("requests permission once and sends", async () => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    setNotificationsEnabled(true);
    plugin.isPermissionGranted.mockResolvedValue(false);
    plugin.requestPermission.mockResolvedValue("granted");
    expect(await notify("t", "b")).toBe(true);
    expect(await notify("t2", "b2")).toBe(true);
    expect(plugin.requestPermission).toHaveBeenCalledOnce();
    expect(plugin.sendNotification).toHaveBeenCalledTimes(2);
  });
  it("does not send when permission is denied", async () => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    setNotificationsEnabled(true);
    plugin.isPermissionGranted.mockResolvedValue(false);
    plugin.requestPermission.mockResolvedValue("denied");
    expect(await notify("t", "b")).toBe(false);
    expect(plugin.sendNotification).not.toHaveBeenCalled();
  });
});
