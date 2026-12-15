import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("../../lib/api", () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }));
const setSecret = vi.fn();
vi.mock("../../lib/secrets", () => ({ setSecret: (...a: unknown[]) => setSecret(...a) }));
vi.mock("../../lib/tauri", () => ({ inTauri: () => true }));

import { AdvisorCard } from "./AdvisorCard";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const res = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const providers = [
  { id: "ollama", label: "Ollama", default_model: "llama3", base_url: "http://localhost:11434", needs_key: false },
  { id: "openai", label: "OpenAI", default_model: "gpt-x", base_url: "https://api.openai.com/v1", needs_key: true },
  { id: "custom", label: "Custom", default_model: "", base_url: "", needs_key: true },
];
let hasKey = false;
let localRes: { models: string[]; reachable: boolean } = { models: [], reachable: true };
let root: Root;
let host: HTMLElement;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const btn = (t: string) => [...host.querySelectorAll("button")].find((b) => b.textContent === t)!;
function setVal(el: HTMLInputElement | HTMLSelectElement, v: string) {
  const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(el, v);
  el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
}

beforeEach(async () => {
  hasKey = false;
  localRes = { models: [], reachable: true };
  setSecret.mockReset().mockResolvedValue(undefined);
  apiFetch.mockReset();
  apiFetch.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/advisor/providers") return Promise.resolve(res(200, providers));
    if (path === "/advisor/settings" && init?.method === "PUT") {
      const b = JSON.parse(init.body as string);
      if (b.provider === "custom" && !b.base_url) return Promise.resolve(res(400, { detail: "A base URL is required for custom." }));
      return Promise.resolve(res(200, { provider: b.provider, model: b.model ?? "gpt-x", base_url: b.base_url ?? "", has_key: hasKey }));
    }
    if (path === "/advisor/settings") return Promise.resolve(res(200, { provider: null, model: "", base_url: "", has_key: false }));
    if (path.startsWith("/advisor/local-models")) return Promise.resolve(res(200, localRes));
    if (path === "/advisor/test") return Promise.resolve(res(200, { ok: true, message: "Connected." }));
    return Promise.resolve(res(404, {}));
  });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root.render(<AdvisorCard />));
  await flush();
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("AdvisorCard", () => {
  it("switches provider, shows hints and the key field", async () => {
    const sel = host.querySelector<HTMLSelectElement>("#ai-provider")!;
    await act(async () => setVal(sel, "ollama"));
    expect(host.textContent).toContain("Runs locally; install Ollama and pull a model.");
    expect(host.querySelector("#ai-key")).toBeNull();
    expect(host.querySelector<HTMLInputElement>("#ai-model")!.placeholder).toBe("llama3");
    await act(async () => setVal(sel, "openai"));
    expect(host.querySelector("#ai-key")).not.toBeNull();
    expect(host.querySelector<HTMLInputElement>("#ai-base-url")!.placeholder).toBe("https://api.openai.com/v1");
  });

  it("saves settings and the key via secrets, then clears the key field", async () => {
    await act(async () => setVal(host.querySelector<HTMLSelectElement>("#ai-provider")!, "openai"));
    await act(async () => setVal(host.querySelector<HTMLInputElement>("#ai-key")!, "sk-secret"));
    hasKey = true;
    await act(async () => btn("Save").click());
    await flush();
    expect(setSecret).toHaveBeenCalledWith("ai_api_key", "sk-secret");
    expect(host.querySelector<HTMLInputElement>("#ai-key")!.value).toBe("");
    expect(host.textContent).toContain("Saved.");
    expect(host.textContent).toContain("Key saved");
    expect(host.textContent).toContain("Restart MrScholar to apply.");
    expect(host.textContent).not.toContain("sk-secret");
    const put = apiFetch.mock.calls.find((c) => c[1]?.method === "PUT")!;
    expect(put[1].body).not.toContain("sk-secret");
  });

  it("shows the server error for custom without a base URL", async () => {
    await act(async () => setVal(host.querySelector<HTMLSelectElement>("#ai-provider")!, "custom"));
    await act(async () => btn("Save").click());
    await flush();
    expect(host.querySelector('[role="alert"]')!.textContent).toBe("A base URL is required for custom.");
  });

  it("tests the connection after saving", async () => {
    expect(btn("Test connection").disabled).toBe(true);
    await act(async () => setVal(host.querySelector<HTMLSelectElement>("#ai-provider")!, "ollama"));
    await act(async () => btn("Save").click());
    await flush();
    await act(async () => btn("Test connection").click());
    await flush();
    expect(host.textContent).toContain("Connected.");
  });

  describe("local models", () => {
    const choose = async (id: string) => act(async () => { setVal(host.querySelector<HTMLSelectElement>("#ai-provider")!, id); await new Promise((r) => setTimeout(r, 0)); });
    const calls = () => apiFetch.mock.calls.filter((c) => String(c[0]).startsWith("/advisor/local-models")).length;

    it("lists installed models as suggestions", async () => {
      localRes = { models: ["qwen3.5:4b", "llama3:8b"], reachable: true };
      await choose("ollama");
      const opts = [...host.querySelectorAll("#ai-local-models option")].map((o) => o.getAttribute("value"));
      expect(opts).toEqual(["qwen3.5:4b", "llama3:8b"]);
      expect(host.textContent).not.toContain("is not installed");
    });

    it("warns when the model is not installed", async () => {
      localRes = { models: ["qwen3.5:4b", "llama3:8b"], reachable: true };
      await choose("ollama");
      await act(async () => setVal(host.querySelector<HTMLInputElement>("#ai-model")!, "qwen3.5"));
      const warn = host.querySelector(".text-warn")!;
      expect(warn.textContent).toBe("'qwen3.5' is not installed. Installed: qwen3.5:4b, llama3:8b");
    });

    it("hints when Ollama is unreachable", async () => {
      localRes = { models: [], reachable: false };
      await choose("ollama");
      expect(host.textContent).toContain("Ollama is not running at http://localhost:11434. Start it with `ollama serve`.");
    });

    it("hints when no models are installed", async () => {
      await choose("ollama");
      expect(host.textContent).toContain("No models installed. Run `ollama pull llama3`.");
    });

    it("refetches on Refresh and skips remote providers", async () => {
      await choose("openai");
      expect(calls()).toBe(0);
      await choose("ollama");
      expect(calls()).toBe(1);
      localRes = { models: ["a:1"], reachable: true };
      await act(async () => { btn("Refresh").click(); await new Promise((r) => setTimeout(r, 0)); });
      expect(calls()).toBe(2);
      expect(host.querySelectorAll("#ai-local-models option").length).toBe(1);
    });

    it("shows the server error for a malformed model tag", async () => {
      await choose("ollama");
      const base = apiFetch.getMockImplementation()!;
      apiFetch.mockImplementation((path: string, init?: RequestInit) =>
        init?.method === "PUT" ? Promise.resolve(res(422, { detail: "A model name has one tag, like qwen3.5:4b" })) : base(path, init));
      await act(async () => setVal(host.querySelector<HTMLInputElement>("#ai-model")!, "a:b:c"));
      await act(async () => btn("Save").click());
      await flush();
      expect(host.querySelector('[role="alert"]')!.textContent).toBe("A model name has one tag, like qwen3.5:4b");
    });
  });

  describe("custom endpoint trust", () => {
    const pickCustom = async (url: string) => {
      await act(async () => setVal(host.querySelector<HTMLSelectElement>("#ai-provider")!, "custom"));
      await act(async () => setVal(host.querySelector<HTMLInputElement>("#ai-base-url")!, url));
    };
    const trust = () => host.querySelector<HTMLInputElement>("#ai-trust")!;

    it("warns with the host and gates Save on confirmation", async () => {
      await pickCustom("https://api.example.com/v1");
      expect(host.querySelector('[role="alert"]')!.textContent).toContain("Your API key will be sent to api.example.com.");
      expect(btn("Save").disabled).toBe(true);
      await act(async () => trust().click());
      expect(btn("Save").disabled).toBe(false);
    });

    it("resets confirmation when the host changes", async () => {
      await pickCustom("https://api.example.com");
      await act(async () => trust().click());
      await act(async () => setVal(host.querySelector<HTMLInputElement>("#ai-base-url")!, "https://evil.example.org"));
      expect(host.querySelector('[role="alert"]')!.textContent).toContain("evil.example.org");
      expect(trust().checked).toBe(false);
      expect(btn("Save").disabled).toBe(true);
    });

    it.each(["http://localhost:1234", "http://127.0.0.1:8080", "http://[::1]:8080"])("needs no confirmation for %s", async (url) => {
      await pickCustom(url);
      expect(host.querySelector('[role="alert"]')).toBeNull();
      expect(host.querySelector("#ai-trust")).toBeNull();
      expect(btn("Save").disabled).toBe(false);
    });

    it("shows no warning for non-custom providers", async () => {
      await act(async () => setVal(host.querySelector<HTMLSelectElement>("#ai-provider")!, "openai"));
      await act(async () => setVal(host.querySelector<HTMLInputElement>("#ai-base-url")!, "https://api.example.com"));
      expect(host.querySelector('[role="alert"]')).toBeNull();
      expect(host.querySelector("#ai-trust")).toBeNull();
      expect(btn("Save").disabled).toBe(false);
    });
  });
});
