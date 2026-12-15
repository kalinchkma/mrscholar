import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("../lib/api", () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a), apiJson: async (...a: unknown[]) => (await apiFetch(...a)).json() }));
const downloadFromApi = vi.fn();
vi.mock("../lib/download", () => ({ downloadFromApi: (...a: unknown[]) => downloadFromApi(...a), revealSaved: vi.fn().mockResolvedValue(undefined) }));

import type { AdvisorDocument, Readiness, Source } from "../lib/advisor";
import { Advisor } from "./Advisor";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Handler = (path: string, init?: RequestInit) => Response | undefined;
const res = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const settingsOk = { provider: "ollama", model: "m", base_url: "", has_key: false };
const SRC: Source[] = [
  { kind: "opportunity", id: 12, title: "Chevening", subtitle: "UK, fully funded", url: "https://chevening.org" },
  { kind: "professor", id: 3, title: "Ada Lovelace", subtitle: "Oxford", url: null },
];
const doc = (over: Partial<AdvisorDocument> = {}): AdvisorDocument => ({
  id: 1, kind: "strategy", title: "Strategy 1", body_md: "# Plan\n\nApply to **X** first. See [O12].", sources: SRC, opportunity_id: null,
  created_at: "2026-01-01T10:00:00Z", updated_at: "2026-01-01T10:00:00Z", ...over,
});

let root: Root;
let host: HTMLElement;
let onSettings = vi.fn();
let onOpenSource = vi.fn();
let onNavigate = vi.fn();
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const wait = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const btn = (t: string) => [...document.body.querySelectorAll("button")].find((b) => b.textContent?.trim().includes(t))!;
const calls = (path: string, method = "GET") => apiFetch.mock.calls.filter((c) => (c[0] as string).startsWith(path) && ((c[1]?.method as string | undefined) ?? "GET") === method);
const bodyOf = (c: unknown[]) => JSON.parse((c[1] as RequestInit).body as string);
const ask = () => host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Your question"]')!;

function setValue(el: HTMLTextAreaElement | HTMLInputElement | HTMLSelectElement, v: string) {
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(el, v);
  el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
}
async function mount(handler: Handler) {
  apiFetch.mockReset();
  apiFetch.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/advisor/settings") return Promise.resolve(res(200, settingsOk));
    if (path.startsWith("/advisor/documents") && (init?.method ?? "GET") === "GET") return Promise.resolve(handler(path, init) ?? res(200, []));
    return Promise.resolve(handler(path, init) ?? res(200, {}));
  });
  onSettings = vi.fn();
  onOpenSource = vi.fn();
  onNavigate = vi.fn();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root.render(<Advisor onOpenSettings={() => onSettings()} onOpenSource={onOpenSource} onNavigate={onNavigate} />));
  await flush();
}
const tab = (name: string) => act(async () => { const t = btn(name); t.dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); t.click(); t.focus(); });
async function send(text: string) {
  await act(async () => setValue(ask(), text));
  await act(async () => btn("Send").click());
  await flush();
}

beforeEach(() => {
  window.localStorage.clear();
  downloadFromApi.mockReset();
  downloadFromApi.mockResolvedValue({ name: "x.md" });
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  document.body.innerHTML = "";
});

describe("Advisor ask", () => {
  const answer = { answer: "Try **Chevening** [O12].\n\n- one\n- two", sources: SRC };
  const askHandler: Handler = (p) => (p === "/advisor/ask" ? res(200, answer) : undefined);

  it("shows the disclaimer, a markdown answer and source chips", async () => {
    await mount(askHandler);
    expect(host.textContent).toContain("Verify deadlines and requirements on the official page");
    await send("first");
    const convo = host.querySelector('ul[aria-label="Conversation"]')!;
    expect(convo.querySelector("strong")!.textContent).toBe("Chevening");
    expect(convo.querySelectorAll("li li")).toHaveLength(2 + 2);
    const chips = convo.querySelector('ul[aria-label="Sources"]')!;
    expect(chips.textContent).toContain("Chevening");
    expect(chips.textContent).toContain("UK, fully funded");
    expect(chips.textContent).toContain("Ada Lovelace");
    await act(async () => (chips.querySelector("button") as HTMLButtonElement).click());
    expect(onOpenSource).toHaveBeenCalledWith(SRC[0]);
  });

  it("sends the history, persists the chat and restores it", async () => {
    await mount(askHandler);
    await send("first");
    await act(async () => { setValue(ask(), "second"); });
    await act(async () => { ask().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); });
    await flush();
    const asks = calls("/advisor/ask", "POST");
    expect(bodyOf(asks[1]).history).toEqual([{ role: "user", content: "first" }, { role: "assistant", content: answer.answer }]);
    const stored = JSON.parse(window.localStorage.getItem("mrscholar.advisor.chat")!);
    expect(stored).toHaveLength(4);
    expect(stored[1].sources).toHaveLength(2);
    act(() => root.unmount());
    host.remove();
    await mount(askHandler);
    expect(host.querySelector('ul[aria-label="Conversation"]')!.textContent).toContain("second");
  });

  it("keeps only the last 50 messages", async () => {
    const many = Array.from({ length: 60 }, (_, i) => ({ role: i % 2 ? "assistant" : "user", content: `m${i}` }));
    window.localStorage.setItem("mrscholar.advisor.chat", JSON.stringify(many));
    await mount(askHandler);
    expect(host.querySelectorAll('ul[aria-label="Conversation"] > li')).toHaveLength(50);
    await send("new");
    expect(JSON.parse(window.localStorage.getItem("mrscholar.advisor.chat")!)).toHaveLength(50);
  });

  it("ignores a corrupt saved chat", async () => {
    window.localStorage.setItem("mrscholar.advisor.chat", "{not json");
    await mount(askHandler);
    expect(host.textContent).toContain("Which scholarships fit me best?");
  });

  it("starts a new chat and clears storage", async () => {
    await mount(askHandler);
    await send("first");
    await act(async () => btn("New chat").click());
    expect(window.localStorage.getItem("mrscholar.advisor.chat")).toBeNull();
    expect(host.querySelector('ul[aria-label="Conversation"]')).toBeNull();
  });

  it("sends a starter prompt", async () => {
    await mount(askHandler);
    await act(async () => btn("What should I do this week?").click());
    await flush();
    expect(bodyOf(calls("/advisor/ask", "POST")[0]).question).toBe("What should I do this week?");
  });

  it("does not send on Shift+Enter", async () => {
    await mount(askHandler);
    await act(async () => setValue(ask(), "hello"));
    await act(async () => { ask().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true })); });
    expect(calls("/advisor/ask", "POST")).toHaveLength(0);
  });

  it("renders model output as text, never HTML", async () => {
    const evil = '<img src=x onerror="alert(1)"><script>1</script> [x](javascript:alert(1))';
    await mount((p) => (p === "/advisor/ask" ? res(200, { answer: evil, sources: [] }) : undefined));
    await send("q");
    expect(host.querySelector("img")).toBeNull();
    expect(host.querySelector("script")).toBeNull();
    expect(host.querySelector("a")).toBeNull();
    expect(host.textContent).toContain('<img src=x onerror="alert(1)">');
  });

  it("shows the empty state when the provider is not configured (settings)", async () => {
    apiFetch.mockReset();
    apiFetch.mockImplementation(() => Promise.resolve(res(200, { ...settingsOk, provider: null })));
    onSettings = vi.fn();
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => root.render(<Advisor onOpenSettings={() => onSettings()} />));
    await flush();
    expect(host.textContent).toContain("Set up the AI Advisor");
    await act(async () => btn("Open Settings").click());
    expect(onSettings).toHaveBeenCalled();
  });

  it("shows the empty state on a 400 from ask", async () => {
    await mount((p) => (p === "/advisor/ask" ? res(400, { detail: "not configured" }) : undefined));
    await send("q");
    expect(host.textContent).toContain("Set up the AI Advisor");
  });

  it("shows the friendly message on a 502", async () => {
    await mount((p) => (p === "/advisor/ask" ? res(502, { detail: "The AI provider is unreachable." }) : undefined));
    await send("q");
    expect(host.querySelector('[role="alert"]')!.textContent).toBe("The AI provider is unreachable.");
  });
});

describe("Advisor strategy", () => {
  it("generates a strategy, shows it and lists it in the history", async () => {
    const saved = doc();
    let created = false;
    await mount((p, init) => {
      if (p === "/advisor/documents?kind=strategy") return res(200, created ? [saved] : []);
      if (p === "/advisor/strategy" && init?.method === "POST") { created = true; return res(200, saved); }
      return undefined;
    });
    await tab("Strategy");
    await flush();
    expect(host.textContent).toContain("No strategies yet");
    await act(async () => setValue(host.querySelector<HTMLTextAreaElement>('textarea[aria-label^="Notes for the strategy"]')!, "focus on Europe"));
    await act(async () => btn("Generate strategy").click());
    await flush();
    expect(bodyOf(calls("/advisor/strategy", "POST")[0])).toEqual({ notes: "focus on Europe" });
    expect([...host.querySelectorAll("h3")].map((h) => h.textContent)).toContain("Plan");
    expect(host.textContent).toContain("Apply to");
    expect(host.querySelector('section[aria-label="Past strategies"]')!.textContent).toContain("Strategy 1");
    expect(host.querySelector('button[aria-label="Open source: Chevening"]')).not.toBeNull();
  });

  it("lists past strategies and opens one", async () => {
    await mount((p) => (p === "/advisor/documents?kind=strategy" ? res(200, [doc(), doc({ id: 2, title: "Older", body_md: "Older text" })]) : undefined));
    await tab("Strategy");
    await flush();
    await act(async () => btn("Older").click());
    expect(host.textContent).toContain("Older text");
  });

  it("exports through the dropdown", async () => {
    await mount((p) => (p === "/advisor/documents?kind=strategy" ? res(200, [doc({ id: 7 })]) : undefined));
    await tab("Strategy");
    await flush();
    await act(async () => btn("Strategy 1").click());
    const trigger = btn("Export");
    await act(async () => { trigger.focus(); trigger.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); });
    const item = [...document.body.querySelectorAll('[role="menuitem"]')].find((i) => i.textContent === "Markdown") as HTMLElement;
    expect(item).toBeTruthy();
    await act(async () => item.click());
    await flush();
    expect(downloadFromApi).toHaveBeenCalledWith("/advisor/documents/7/export?format=md", "document-7.md");
  });

  it("copies and deletes after confirming", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await mount((p, init) => {
      if (p === "/advisor/documents?kind=strategy") return res(200, [doc({ id: 4 })]);
      if (p === "/advisor/documents/4" && init?.method === "DELETE") return new Response(null, { status: 204 });
      return undefined;
    });
    await tab("Strategy");
    await flush();
    await act(async () => btn("Strategy 1").click());
    await act(async () => btn("Copy").click());
    expect(writeText).toHaveBeenCalledWith(doc().body_md);
    await act(async () => btn("Delete").click());
    await act(async () => (document.body.querySelector('[role="alertdialog"] button[data-variant="destructive"], [role="alertdialog"] button:last-of-type') as HTMLButtonElement).click());
    await flush();
    expect(calls("/advisor/documents/4", "DELETE")).toHaveLength(1);
    expect(host.querySelector('section[aria-label="Past strategies"]')!.textContent).not.toContain("Strategy 1");
  });
});

describe("Advisor SOP", () => {
  const sop = doc({ id: 9, kind: "sop", title: "SOP for Chevening", body_md: "Dear committee", sources: [], opportunity_id: 12 });

  it("writes a draft with the chosen target, length, tone and notes", async () => {
    await mount((p, init) => {
      if (p.startsWith("/opportunities")) return res(200, { items: [{ id: 12, title: "Chevening Scholarship" }], total: 1, limit: 8, offset: 0 });
      if (p === "/advisor/sop-draft" && init?.method === "POST") return res(200, sop);
      return undefined;
    });
    await tab("SOP");
    await flush();
    const labelled = (t: string) => host.querySelector<HTMLElement>(`#${CSS.escape([...host.querySelectorAll("label")].find((l) => l.textContent?.includes(t))!.htmlFor)}`)!;
    await act(async () => setValue(labelled("Target type") as HTMLSelectElement, "opportunity"));
    await wait(300);
    await act(async () => btn("Chevening Scholarship").click());
    expect(host.querySelector('[data-testid="target-chosen"]')!.textContent).toBe("Chevening Scholarship");
    await act(async () => setValue(labelled("Length") as HTMLInputElement, "1000"));
    await act(async () => setValue(labelled("Tone") as HTMLSelectElement, "warm"));
    await act(async () => setValue(labelled("Notes") as HTMLTextAreaElement, "mention my thesis"));
    await act(async () => btn("Generate draft").click());
    await flush();
    expect(bodyOf(calls("/advisor/sop-draft", "POST")[0])).toEqual({ opportunity_id: 12, words: 1000, tone: "warm", notes: "mention my thesis" });
    expect(host.textContent).toContain("Dear committee");
    expect(host.querySelector('section[aria-label="Past statements"]')!.textContent).toContain("SOP for Chevening");
  });

  it("sends the defaults when no target is picked", async () => {
    await mount((p, init) => (p === "/advisor/sop-draft" && init?.method === "POST" ? res(200, sop) : undefined));
    await tab("SOP");
    await flush();
    await act(async () => btn("Generate draft").click());
    await flush();
    expect(bodyOf(calls("/advisor/sop-draft", "POST")[0])).toEqual({ words: 800, tone: "formal" });
  });

  it("edits a draft and saves it with PATCH", async () => {
    await mount((p, init) => {
      if (p === "/advisor/documents?kind=sop") return res(200, [sop]);
      if (p === "/advisor/documents/9" && init?.method === "PATCH") return res(200, { ...sop, body_md: "Edited text" });
      return undefined;
    });
    await tab("SOP");
    await flush();
    await act(async () => btn("SOP for Chevening").click());
    await act(async () => btn("Edit").click());
    const ta = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Document text"]')!;
    expect(ta.value).toBe("Dear committee");
    await act(async () => setValue(ta, "Edited text"));
    await act(async () => btn("Save changes").click());
    await flush();
    expect(bodyOf(calls("/advisor/documents/9", "PATCH")[0])).toEqual({ body_md: "Edited text" });
    expect(host.textContent).toContain("Edited text");
    expect(host.querySelector('textarea[aria-label="Document text"]')).toBeNull();
  });

  it("reviews a statement with markdown feedback, a counter and a 502", async () => {
    let fail = false;
    await mount((p, init) => (p === "/advisor/sop-review" && init?.method === "POST" ? (fail ? res(502, { detail: "Provider error." }) : res(200, { feedback: "## Intro\n\nTighten the **intro**." })) : undefined));
    await tab("SOP");
    await tab("Review");
    const ta = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Statement of purpose"]')!;
    expect(ta.maxLength).toBe(20000);
    await act(async () => setValue(ta, "My essay"));
    expect(host.textContent).toContain("8 / 20000");
    await act(async () => btn("Get feedback").click());
    await flush();
    expect(host.textContent).toContain("Tighten the");
    expect(host.querySelector("strong")!.textContent).toBe("intro");
    fail = true;
    await act(async () => btn("Get feedback").click());
    await flush();
    expect(host.querySelector('[role="alert"]')!.textContent).toBe("Provider error.");
  });
});

describe("Advisor readiness", () => {
  const ready: Readiness = {
    score: 35,
    gaps: [
      { key: "gpa", label: "GPA or grades", why: "Many scholarships have grade cut-offs.", where: "profile" },
      { key: "professors", label: "Professors", why: "No professors collected yet: run professor discovery in Sources.", where: "sources" },
      { key: "papers", label: "Research papers", why: "No papers collected yet.", where: "research" },
      { key: "countries", label: "Target countries", why: "Focus the list.", where: "profile" },
    ],
  };
  const handler: Handler = (p) => (p === "/advisor/readiness" ? res(200, ready) : p === "/advisor/ask" ? res(200, { answer: "Limited answer", sources: [], readiness: ready }) : undefined);

  it("shows the score bar and gaps, and navigates to Profile or Sources", async () => {
    await mount(handler);
    const card = host.querySelector('section[aria-label="Improve your results"]')!;
    expect(card.querySelector('[role="progressbar"]')!.getAttribute("aria-valuenow")).toBe("35");
    expect(card.textContent).toContain("No professors collected yet: run professor discovery in Sources.");
    await act(async () => (card.querySelector('button[aria-label="GPA or grades: open Profile"]') as HTMLButtonElement).click());
    expect(onNavigate).toHaveBeenLastCalledWith("profile");
    await act(async () => (card.querySelector('button[aria-label="Professors: open Sources"]') as HTMLButtonElement).click());
    expect(onNavigate).toHaveBeenLastCalledWith("sources");
    await act(async () => (card.querySelector('button[aria-label="Research papers: open Sources"]') as HTMLButtonElement).click());
    expect(onNavigate).toHaveBeenLastCalledWith("sources");
  });

  it("collapses", async () => {
    await mount(handler);
    const toggle = host.querySelector('section[aria-label="Improve your results"] button[aria-expanded]') as HTMLButtonElement;
    await act(async () => toggle.click());
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(host.textContent).not.toContain("Many scholarships have grade cut-offs.");
  });

  it("shows a compact note under an answer that had gaps, and none without gaps", async () => {
    await mount(handler);
    await send("hello");
    const note = host.querySelector('[data-testid="readiness-note"]')!;
    expect(note.textContent).toContain("GPA or grades, Professors, Research papers and 1 more");
    await act(async () => (note.querySelector("button") as HTMLButtonElement).click());
    expect(onNavigate).toHaveBeenCalledWith("profile");
    act(() => root.unmount());
    host.remove();
    window.localStorage.clear();
    await mount((p) => (p === "/advisor/ask" ? res(200, { answer: "Full", sources: [], readiness: { score: 100, gaps: [] } }) : undefined));
    await send("hello");
    expect(host.querySelector('[data-testid="readiness-note"]')).toBeNull();
  });

  it("copes with a missing or malformed readiness payload", async () => {
    await mount(() => undefined);
    expect(host.querySelector('section[aria-label="Improve your results"]')).toBeNull();
    expect(host.textContent).toContain("AI Advisor");
  });

  it("shows the note under a generated strategy", async () => {
    await mount((p) => (p === "/advisor/strategy" ? res(200, doc({ readiness: ready })) : undefined));
    await tab("Strategy");
    await act(async () => btn("Generate strategy").click());
    await flush();
    expect(host.querySelector('[data-testid="readiness-note"]')!.textContent).toContain("GPA or grades");
  });
});
