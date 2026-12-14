import { describe, expect, it } from "vitest";
import { discoveryMessage } from "./DiscoveryCard";

describe("discoveryMessage", () => {
  it("handles started, already running, missing and other statuses", () => {
    expect(discoveryMessage(202).ok).toBe(true);
    expect(discoveryMessage(409)).toMatchObject({ ok: false, text: expect.stringMatching(/already running/) });
    expect(discoveryMessage(404).ok).toBe(false);
    expect(discoveryMessage(500).text).toMatch(/500/);
  });
});
