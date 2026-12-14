import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { buildMailto, discoverErrorMessage, findGaps, isSafeEmail, sortOutreach, splitGaps } from "./professors";
import type { OutreachEmail } from "./types";

const mail = (id: number, status: OutreachEmail["status"], follow: string | null): OutreachEmail => ({
  id, professor_id: 1, template_id: null, subject: "s", body: "b", status, sent_at: null, follow_up_at: follow, notes: null,
});

describe("gap detector", () => {
  it("finds both marker kinds", () => {
    const t = "Dear [[FILL: name]],\n[[WRITE THIS: why you like their paper]] Thanks";
    expect(findGaps(t)).toEqual(["[[FILL: name]]", "[[WRITE THIS: why you like their paper]]"]);
  });
  it("finds nothing in a finished draft", () => {
    expect(findGaps("Dear Prof. Lee, I read [x] and [[ok")).toEqual([]);
  });
  it("splits so that joining restores the text", () => {
    const t = "a [[FILL: x]] b [[WRITE THIS: y]]";
    const parts = splitGaps(t);
    expect(parts.map((p) => p.text).join("")).toBe(t);
    expect(parts.filter((p) => p.gap)).toHaveLength(2);
  });
});

describe("mailto builder", () => {
  it("encodes subject and body", () => {
    const url = buildMailto("a@uni.edu", "Hi & bye?", "line1\nline2");
    expect(url).toBe("mailto:a@uni.edu?subject=Hi%20%26%20bye%3F&body=line1%0Aline2");
  });
  it("cannot inject extra headers via subject or body", () => {
    const url = buildMailto("a@uni.edu", "x&bcc=evil@x.com", "y?cc=evil@x.com&bcc=z\r\nBcc: q@q.com") as string;
    const query = new URLSearchParams(url.split("?")[1]);
    expect([...query.keys()].sort()).toEqual(["body", "subject"]);
    expect(url.split("?")).toHaveLength(2);
    expect(url).not.toMatch(/[\r\n ]/);
  });
  it("refuses an address that could add headers or recipients", () => {
    for (const bad of ["a@uni.edu?bcc=evil@x.com", "a@uni.edu&cc=e@x.com", "a@uni.edu\nBcc: e@x.com", "a@uni.edu,e@x.com", "", null]) {
      expect(buildMailto(bad, "s", "b")).toBeNull();
    }
    expect(isSafeEmail("prof.name+x@cs.uni.ac.uk")).toBe(true);
  });
  it("keeps a professor name with ? & newline inside the encoded body", () => {
    const url = buildMailto("a@uni.edu", "Hello", "Dear Prof. A?&B\nC") as string;
    expect(new URLSearchParams(url.split("?")[1]).get("body")).toBe("Dear Prof. A?&B\nC");
  });
});

describe("follow-up sorting", () => {
  it("puts pending follow-ups first, soonest first, then the rest newest first", () => {
    const sorted = sortOutreach([
      mail(1, "draft", null),
      mail(2, "sent", "2026-12-20T09:00:00Z"),
      mail(3, "replied_positive", "2026-12-01T09:00:00Z"),
      mail(4, "sent", "2026-12-15T09:00:00Z"),
      mail(5, "no_reply", null),
    ]);
    expect(sorted.map((e) => e.id)).toEqual([4, 2, 5, 3, 1]);
  });
});

describe("discover error mapping", () => {
  it("maps 409 and 502", () => {
    expect(discoverErrorMessage(new ApiError(409, "x"))).toMatch(/already running/);
    expect(discoverErrorMessage(new ApiError(502, "x"))).toMatch(/OpenAlex/);
  });
  it("falls back for other errors", () => {
    expect(discoverErrorMessage(new ApiError(500, "x"))).toMatch(/HTTP 500/);
    expect(discoverErrorMessage(new Error("boom"))).toBe("boom");
  });
});
