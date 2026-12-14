import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SafeLink } from "../components/SafeLink";
import { safeHttpUrl } from "./safeLink";

describe("safeHttpUrl", () => {
  it("accepts http and https", () => {
    expect(safeHttpUrl("https://www.daad.de/en")).toBe("https://www.daad.de/en");
    expect(safeHttpUrl(" http://example.org ")).toBe("http://example.org/");
  });
  it.each(["javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,<b>x", "file:///etc/passwd", "//evil.example", "", "not a url"])(
    "rejects %s",
    (u) => expect(safeHttpUrl(u)).toBeNull(),
  );
  it("rejects null and undefined", () => {
    expect(safeHttpUrl(null)).toBeNull();
    expect(safeHttpUrl(undefined)).toBeNull();
  });
});

describe("SafeLink", () => {
  it("renders an https link that opens safely", () => {
    const html = renderToStaticMarkup(<SafeLink href="https://example.org">Site</SafeLink>);
    expect(html).toContain('href="https://example.org/"');
    expect(html).toContain('rel="noopener noreferrer"');
    expect(html).toContain('target="_blank"');
  });
  it("does not render a javascript: URL as a link", () => {
    const html = renderToStaticMarkup(<SafeLink href="javascript:alert(1)">Click</SafeLink>);
    expect(html).not.toContain("<a");
    expect(html).not.toContain("href");
    expect(html).toContain("Click");
  });
});
