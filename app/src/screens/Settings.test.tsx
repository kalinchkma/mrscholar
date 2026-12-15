import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), apiJson: () => new Promise(() => undefined) }));
const sendTest = vi.fn();
vi.mock("../lib/notifications", () => ({
  checkNotifications: vi.fn(),
  sendTestNotification: () => sendTest(),
}));

import { SettingsScreen } from "./Settings";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let host: HTMLElement;
beforeEach(() => {
  localStorage.clear();
  sendTest.mockReset().mockResolvedValue(true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root.render(<SettingsScreen />));
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

const testBtn = () => [...host.querySelectorAll("button")].find((b) => b.textContent === "Send test notification")!;

describe("Notifications section", () => {
  it("is off by default with the test button disabled", () => {
    const sw = host.querySelector<HTMLElement>("#notif")!;
    expect(sw.getAttribute("aria-checked")).toBe("false");
    expect(testBtn().disabled).toBe(true);
  });
  it("turns on, persists, and sends a test notification", async () => {
    await act(async () => host.querySelector<HTMLElement>("#notif")!.click());
    expect(localStorage.getItem("mrscholar.notifications")).toBe("on");
    expect(testBtn().disabled).toBe(false);
    await act(async () => testBtn().click());
    expect(sendTest).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("Test notification sent.");
  });
});
