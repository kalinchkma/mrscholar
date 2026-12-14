import { beforeEach, describe, expect, it, vi } from "vitest";

const invoke = vi.fn();
vi.mock("@tauri-apps/api/core", () => ({ invoke: (...a: unknown[]) => invoke(...a) }));

import { deleteSecret, isSecretSet, MAX_SECRET_BYTES, setSecret } from "./secrets";

beforeEach(() => invoke.mockReset());

describe("secrets wrapper", () => {
  it("passes allowed names to the commands", async () => {
    invoke.mockResolvedValueOnce(undefined).mockResolvedValueOnce(true).mockResolvedValueOnce(undefined);
    await setSecret("ai_api_key", "v");
    expect(await isSecretSet("ai_api_key")).toBe(true);
    await deleteSecret("openalex_api_key");
    expect(invoke.mock.calls.map((c) => c[0])).toEqual(["secret_set", "secret_is_set", "secret_delete"]);
  });
  it("accepts the new key names and never echoes values in errors", async () => {
    invoke.mockResolvedValue(undefined);
    await setSecret("core_api_key", "v");
    await setSecret("grants_api_key", "v");
    const secret = "sk-very-secret-value";
    const err = await setSecret("bogus", secret).catch((e: Error) => e);
    expect((err as Error).message).not.toContain(secret);
    const err2 = await setSecret("core_api_key", secret + "\0").catch((e: Error) => e);
    expect((err2 as Error).message).not.toContain(secret);
  });
  it("reports a missing secret as false", async () => {
    invoke.mockResolvedValueOnce(false);
    expect(await isSecretSet("ai_api_key")).toBe(false);
  });
  it.each(["", "other", "ai_api_key\0", "AI_API_KEY"])("rejects name %j without calling Rust", async (n) => {
    await expect(setSecret(n, "v")).rejects.toThrow();
    await expect(isSecretSet(n)).rejects.toThrow();
    await expect(deleteSecret(n)).rejects.toThrow();
    expect(invoke).not.toHaveBeenCalled();
  });
  it("rejects empty, NUL and oversized values", async () => {
    await expect(setSecret("ai_api_key", "")).rejects.toThrow();
    await expect(setSecret("ai_api_key", "a\0b")).rejects.toThrow();
    await expect(setSecret("ai_api_key", "a".repeat(MAX_SECRET_BYTES + 1))).rejects.toThrow();
    await expect(setSecret("ai_api_key", "é".repeat(MAX_SECRET_BYTES / 2 + 1))).rejects.toThrow();
    expect(invoke).not.toHaveBeenCalled();
  });
  it("accepts a value of exactly the cap", async () => {
    invoke.mockResolvedValueOnce(undefined);
    await setSecret("ai_api_key", "a".repeat(MAX_SECRET_BYTES));
    expect(invoke).toHaveBeenCalledOnce();
  });
});
