import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

import { invoke } from "@tauri-apps/api/core";
import { resetConnection } from "./api";
import { needsOnboarding, saveOnboarding, startDiscovery } from "./onboarding";

const fetchMock = vi.fn();
const emptyProfile = { cgpa: null, cgpa_scale: null, degree: null, experience_notes: null, experience_years: null, nationality: null, nationalities: [], start_year: null, tests: {}, updated_at: "2026-01-01T00:00:00Z" };
const ok = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

beforeEach(() => {
  resetConnection();
  fetchMock.mockReset();
  vi.mocked(invoke).mockResolvedValue({ state: "ready", port: 9, token: "t" });
  vi.stubGlobal("fetch", fetchMock);
});

describe("saveOnboarding", () => {
  it("saves the profile, the interest profile and the done flag", async () => {
    fetchMock
      .mockResolvedValueOnce(ok(emptyProfile)) // GET /profile
      .mockResolvedValueOnce(ok(emptyProfile)) // PUT /profile
      .mockResolvedValueOnce(ok({ id: 5, name: "My interests", active: true }, 201)) // POST
      .mockResolvedValueOnce(ok({ key: "onboarding_done", value: "true" })); // PUT setting

    const ip = await saveOnboarding({
      opportunityTypes: ["phd"], fields: ["Robotics"], topics: ["control"], fundingNeed: "full_only",
      freeOnly: true, countries: ["Germany"], nationalities: [" Egyptian ", "Germany"], degree: "BSc CS",
    });
    expect(ip.id).toBe(5);

    const calls = fetchMock.mock.calls.map(([url, init]) => [init?.method ?? "GET", String(url).replace("http://127.0.0.1:9", "")]);
    expect(calls).toEqual([["GET", "/profile"], ["PUT", "/profile"], ["POST", "/interest-profiles"], ["PUT", "/settings/onboarding_done"]]);
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toMatchObject({ nationality: "Egyptian", nationalities: ["Egyptian", "Germany"], degree: "BSc CS" });
    expect(JSON.parse(fetchMock.mock.calls[2][1].body)).toEqual({
      name: "My interests", active: true, countries: ["Germany"], fields: ["Robotics"], topics: ["control"],
      opportunity_types: ["phd"], tiers: [], free_only: true, funding_need: "full_only",
    });
    expect(JSON.parse(fetchMock.mock.calls[3][1].body)).toEqual({ value: "true" });
    expect(new Headers(fetchMock.mock.calls[2][1].headers).get("Authorization")).toBe("Bearer t");
  });

  it("fails without marking onboarding done when the API rejects the answers", async () => {
    fetchMock.mockResolvedValueOnce(ok(emptyProfile)).mockResolvedValueOnce(ok({}, 422));
    await expect(
      saveOnboarding({ opportunityTypes: [], fields: [], topics: [], fundingNeed: "partial_ok", freeOnly: false, countries: [], nationalities: [], degree: "" }),
    ).rejects.toThrow("422");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe("saveOnboarding targets", () => {
  it("PUTs changed target universities before the done flag", async () => {
    fetchMock
      .mockResolvedValueOnce(ok(emptyProfile))
      .mockResolvedValueOnce(ok(emptyProfile))
      .mockResolvedValueOnce(ok({ id: 5 }, 201))
      .mockResolvedValueOnce(ok({ ids: [1, 2], universities: [], auto: false }))
      .mockResolvedValueOnce(ok({ key: "onboarding_done", value: "true" }));
    await saveOnboarding({
      opportunityTypes: [], fields: [], topics: [], fundingNeed: "partial_ok", freeOnly: false, countries: [],
      nationalities: [], degree: "", targetIds: [1, 2],
    });
    const calls = fetchMock.mock.calls.map(([url, init]) => [init?.method ?? "GET", String(url).replace("http://127.0.0.1:9", "")]);
    expect(calls.slice(3)).toEqual([["PUT", "/targets/universities"], ["PUT", "/settings/onboarding_done"]]);
    expect(JSON.parse(fetchMock.mock.calls[3][1].body)).toEqual({ ids: [1, 2] });
  });
});

describe("startDiscovery", () => {
  it("POSTs /automation/bootstrap and returns the started kinds", async () => {
    fetchMock.mockResolvedValueOnce(ok({ started: ["opportunities"], skipped: [] }, 202));
    expect(await startDiscovery()).toEqual(["opportunities"]);
    expect(fetchMock.mock.calls[0][1].method).toBe("POST");
  });
  it("swallows failures", async () => {
    fetchMock.mockResolvedValueOnce(ok({}, 500));
    expect(await startDiscovery()).toEqual([]);
  });
});

describe("needsOnboarding", () => {
  it("is true on first launch (no flag, no interests, empty profile)", async () => {
    fetchMock
      .mockResolvedValueOnce(ok({ detail: "nope" }, 404))
      .mockResolvedValueOnce(ok({ items: [], total: 0, limit: 1, offset: 0 }))
      .mockResolvedValueOnce(ok(emptyProfile));
    expect(await needsOnboarding()).toBe(true);
  });
  it("is false once the flag exists", async () => {
    fetchMock.mockResolvedValueOnce(ok({ key: "onboarding_done", value: "true" }));
    expect(await needsOnboarding()).toBe(false);
  });
  it("is false when a profile already has data", async () => {
    fetchMock
      .mockResolvedValueOnce(ok({}, 404))
      .mockResolvedValueOnce(ok({ items: [], total: 0, limit: 1, offset: 0 }))
      .mockResolvedValueOnce(ok({ ...emptyProfile, degree: "BSc" }));
    expect(await needsOnboarding()).toBe(false);
  });
});

describe("saveOnboarding funding types", () => {
  it("sends funding_types and tiers without funding_need", async () => {
    fetchMock
      .mockResolvedValueOnce(ok(emptyProfile))
      .mockResolvedValueOnce(ok(emptyProfile))
      .mockResolvedValueOnce(ok({ id: 6 }, 201))
      .mockResolvedValueOnce(ok({ key: "onboarding_done", value: "true" }));
    await saveOnboarding({
      opportunityTypes: [], fields: [], topics: [], fundingTypes: ["full", "stipend"], tiers: ["top"],
      freeOnly: false, countries: [], nationalities: [], degree: "",
    });
    const body = JSON.parse(fetchMock.mock.calls[2][1].body);
    expect(body).toMatchObject({ funding_types: ["full", "stipend"], tiers: ["top"] });
    expect(body).not.toHaveProperty("funding_need");
  });
});
