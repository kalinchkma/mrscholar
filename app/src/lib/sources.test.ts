import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";

const apiFetch = vi.fn();
vi.mock("./api", async (orig) => ({ ...(await orig<typeof import("./api")>()), apiFetch: (...a: unknown[]) => apiFetch(...a) }));

import { cleanSource, confidenceLabel, createSource, deleteSource, listSources, sourceErrorMessage, sourcesPath, updateSource, validateSource } from "./sources";

const ok = { url: "https://example.org/feed.xml", kind: "rss" as const };
const reply = (status: number, body?: unknown) => new Response(body === undefined ? null : JSON.stringify(body), { status });

beforeEach(() => apiFetch.mockReset());

describe("validateSource", () => {
  it("accepts http and https", () => {
    expect(validateSource(ok)).toEqual({});
    expect(validateSource({ ...ok, url: "http://example.org" })).toEqual({});
    expect(validateSource({ ...ok, url: "  HTTPS://Example.org/x  " })).toEqual({});
  });
  it.each([
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    "file:///etc/passwd",
    "data:text/html,<script>alert(1)</script>",
    "ftp://example.org",
    "//example.org",
    "example.org",
    "https://",
    "http://exa mple.org",
    "https://example.org/\nx",
    "",
    "   ",
  ])("rejects url %j", (url) => {
    expect(validateSource({ ...ok, url }).url).toBeTruthy();
  });
  it("rejects overlong urls and accepts the maximum", () => {
    const base = "https://example.org/";
    expect(validateSource({ ...ok, url: base + "a".repeat(2048 - base.length) })).toEqual({});
    expect(validateSource({ ...ok, url: base + "a".repeat(2049 - base.length) }).url).toMatch(/too long/);
  });
  it("checks kind, name, country and interval", () => {
    expect(validateSource({ ...ok, kind: "ftp" as never }).kind).toBeTruthy();
    expect(validateSource({ ...ok, name: "n".repeat(301) }).name).toBeTruthy();
    expect(validateSource({ ...ok, country: "c".repeat(101) }).country).toBeTruthy();
    expect(validateSource({ ...ok, check_interval_minutes: 4 }).check_interval_minutes).toBeTruthy();
    expect(validateSource({ ...ok, check_interval_minutes: 525601 }).check_interval_minutes).toBeTruthy();
    expect(validateSource({ ...ok, check_interval_minutes: 1.5 }).check_interval_minutes).toBeTruthy();
    expect(validateSource({ ...ok, check_interval_minutes: 5 })).toEqual({});
  });
});

describe("cleanSource", () => {
  it("turns blanks into null and trims", () => {
    expect(cleanSource({ ...ok, name: "  ", country: " DE " })).toMatchObject({ name: null, country: "DE" });
  });
});

describe("error mapping", () => {
  it("explains 409", () => expect(sourceErrorMessage(409, "a record with the same unique value exists")).toMatch(/already exists/));
  it("lists 422 field messages", () => {
    const m = sourceErrorMessage(422, [{ loc: ["body", "url"], msg: "String should have at most 2048 characters" }]);
    expect(m).toContain("url: String should have at most 2048 characters");
  });
  it("handles 422 without detail, 404 and others", () => {
    expect(sourceErrorMessage(422)).toMatch(/rejected/);
    expect(sourceErrorMessage(404)).toMatch(/no longer exists/);
    expect(sourceErrorMessage(500)).toContain("500");
  });
});

describe("API calls", () => {
  it("builds the list path", () => {
    expect(sourcesPath({ kind: "rss", enabled: false, limit: 10, offset: 20 })).toBe("/sources?limit=10&offset=20&kind=rss&enabled=false");
    expect(sourcesPath({ category: ["job_board", "other"], origin: ["auto"] })).toBe("/sources?limit=50&offset=0&category=job_board&category=other&origin=auto");
    expect(confidenceLabel(0.856)).toBe("86%");
    expect(confidenceLabel(null)).toBeNull();
  });
  it("lists", async () => {
    apiFetch.mockResolvedValue(reply(200, { items: [], total: 0, limit: 50, offset: 0 }));
    expect((await listSources()).total).toBe(0);
  });
  it("maps 409 on create to a readable ApiError", async () => {
    apiFetch.mockResolvedValue(reply(409, { detail: "dup" }));
    await expect(createSource(ok)).rejects.toMatchObject({ status: 409, message: expect.stringMatching(/already exists/) });
  });
  it("maps 422 on update using the backend detail", async () => {
    apiFetch.mockResolvedValue(reply(422, { detail: [{ loc: ["body", "name"], msg: "bad" }] }));
    const err = await updateSource(1, { enabled: true }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).message).toContain("name: bad");
  });
  it("does not call the backend for an unsafe url", async () => {
    await expect(createSource({ ...ok, url: "javascript:alert(1)" })).rejects.toMatchObject({ status: 422 });
    await expect(updateSource(1, { url: "file:///etc/passwd" })).rejects.toMatchObject({ status: 422 });
    expect(apiFetch).not.toHaveBeenCalled();
  });
  it("sends a PATCH with only the changed field", async () => {
    apiFetch.mockResolvedValue(reply(200, {}));
    await updateSource(3, { enabled: false });
    expect(apiFetch).toHaveBeenCalledWith("/sources/3", expect.objectContaining({ method: "PATCH", body: '{"enabled":false}' }));
  });
  it("deletes and handles 404", async () => {
    apiFetch.mockResolvedValueOnce(reply(204));
    await expect(deleteSource(1)).resolves.toBeUndefined();
    apiFetch.mockResolvedValueOnce(reply(404, { detail: "not found" }));
    await expect(deleteSource(2)).rejects.toMatchObject({ status: 404 });
  });
});
