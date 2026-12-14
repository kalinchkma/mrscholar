import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

import { invoke } from "@tauri-apps/api/core";
import { ApiError, BackendNotReadyError, getHealth, resetConnection } from "./api";

const invokeMock = vi.mocked(invoke);
const fetchMock = vi.fn();

beforeEach(() => {
  resetConnection();
  invokeMock.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

describe("api client", () => {
  it("calls the backend with the bearer token on the learned port", async () => {
    invokeMock.mockResolvedValue({ state: "ready", port: 4321, token: "tok" });
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ status: "ok", version: "1.2.3", db: "ok" })),
    );

    const health = await getHealth();

    expect(health.version).toBe("1.2.3");
    expect(invokeMock).toHaveBeenCalledWith("backend_info");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:4321/health");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer tok");
  });

  it("throws BackendNotReadyError while starting and does not fetch", async () => {
    invokeMock.mockResolvedValue({ state: "starting" });
    await expect(getHealth()).rejects.toBeInstanceOf(BackendNotReadyError);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("surfaces a backend startup error", async () => {
    invokeMock.mockResolvedValue({ state: "error", message: "boom" });
    await expect(getHealth()).rejects.toThrow("boom");
  });

  it("throws ApiError on a non-2xx response", async () => {
    invokeMock.mockResolvedValue({ state: "ready", port: 1, token: "t" });
    fetchMock.mockResolvedValue(new Response("no", { status: 401 }));
    await expect(getHealth()).rejects.toBeInstanceOf(ApiError);
  });
});
