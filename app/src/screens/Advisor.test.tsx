import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("../lib/api", () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }));

import { Advisor } from "./Advisor";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const res = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const settingsOk = { provider: "ollama", model: "m", base_url: "", has_key: false };
let root: Root;
let host: HTMLElement;
let onSettings = vi.fn();
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const btn = (t: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(t))!;

function setValue(el: HTMLTextAreaElement, v: string) {
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}
async function mount(handler: (path: string, init?: RequestInit) => Response) {
  apiFetch.mockReset();
  apiFetch.mockImplementation((path: string, init?: RequestInit) => Promise.resolve(handler(path, init)));
  onSettings = vi.fn();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root.render(<Advisor onOpenSettings={() => onSettings()} />));
  await flush();
}
const tab = (name: string) => act(async () => { const t = btn(name); t.dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); t.click(); t.focus(); });
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("Advisor", () => {
  it("shows the disclaimer and keeps the chat history", async () => {
    await mount((p) => (p === "/advisor/settings" ? res(200, settingsOk) : res(200, { answer: "A1\nline2" })));
    expect(host.textContent).toContain("Verify deadlines and requirements on the official page");
    const ta = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Your question"]')!;
    await act(async () => setValue(ta, "first"));
    await act(async () => btn("Send").click());
    await flush();
    expect(host.querySelector('ul[aria-label="Conversation"]')!.textContent).toContain("A1\nline2");
    await act(async () => setValue(ta, "second"));
    await act(async () => { ta.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); });
    await flush();
    const asks = apiFetch.mock.calls.filter((c) => c[0] === "/advisor/ask");
    expect(JSON.parse(asks[1][1].body).history).toHaveLength(2);
  });

  it("does not send on Shift+Enter", async () => {
    await mount((p) => (p === "/advisor/settings" ? res(200, settingsOk) : res(200, { answer: "x" })));
    const ta = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Your question"]')!;
    await act(async () => setValue(ta, "hello"));
    await act(async () => { ta.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true })); });
    expect(apiFetch.mock.calls.some((c) => c[0] === "/advisor/ask")).toBe(false);
  });

  it("renders model output as text, never HTML", async () => {
    const evil = '<img src=x onerror="alert(1)"><script>1</script>';
    await mount((p) => (p === "/advisor/settings" ? res(200, settingsOk) : res(200, { answer: evil })));
    const ta = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Your question"]')!;
    await act(async () => setValue(ta, "q"));
    await act(async () => btn("Send").click());
    await flush();
    expect(host.querySelector("img")).toBeNull();
    expect(host.querySelector("script")).toBeNull();
    expect(host.textContent).toContain(evil);
  });

  it("shows the empty state when the provider is not configured (settings)", async () => {
    await mount((p) => (p === "/advisor/settings" ? res(200, { ...settingsOk, provider: null }) : res(200, {})));
    expect(host.textContent).toContain("Set up the AI Advisor");
    await act(async () => btn("Open Settings").click());
    expect(onSettings).toHaveBeenCalled();
  });

  it("shows the empty state on a 400 from ask", async () => {
    await mount((p) => (p === "/advisor/settings" ? res(200, settingsOk) : res(400, { detail: "not configured" })));
    const ta = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Your question"]')!;
    await act(async () => setValue(ta, "q"));
    await act(async () => btn("Send").click());
    await flush();
    expect(host.textContent).toContain("Set up the AI Advisor");
  });

  it("shows the friendly message on a 502", async () => {
    await mount((p) => (p === "/advisor/settings" ? res(200, settingsOk) : res(502, { detail: "The AI provider is unreachable." })));
    const ta = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Your question"]')!;
    await act(async () => setValue(ta, "q"));
    await act(async () => btn("Send").click());
    await flush();
    expect(host.querySelector('[role="alert"]')!.textContent).toBe("The AI provider is unreachable.");
  });

  it("runs the strategy flow", async () => {
    await mount((p) => (p === "/advisor/settings" ? res(200, settingsOk) : res(200, { answer: "Apply to X first." })));
    await tab("Strategy");
    await act(async () => btn("Suggest my strategy").click());
    await flush();
    expect(host.textContent).toContain("Apply to X first.");
  });

  it("runs the SOP flow with a counter and a 502", async () => {
    let fail = false;
    await mount((p) => (p === "/advisor/settings" ? res(200, settingsOk) : fail ? res(502, { detail: "Provider error." }) : res(200, { feedback: "Tighten the intro." })));
    await tab("SOP feedback");
    const ta = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Statement of purpose"]')!;
    expect(ta.maxLength).toBe(20000);
    await act(async () => setValue(ta, "My essay"));
    expect(host.textContent).toContain("8 / 20000");
    await act(async () => btn("Get feedback").click());
    await flush();
    expect(host.textContent).toContain("Tighten the intro.");
    fail = true;
    await act(async () => btn("Get feedback").click());
    await flush();
    expect(host.querySelector('[role="alert"]')!.textContent).toBe("Provider error.");
  });
});
