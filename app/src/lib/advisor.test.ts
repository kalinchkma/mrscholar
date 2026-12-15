import { beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
const downloadFromApi = vi.fn();
vi.mock("./download", () => ({ downloadFromApi: (...a: unknown[]) => downloadFromApi(...a) }));
vi.mock("./api", () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }));

import { AdvisorError, ask, getReadiness, parseReadiness, deleteDocument, exportDocument, listDocuments, sopDraft, strategy, updateDocument, MAX_HISTORY, MAX_QUESTION, NotConfiguredError, saveSettings, sopReview, trimHistory } from "./advisor";

const res = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
beforeEach(() => {
  apiFetch.mockReset();
  downloadFromApi.mockReset();
});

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
    expect(await ask("q".repeat(MAX_QUESTION + 10), [])).toEqual({ answer: "hi", sources: [] });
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
  it("returns the sources of an answer, defaulting to none", async () => {
    apiFetch.mockResolvedValueOnce(res(200, { answer: "a", sources: [{ kind: "paper", id: 1, title: "T", subtitle: null, url: null }] }));
    expect((await ask("q", [])).sources).toHaveLength(1);
    apiFetch.mockResolvedValueOnce(res(200, { answer: "a" }));
    expect((await ask("q", [])).sources).toEqual([]);
  });
  it("posts strategy notes only when given", async () => {
    apiFetch.mockImplementation(() => Promise.resolve(res(200, { id: 1 })));
    await strategy("  ");
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toEqual({});
    await strategy(" focus ");
    expect(JSON.parse(apiFetch.mock.calls[1][1].body)).toEqual({ notes: "focus" });
    expect(apiFetch.mock.calls[0][0]).toBe("/advisor/strategy");
  });
  it("posts an SOP draft with clamped words and only the given target", async () => {
    apiFetch.mockImplementation(() => Promise.resolve(res(200, { id: 1 })));
    await sopDraft({ professor_id: 4, words: 99999, tone: "warm" });
    expect(apiFetch.mock.calls[0][0]).toBe("/advisor/sop-draft");
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toEqual({ professor_id: 4, words: 1500, tone: "warm" });
    await sopDraft({});
    expect(JSON.parse(apiFetch.mock.calls[1][1].body)).toEqual({ words: 800, tone: "formal" });
  });
  it("lists, updates and deletes documents", async () => {
    apiFetch.mockResolvedValueOnce(res(200, []));
    await listDocuments("sop");
    expect(apiFetch.mock.calls[0][0]).toBe("/advisor/documents?kind=sop");
    apiFetch.mockResolvedValueOnce(res(200, { id: 2 }));
    await updateDocument(2, { body_md: "x" });
    expect(apiFetch.mock.calls[1][0]).toBe("/advisor/documents/2");
    expect(apiFetch.mock.calls[1][1].method).toBe("PATCH");
    apiFetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await deleteDocument(2);
    expect(apiFetch.mock.calls[2][1].method).toBe("DELETE");
    apiFetch.mockResolvedValueOnce(res(500, { detail: "boom" }));
    await expect(deleteDocument(2)).rejects.toMatchObject({ message: "boom" });
  });
  it("does not treat a 400 on documents as not configured", async () => {
    apiFetch.mockResolvedValueOnce(res(400, { detail: "bad" }));
    await expect(listDocuments("sop")).rejects.toMatchObject({ name: "AdvisorError", message: "bad" });
  });
  it("exports through downloadFromApi", async () => {
    downloadFromApi.mockResolvedValue({ name: "a.pdf", path: "/d/a.pdf" });
    expect(await exportDocument(5, "pdf")).toEqual({ name: "a.pdf", path: "/d/a.pdf" });
    expect(downloadFromApi).toHaveBeenCalledWith("/advisor/documents/5/export?format=pdf", "document-5.pdf");
  });
});

describe("readiness client", () => {
  const r = { score: 40, gaps: [{ key: "gpa", label: "GPA", why: "w", where: "profile" }] };
  it("returns readiness from ask when valid and omits it otherwise", async () => {
    apiFetch.mockResolvedValueOnce(res(200, { answer: "a", sources: [], readiness: r }));
    expect((await ask("q", [])).readiness).toEqual(r);
    apiFetch.mockResolvedValueOnce(res(200, { answer: "a", readiness: { score: "x" } }));
    expect(await ask("q", [])).toEqual({ answer: "a", sources: [] });
  });
  it("parses defensively: clamps the score and drops bad gaps", () => {
    expect(parseReadiness(null)).toBeUndefined();
    expect(parseReadiness({ score: 150, gaps: [r.gaps[0], { key: 1 }, { ...r.gaps[0], where: "evil" }] })).toEqual({ score: 100, gaps: [r.gaps[0]] });
  });
  it("gets /advisor/readiness", async () => {
    apiFetch.mockResolvedValueOnce(res(200, r));
    expect(await getReadiness()).toEqual(r);
    expect(apiFetch.mock.calls[0][0]).toBe("/advisor/readiness");
  });
});
