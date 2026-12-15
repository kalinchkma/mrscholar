import { beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("./api", () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }));

import { AdvisorError, ask, MAX_HISTORY, MAX_QUESTION, NotConfiguredError, saveSettings, sopReview, trimHistory } from "./advisor";

const res = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
beforeEach(() => apiFetch.mockReset());

describe("advisor client", () => {
  it("sends only the last 20 turns, trimmed", () => {
    const turns = Array.from({ length: 30 }, (_, i) => ({ role: "user" as const, content: `${i}`.padEnd(5000, "x") }));
    const t = trimHistory(turns);
    expect(t).toHaveLength(MAX_HISTORY);
    expect(t[0].content.startsWith("10")).toBe(true);
    expect(t[0].content.length).toBe(4000);
  });
  it("posts the question cut to the limit", async () => {
    apiFetch.mockResolvedValue(res(200, { answer: "hi" }));
    expect(await ask("q".repeat(MAX_QUESTION + 10), [])).toBe("hi");
    const body = JSON.parse(apiFetch.mock.calls[0][1].body);
    expect(body.question).toHaveLength(MAX_QUESTION);
  });
  it("maps 400 to NotConfiguredError and 502 to the friendly detail", async () => {
    apiFetch.mockResolvedValueOnce(res(400, { detail: "no" }));
    await expect(ask("q", [])).rejects.toBeInstanceOf(NotConfiguredError);
    apiFetch.mockResolvedValueOnce(res(502, { detail: "Provider is down." }));
    await expect(sopReview("x")).rejects.toMatchObject({ name: "AdvisorError", status: 502, message: "Provider is down." });
    apiFetch.mockResolvedValueOnce(res(502, "garbage"));
    await expect(sopReview("x")).rejects.toBeInstanceOf(AdvisorError);
  });
  it("shows the 400 detail when saving settings", async () => {
    apiFetch.mockResolvedValue(res(400, { detail: "base_url required" }));
    await expect(saveSettings({ provider: "custom" })).rejects.toMatchObject({ message: "base_url required" });
  });
  it("omits empty model and base_url on save", async () => {
    apiFetch.mockResolvedValue(res(200, { provider: "ollama", model: "m", base_url: "", has_key: false }));
    await saveSettings({ provider: "ollama", model: " ", base_url: "" });
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toEqual({ provider: "ollama" });
  });
});
